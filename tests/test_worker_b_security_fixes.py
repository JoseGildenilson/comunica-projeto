"""Testes unitários e de integração adicionais para as correções de segurança (Worker B).

Cobre:
- HIGH-06 & MED-03: Limite de upload (413), Zip Bomb, defusedxml, sanitização de erros 500/409/400.
- MED-04 & LOW-02: sort_by allowlist, escape de ILIKE, limite de lista, Formula Injection ampliado, limite de exportação (50_000).
- MED-05: Segregação de endpoints de tags e categoria obrigatória.
- INFO-01: Auditoria em windows-key e verificação de conflito / movimentação no upsert da planilha.
"""

import io
import pytest
import zipfile
from httpx import AsyncClient
from sqlalchemy.orm import Session
from src.core.security import create_access_token
from src.domain.models import Equipment, EquipmentType, Sector, EquipmentStatus, EquipmentMovement, User
from src.infrastructure.repositories import EquipmentRepository, CatalogsRepository, escape_like
from src.infrastructure.spreadsheet_exporter import _sanitize_formula_value
from src.infrastructure.spreadsheet_parser import parse_spreadsheet, MAX_IMPORT_ROWS, MAX_UNCOMPRESSED_ZIP_SIZE
from src.use_cases.equipment_use_cases import ExportEquipmentsUseCase, GetDecryptedWindowsKeyUseCase
from src.use_cases.import_spreadsheet_use_cases import ExecuteSpreadsheetImportUseCase
from tests.test_spreadsheet_parser import create_mock_excel


@pytest.fixture
def tecnico_auth(create_test_user):
    user = create_test_user(email="tec_worker_b@empresa.com", role="tecnico")
    token = create_access_token({"sub": str(user.id), "email": user.email, "role": user.role})
    return {"Authorization": f"Bearer {token}"}, user


# --- HIGH-06 & MED-03 ---


@pytest.mark.anyio
async def test_upload_file_size_exceeded_returns_413(client: AsyncClient, tecnico_auth):
    headers, _ = tecnico_auth
    # Cria conteúdo maior que 10 MB (10 * 1024 * 1024 + 1 bytes)
    big_content = b"0" * (10 * 1024 * 1024 + 1024)
    files = {"file": ("big_file.csv", big_content, "text/csv")}

    res_preview = await client.post("/api/v1/equipments/import/preview", headers=headers, files=files)
    assert res_preview.status_code == 413
    assert "excede o tamanho máximo" in res_preview.json()["detail"]

    files2 = {"file": ("big_file.csv", big_content, "text/csv")}
    res_exec = await client.post("/api/v1/equipments/import/execute", headers=headers, files=files2)
    assert res_exec.status_code == 413
    assert "excede o tamanho máximo" in res_exec.json()["detail"]


def test_parser_rejects_macros_and_unsupported_extensions():
    with pytest.raises(ValueError, match="potencial de execução de macros"):
        parse_spreadsheet(b"dummy", "planilha.xlsm")

    with pytest.raises(ValueError, match="potencial de execução de macros"):
        parse_spreadsheet(b"dummy", "planilha.xltm")

    with pytest.raises(ValueError, match="Formato de arquivo não suportado"):
        parse_spreadsheet(b"dummy", "planilha.pdf")


def test_parser_zip_bomb_detection():
    # Cria um zip válido com magic bytes mas taxa de compressão excessiva ou tamanho descomprimido gigante
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        # 1 MB de zeros comprime para quase nada (< 1 KB), gerando razão > 100x
        zf.writestr("huge.txt", b"\x00" * (2 * 1024 * 1024))
    
    zip_bytes = buf.getvalue()
    with pytest.raises(ValueError, match="Razão de compressão suspeita|Zip Bomb"):
        parse_spreadsheet(zip_bytes, "planilha.xlsx")


