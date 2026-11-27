"""Testes integrados de segurança e cobertura completa de bordas (Worker D)."""

from datetime import datetime, timedelta, timezone
import io
from unittest.mock import MagicMock, patch
import zipfile

from cryptography.fernet import Fernet
from httpx import AsyncClient
import pytest
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.orm import Session

from src.api.routes import _extract_client_ip
from src.core.config import Settings, settings
from src.core.security import (
    _derive_fernet_key,
    create_access_token,
    create_refresh_token,
    create_token,
    decode_token,
    decrypt_windows_product_key,
    encrypt_windows_product_key,
    revoke_token,
)
from src.domain.models import (
    Equipment,
    EquipmentMovement,
    EquipmentStatus,
    EquipmentType,
    RevokedToken,
    Sector,
)
from src.infrastructure.repositories import (
    CatalogsRepository,
    EquipmentRepository,
    MAX_LIST_FILTER_ITEMS,
)
from src.infrastructure import spreadsheet_parser
from src.infrastructure.spreadsheet_parser import _clean_str, parse_spreadsheet
from src.use_cases.authenticate_user import AuthenticateUserUseCase, _advisory_lock_id
from src.use_cases.equipment_use_cases import ExportEquipmentsUseCase, ListEquipmentsUseCase
from src.use_cases.import_spreadsheet_use_cases import ExecuteSpreadsheetImportUseCase
from tests.test_spreadsheet_parser import create_mock_excel


@pytest.fixture
def tecnico_headers(create_test_user):
    user = create_test_user(email="tec_integration@empresa.com", role="tecnico")
    token = create_access_token({"sub": str(user.id), "email": user.email, "role": user.role})
    return {"Authorization": f"Bearer {token}"}, user


# --- 1. Settings & Core Security edges ---


def test_settings_trusted_proxies_cookie_secure_and_encryption_key(monkeypatch):
    s_str = Settings(TRUSTED_PROXIES="10.0.0.1, 127.0.0.1", COOKIE_SECURE=True)
    assert s_str.TRUSTED_PROXIES == {"10.0.0.1", "127.0.0.1"}
    assert s_str.COOKIE_SECURE is True

    s_list = Settings(TRUSTED_PROXIES=["192.168.1.1"], COOKIE_SECURE=False)
    assert s_list.TRUSTED_PROXIES == {"192.168.1.1"}
    assert s_list.COOKIE_SECURE is False

    monkeypatch.setenv("COOKIE_SECURE", "true")
    s_env = Settings()
    assert s_env.COOKIE_SECURE is True

    with pytest.raises(RuntimeError, match="ENCRYPTION_KEY"):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY="chave-de-producao-verdadeiramente-segura-e-longa-32-chars",
            JWT_SECRET_KEY="jwt-chave-de-producao-segura-com-mais-de-32-caracteres",
            ENCRYPTION_KEY="curta",
        )


def test_core_security_custom_jti_empty_token_and_fernet_branches():
    tok = create_token({"sub": "42", "jti": "custom-jti-001"}, timedelta(minutes=5))
    payload = decode_token(tok)
    assert payload["jti"] == "custom-jti-001"

    with pytest.raises(ValueError, match="Token inválido ou expirado"):
        decode_token("")
    with pytest.raises(ValueError, match="Token inválido ou expirado"):
        decode_token(None)  # type: ignore[arg-type]

    # Raw 32-byte URL-safe Fernet key returned as-is
    raw_fernet_key = Fernet.generate_key().decode("utf-8")
    assert _derive_fernet_key(raw_fernet_key) == raw_fernet_key.encode("utf-8")

    # Fallback when ENCRYPTION_KEY is empty string
    with patch.object(settings, "ENCRYPTION_KEY", ""), patch.object(
        settings, "ENCRYPTION_KEY_PREVIOUS", None
    ):
        enc = encrypt_windows_product_key("TESTE-FALLBACK-KEY")
        assert decrypt_windows_product_key(enc) == "TESTE-FALLBACK-KEY"


# --- 2. Dependencies, Routes, CSRF & Advisory Lock edges ---


@pytest.mark.anyio
async def test_revoked_access_token_rejected_in_get_current_user(
    client: AsyncClient, db_session: Session, create_test_user
):
    user = create_test_user(email="revoked_dep@empresa.com", role="tecnico")
    tok = create_access_token({"sub": str(user.id), "email": user.email, "role": user.role})
    payload = decode_token(tok)

    # Revoke in DB table
    db_session.add(
        RevokedToken(
            jti=payload["jti"],
            expires_at=datetime.fromtimestamp(payload["exp"], tz=timezone.utc),
        )
    )
    db_session.commit()

    res = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok}"})
    assert res.status_code == 401

    # Also test fallback in-memory revocation
    tok2 = create_access_token({"sub": str(user.id), "email": user.email, "role": user.role})
    revoke_token(tok2)
    res2 = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok2}"})
    assert res2.status_code == 401


def test_extract_client_ip_invalid_headers_and_trusted_proxy_edge_cases():
    def _make_req(client_host: str, headers: dict[str, str]):
        req = MagicMock()
        req.client = MagicMock()
        req.client.host = client_host
        req.headers = headers
        return req

    with patch.object(settings, "TRUSTED_PROXIES", ["10.0.0.0/8", "not-a-valid-ip"]):
        # Invalid X-Real-IP falls back to X-Forwarded-For with garbage and trusted IPs
        req1 = _make_req(
            "10.0.0.5",
            {"X-Real-IP": "not-an-ip", "X-Forwarded-For": "garbage, 10.0.0.2"},
        )
        assert _extract_client_ip(req1) == "10.0.0.2"

        # All entries in X-Forwarded-For invalid -> falls back to client_host
        req2 = _make_req("10.0.0.5", {"X-Forwarded-For": "invalid-a, invalid-b"})
        assert _extract_client_ip(req2) == "10.0.0.5"


@pytest.mark.anyio
async def test_refresh_and_logout_edge_branches(
    client: AsyncClient, db_session: Session, create_test_user
):
    user = create_test_user(email="logout_edges@empresa.com", role="tecnico")

    # Refresh with empty jti -> 401
    bad_jti_refresh = create_token(
        {"sub": str(user.id), "jti": ""}, timedelta(hours=1), token_type="refresh"
    )
    client.cookies.set("refresh_token", bad_jti_refresh)
    res_bad = await client.post("/api/v1/auth/refresh")
    assert res_bad.status_code == 401

    # Logout with empty jti token, invalid token, and duplicate revocation
    tok_empty_jti = create_token(
        {"sub": str(user.id), "jti": ""}, timedelta(minutes=15), token_type="access"
    )
    client.cookies.clear()
    client.cookies.set("access_token", tok_empty_jti)
    client.cookies.set("refresh_token", "not.a.valid.jwt")
    res_l1 = await client.post("/api/v1/auth/logout")
    assert res_l1.status_code == 200

    # Logout twice with same valid token (already in RevokedToken table)
    valid_tok = create_access_token({"sub": str(user.id), "role": "tecnico"})
    client.cookies.clear()
    client.cookies.set("access_token", valid_tok)
    res_l2 = await client.post("/api/v1/auth/logout")
    assert res_l2.status_code == 200

    client.cookies.set("access_token", valid_tok)
    res_l3 = await client.post("/api/v1/auth/logout")
    assert res_l3.status_code == 200

    # Logout when cleanup query raises and commit raises -> safely handled with rollback
    with patch.object(db_session, "query", side_effect=RuntimeError("cleanup fail")), patch.object(
        db_session, "commit", side_effect=RuntimeError("commit fail")
    ), patch.object(db_session, "rollback") as mock_rb:
        client.cookies.clear()
        res_l4 = await client.post("/api/v1/auth/logout")
        assert res_l4.status_code == 200
        mock_rb.assert_called_once()