def test_parser_validates_mac_address():
    csv_invalid_mac = (
        "TIPO;LOCALIZAÇÃO;SITUAÇÃO;DESCRIÇÃO;Nº PATRIMÔNIO;MAC\n"
        "NOTEBOOK;TI;EM USO;Dell XPS;PAT-MAC-INV;not-a-mac-address\n"
    ).encode("utf-8")
    with pytest.raises(ValueError, match="Endereço MAC inválido"):
        parse_spreadsheet(csv_invalid_mac, "test_mac.csv")

    csv_valid_mac = (
        "TIPO;LOCALIZAÇÃO;SITUAÇÃO;DESCRIÇÃO;Nº PATRIMÔNIO;MAC\n"
        "NOTEBOOK;TI;EM USO;Dell XPS;PAT-MAC-VAL;00:1A:2B:3C:4D:5E\n"
    ).encode("utf-8")
    parsed = parse_spreadsheet(csv_valid_mac, "test_mac.csv")
    assert parsed.rows[0].mac_address == "00:1A:2B:3C:4D:5E"


# --- MED-04 & LOW-02 ---


def test_escape_like():
    assert escape_like("abc") == "abc"
    assert escape_like("100%_test\\done") == "100\\%\\_test\\\\done"


def test_formula_injection_sanitization():
    assert _sanitize_formula_value("=SUM(A1:A10)") == "'=SUM(A1:A10)"
    assert _sanitize_formula_value("+cmd|' /C calc'!A0") == "'+cmd|' /C calc'!A0"
    assert _sanitize_formula_value("-123") == "'-123"
    assert _sanitize_formula_value("@test") == "'@test"
    assert _sanitize_formula_value("\t=1+1") == "'\t=1+1"
    assert _sanitize_formula_value("\n=1+1") == "'\n=1+1"
    assert _sanitize_formula_value("\r=1+1") == "'\r=1+1"
    assert _sanitize_formula_value("   =1+1") == "'   =1+1"
    assert _sanitize_formula_value("Normal Text") == "Normal Text"
    assert _sanitize_formula_value("") == ""
    assert _sanitize_formula_value(None) == ""


def test_export_row_limit(db_session: Session, monkeypatch):
    uc = ExportEquipmentsUseCase(db_session)
    # Mock list_all_filtered retornando mais de 50_000 registros
    monkeypatch.setattr(uc.repo, "list_all_filtered", lambda *args, **kwargs: [None] * 50_001)
    with pytest.raises(ValueError, match="excede o limite máximo permitido de 50,000 linhas"):
        uc.execute()


@pytest.mark.anyio
async def test_sort_by_allowlist_validation(client: AsyncClient, tecnico_auth):
    headers, _ = tecnico_auth

    # sort_by permitido
    res_ok = await client.get("/api/v1/equipments?sort_by=patrimony_number", headers=headers)
    assert res_ok.status_code == 200

    # sort_by não permitido na rota -> 400 Bad Request (allowlist validada no repositório)
    res_bad = await client.get("/api/v1/equipments?sort_by=non_existent_column", headers=headers)
    assert res_bad.status_code == 400
    assert "Campo de ordenação" in res_bad.json()["detail"]


# --- MED-05: Segregação de Tags ---


@pytest.mark.anyio
async def test_tags_segregated_endpoints(client: AsyncClient, tecnico_auth):
    headers, _ = tecnico_auth

    # Cria tag tipo
    res_c = await client.post("/api/v1/equipments/tags", headers=headers, json={"category": "tipo", "name": "Tag Segregada"})
    assert res_c.status_code == 201
    tag_id = res_c.json()["id"]

    # Atualiza via endpoint segregado /tags/{category}/{id}
    res_u = await client.put(f"/api/v1/equipments/tags/tipo/{tag_id}", headers=headers, json={"name": "Tag Segregada Modificada"})
    assert res_u.status_code == 200
    assert res_u.json()["name"] == "Tag Segregada Modificada"

    # Atualiza com categoria divergente na rota segregada -> 404
    res_u_mismatch = await client.put(f"/api/v1/equipments/tags/localizacao/{tag_id}", headers=headers, json={"name": "X"})
    assert res_u_mismatch.status_code == 404

    # Exclui via endpoint segregado /tags/{category}/{id}
    res_d = await client.delete(f"/api/v1/equipments/tags/tipo/{tag_id}", headers=headers)
    assert res_d.status_code == 200