@pytest.mark.anyio
async def test_csrf_middleware_origin_and_empty_host_branches(
    client: AsyncClient, create_test_user
):
    user = create_test_user(email="csrf_edges@empresa.com", role="tecnico")
    access_tok = create_access_token({"sub": str(user.id), "role": "tecnico"})
    client.cookies.set("access_token", access_tok)
    client.cookies.set("csrf_token", "tok123")

    # Trusted origin with matching CSRF token succeeds (covers origin allowed branch)
    res_ok = await client.post(
        "/api/v1/auth/logout",
        headers={"Origin": "http://testserver", "X-CSRF-Token": "tok123"},
    )
    assert res_ok.status_code == 200

    # Trusted localhost origin with empty Host header (covers host_only falsy branch)
    client.cookies.set("access_token", access_tok)
    client.cookies.set("csrf_token", "tok123")
    res_empty_host = await client.post(
        "/api/v1/auth/logout",
        headers={"Origin": "http://localhost:5173", "Host": "", "X-CSRF-Token": "tok123"},
    )
    assert res_empty_host.status_code == 200


def test_authenticate_user_postgres_advisory_lock_branch(db_session: Session, create_test_user):
    user = create_test_user(email="pg_lock@empresa.com", password="SenhaSegura123!", role="tecnico")
    assert isinstance(_advisory_lock_id("rate_limit:127.0.0.1"), int)

    uc = AuthenticateUserUseCase(db_session)
    mock_bind = MagicMock()
    mock_bind.dialect.name = "postgresql"
    executed_sqls: list[str] = []

    def _capture_execute(stmt, *args, **kwargs):
        executed_sqls.append(str(stmt))
        return MagicMock()

    with patch.object(db_session, "get_bind", return_value=mock_bind), patch.object(
        db_session, "execute", side_effect=_capture_execute
    ), patch.object(uc, "_execute_locked", return_value={"user": user}) as mock_locked:
        res = uc.execute(user.email, "SenhaSegura123!", "127.0.0.1")
        assert res["user"].id == user.id
        assert any("pg_advisory_xact_lock" in s for s in executed_sqls)
        mock_locked.assert_called_once_with(user.email, "SenhaSegura123!", "127.0.0.1")


# --- 3. Equipment Routes, Import Routes & Repository Error Branches ---


@pytest.mark.anyio
async def test_equipment_routes_error_and_tag_validation_branches(
    client: AsyncClient, tecnico_headers, db_session: Session, test_catalogs, monkeypatch
):
    headers, _ = tecnico_headers

    # list_equipments ValueError -> 400
    monkeypatch.setattr(
        ListEquipmentsUseCase,
        "execute",
        lambda self, **kwargs: (_ for _ in ()).throw(ValueError("Filtro inválido")),
    )
    res_list = await client.get("/api/v1/equipments", headers=headers)
    assert res_list.status_code == 400

    # export_equipments ValueError -> 400
    monkeypatch.setattr(
        ExportEquipmentsUseCase,
        "execute",
        lambda self, **kwargs: (_ for _ in ()).throw(ValueError("Limite excedido")),
    )
    res_exp = await client.get("/api/v1/equipments/export", headers=headers)
    assert res_exp.status_code == 400

    # Invalid category on PUT & DELETE segregated endpoints -> 400
    res_put_inv = await client.put(
        "/api/v1/equipments/tags/invalida/1", headers=headers, json={"name": "X"}
    )
    assert res_put_inv.status_code == 400

    res_del_inv = await client.delete(
        "/api/v1/equipments/tags/invalida/1", headers=headers
    )
    assert res_del_inv.status_code == 400

    # Non-existent ID on DELETE with valid category -> 404
    res_del_404 = await client.delete(
        "/api/v1/equipments/tags/tipo/999999", headers=headers
    )
    assert res_del_404.status_code == 404

    # Duplicate name on PUT with valid category -> 400
    t1 = test_catalogs["type"]
    t2 = EquipmentType(name="OutroTipoTag")
    db_session.add(t2)
    db_session.commit()
    db_session.refresh(t2)

    res_put_dup = await client.put(
        f"/api/v1/equipments/tags/tipo/{t2.id}", headers=headers, json={"name": t1.name}
    )
    assert res_put_dup.status_code == 400

    # Delete tag in use by equipment with valid category -> 400
    eq = Equipment(
        patrimony_number="PAT-TAG-IN-USE",
        equipment_type_id=t1.id,
        sector_id=test_catalogs["sector_ti"].id,
        status_id=test_catalogs["status_em_uso"].id,
        description="Em uso por tag",
    )
    db_session.add(eq)
    db_session.commit()

    res_del_in_use = await client.delete(
        f"/api/v1/equipments/tags/tipo/{t1.id}", headers=headers
    )
    assert res_del_in_use.status_code == 400


@pytest.mark.anyio
async def test_import_routes_integrity_and_data_errors(
    client: AsyncClient, tecnico_headers, monkeypatch
):
    headers, _ = tecnico_headers
    csv_bytes = b"TIPO;LOCALIZACAO;SITUACAO;DESCRICAO\nNOTEBOOK;TI;EM USO;Teste\n"

    monkeypatch.setattr(
        ExecuteSpreadsheetImportUseCase,
        "execute",
        lambda self, *args, **kwargs: (_ for _ in ()).throw(
            IntegrityError("stmt", {}, Exception("dup"))
        ),
    )
    res_int = await client.post(
        "/api/v1/equipments/import/execute",
        headers=headers,
        files={"file": ("imp.csv", csv_bytes, "text/csv")},
    )
    assert res_int.status_code == 409

    monkeypatch.setattr(
        ExecuteSpreadsheetImportUseCase,
        "execute",
        lambda self, *args, **kwargs: (_ for _ in ()).throw(
            DataError("stmt", {}, Exception("bad data"))
        ),
    )
    res_data = await client.post(
        "/api/v1/equipments/import/execute",
        headers=headers,
        files={"file": ("imp.csv", csv_bytes, "text/csv")},
    )
    assert res_data.status_code == 400


def test_repository_filter_limits_and_sort_validation(db_session: Session):
    repo = EquipmentRepository(db_session)

    with pytest.raises(ValueError, match="excede o número máximo"):
        repo.list_paginated_and_filtered(
            equipment_type_ids=list(range(MAX_LIST_FILTER_ITEMS + 1))
        )

    with pytest.raises(ValueError, match="excede o número máximo"):
        repo.list_paginated_and_filtered(
            patrimony_number=[f"PAT-{i}" for i in range(MAX_LIST_FILTER_ITEMS + 1)]
        )

    with pytest.raises(ValueError, match="Campo de ordenação"):
        repo.list_paginated_and_filtered(sort_by="invalid_col")

    with pytest.raises(ValueError, match="Campo de ordenação"):
        repo.list_all_filtered(sort_by="invalid_col")


# --- 4. Spreadsheet Parser & Import Use Case Edge Branches ---


def test_spreadsheet_parser_limits_zip_bomb_and_corrupt_files(monkeypatch):
    # _clean_str max length
    with pytest.raises(ValueError, match="limite máximo permitido"):
        _clean_str("A" * 20, max_length=10)

    # ZipFile BadZipFile after PK magic bytes
    with pytest.raises(ValueError, match="Não foi possível abrir o arquivo Excel"):
        parse_spreadsheet(b"PK\x03\x04corrupted_not_a_real_zip", "corrupt.xlsx")

    # Uncompressed size exceeded (monkeypatch limit low)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_STORED) as zf:
        zf.writestr("a.txt", b"X" * 500)
    with monkeypatch.context() as m:
        m.setattr(spreadsheet_parser, "MAX_UNCOMPRESSED_ZIP_SIZE", 100)
        with pytest.raises(ValueError, match="Zip Bomb detectado"):
            parse_spreadsheet(buf.getvalue(), "big.xlsx")

    # Valid zip that passes zip-bomb check but fails openpyxl load_workbook (non-ValueError)
    buf2 = io.BytesIO()
    with zipfile.ZipFile(buf2, "w", compression=zipfile.ZIP_STORED) as zf:
        zf.writestr("not_excel.txt", b"hello world")
    with pytest.raises(ValueError, match="Não foi possível abrir o arquivo Excel"):
        parse_spreadsheet(buf2.getvalue(), "not_excel.xlsx")

    # Excel exceeding MAX_IMPORT_ROWS
    rows = [["TIPO", "LOCALIZAÇÃO", "SITUAÇÃO", "DESCRIÇÃO"]] + [
        ["NOTEBOOK", "TI", "EM USO", f"PC {i}"] for i in range(4)
    ]
    excel_bytes = create_mock_excel("Patrimônio", rows)
    with monkeypatch.context() as m:
        m.setattr(spreadsheet_parser, "MAX_IMPORT_ROWS", 2)
        with pytest.raises(ValueError, match="excede o limite máximo permitido"):
            parse_spreadsheet(excel_bytes, "too_many.xlsx")

    # CSV exceeding MAX_IMPORT_ROWS
    csv_bytes = (
        "TIPO;LOCALIZAÇÃO;SITUAÇÃO;DESCRIÇÃO\n"
        "NOTEBOOK;TI;EM USO;PC 1\n"
        "NOTEBOOK;TI;EM USO;PC 2\n"
        "NOTEBOOK;TI;EM USO;PC 3\n"
    ).encode("utf-8")
    with monkeypatch.context() as m:
        m.setattr(spreadsheet_parser, "MAX_IMPORT_ROWS", 2)
        with pytest.raises(ValueError, match="excede o limite máximo permitido"):
            parse_spreadsheet(csv_bytes, "too_many.csv")