# --- INFO-01: Auditoria windows-key e Upsert conflict check / movement ---


@pytest.mark.anyio
async def test_windows_key_audit_logging_and_include_deleted(client: AsyncClient, tecnico_auth, db_session: Session, caplog):
    import logging
    headers, user = tecnico_auth

    # Cria tipo, setor, status
    t = EquipmentType(name="Desk Aud")
    s = Sector(name="TI Aud")
    st = EquipmentStatus(name="Em Uso Aud")
    db_session.add_all([t, s, st])
    db_session.commit()

    eq = Equipment(
        patrimony_number="PAT-AUD-001",
        equipment_type_id=t.id,
        sector_id=s.id,
        status_id=st.id,
        description="Auditoria PC",
    )
    db_session.add(eq)
    db_session.commit()
    db_session.refresh(eq)

    with caplog.at_level(logging.INFO):
        res = await client.get(f"/api/v1/equipments/{eq.id}/windows-key", headers=headers)
        assert res.status_code == 200
        assert f"user_id={user.id}" in caplog.text
        assert f"equipment_id={eq.id}" in caplog.text

    # Soft delete
    eq.deleted_at = eq.created_at
    db_session.commit()

    # Sem include_deleted=True -> 404
    res_del_404 = await client.get(f"/api/v1/equipments/{eq.id}/windows-key", headers=headers)
    assert res_del_404.status_code == 404

    # Com include_deleted=True -> 200
    res_del_ok = await client.get(f"/api/v1/equipments/{eq.id}/windows-key?include_deleted=true", headers=headers)
    assert res_del_ok.status_code == 200


def test_import_upsert_creates_movement_on_sector_change(db_session: Session, create_test_user):
    actor = create_test_user(email="import_actor@empresa.com", role="tecnico")
    cat_repo = CatalogsRepository(db_session)
    t = cat_repo.create(EquipmentType(name="Tipo Mov"))
    s1 = cat_repo.create(Sector(name="Setor Antigo"))
    s2 = cat_repo.create(Sector(name="Setor Novo"))
    st = cat_repo.create(EquipmentStatus(name="Ativo Mov"))
    db_session.commit()

    eq_repo = EquipmentRepository(db_session)
    eq = Equipment(
        patrimony_number="PAT-MOV-01",
        equipment_type_id=t.id,
        sector_id=s1.id,
        status_id=st.id,
        description="Equipamento para teste de movimentacao",
    )
    eq_repo.create(eq)
    db_session.commit()
    db_session.refresh(eq)

    csv_data = (
        "TIPO;LOCALIZAÇÃO;SITUAÇÃO;DESCRIÇÃO;Nº PATRIMÔNIO\n"
        "Tipo Mov;Setor Novo;Ativo Mov;Descricao Atualizada;PAT-MOV-01\n"
    ).encode("utf-8")

    use_case = ExecuteSpreadsheetImportUseCase(db_session)
    result = use_case.execute(csv_data, "mov.csv", performed_by_user_id=actor.id)
    assert result.success is True
    assert result.updated_count == 1

    db_session.refresh(eq)
    assert eq.sector_id == s2.id

    # Verifica se EquipmentMovement foi registrado com o técnico responsável
    movements = db_session.query(EquipmentMovement).filter(EquipmentMovement.equipment_id == eq.id).all()
    assert len(movements) == 1
    assert movements[0].origin_sector_id == s1.id
    assert movements[0].destination_sector_id == s2.id
    assert movements[0].performed_by_user_id == actor.id
    assert "upsert" in movements[0].notes.lower()