def test_import_upsert_restoration_conflict_and_actor_fallbacks(
    db_session: Session, test_catalogs, create_test_user
):
    eq_repo = EquipmentRepository(db_session)
    t_id = test_catalogs["type"].id
    s1 = test_catalogs["sector_ti"]
    s2 = test_catalogs["sector_com"]
    st_id = test_catalogs["status_em_uso"].id

    # 1. Restoration conflict on deleted equipment during upsert (isolated per row)
    active_eq = Equipment(
        patrimony_number="PAT-ACT-CONF",
        hostname="HOST-CONFLICT",
        equipment_type_id=t_id,
        sector_id=s1.id,
        status_id=st_id,
        description="Ativo",
    )
    deleted_eq = Equipment(
        patrimony_number="PAT-DEL-CONF",
        hostname="HOST-CONFLICT",
        equipment_type_id=t_id,
        sector_id=s1.id,
        status_id=st_id,
        description="Deletado",
        deleted_at=datetime.now(timezone.utc),
    )
    eq_repo.create(active_eq)
    eq_repo.create(deleted_eq)
    db_session.commit()

    csv_conflict = (
        "TIPO;LOCALIZAÇÃO;SITUAÇÃO;DESCRIÇÃO;Nº PATRIMÔNIO\n"
        "Desktop;TI;Em uso;Restaurar;PAT-DEL-CONF\n"
    ).encode("utf-8")
    uc = ExecuteSpreadsheetImportUseCase(db_session)
    res_conflict = uc.execute(csv_conflict, "conflict.csv")
    assert res_conflict.success is False
    assert res_conflict.updated_count == 0
    assert any("Conflito ao restaurar equipamento" in err for err in res_conflict.errors)

    # 2. Sector change upsert without performed_by_user_id and NO users in DB -> skips movement safely
    csv_move_no_user = (
        "TIPO;LOCALIZAÇÃO;SITUAÇÃO;DESCRIÇÃO;Nº PATRIMÔNIO\n"
        f"Desktop;{s2.name};Em uso;Movido sem user;PAT-ACT-CONF\n"
    ).encode("utf-8")
    res_no_user = uc.execute(csv_move_no_user, "no_user.csv")
    assert res_no_user.updated_count == 1
    assert (
        db_session.query(EquipmentMovement)
        .filter(EquipmentMovement.equipment_id == active_eq.id)
        .count()
        == 0
    )

    # 3. Sector change upsert without performed_by_user_id WITH existing user in DB -> uses fallback user
    fallback_user = create_test_user(email="fallback_actor@empresa.com", role="tecnico")
    csv_move_with_user = (
        "TIPO;LOCALIZAÇÃO;SITUAÇÃO;DESCRIÇÃO;Nº PATRIMÔNIO\n"
        f"Desktop;{s1.name};Em uso;Movido com fallback;PAT-ACT-CONF\n"
    ).encode("utf-8")
    res_with_user = uc.execute(csv_move_with_user, "with_user.csv")
    assert res_with_user.updated_count == 1
    moves = (
        db_session.query(EquipmentMovement)
        .filter(EquipmentMovement.equipment_id == active_eq.id)
        .all()
    )
    assert len(moves) == 1
    assert moves[0].performed_by_user_id == fallback_user.id
