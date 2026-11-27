"""Testes abrangentes para validar as correções de todos os bugs de Equipamentos,

Catálogos/Tags, Movimentações, Manutenções, Schemas, Repositórios e Dashboard.
"""
from datetime import datetime, timezone, timedelta
from unittest.mock import patch
import pytest
from httpx import AsyncClient
from sqlalchemy.orm import Session
from cryptography.fernet import InvalidToken

from src.core.security import create_access_token
from src.domain.models import (
    Equipment,
    EquipmentType,
    Sector,
    EquipmentStatus,
    MaintenanceType,
    EquipmentMovement,
    EquipmentMaintenance,
    User,
)
from src.domain.schemas import (
    EquipmentCreate,
    EquipmentUpdate,
    EquipmentMovementCreate,
    EquipmentMovementUpdate,
    EquipmentMaintenanceStart,
    EquipmentMaintenanceUpdate,
)
from src.infrastructure.repositories import (
    EquipmentRepository,
    DashboardRepository,
    escape_like,
)
from src.use_cases.equipment_use_cases import (
    CreateEquipmentUseCase,
    UpdateEquipmentUseCase,
    MovementsUseCase,
    MaintenancesUseCase,
    GetDecryptedWindowsKeyUseCase,
    ListEquipmentsUseCase,
    ExportEquipmentsUseCase,
    ConflictError,
)


@pytest.mark.anyio
async def test_bug_01_tags_disambiguation(client: AsyncClient, create_test_user, db_session: Session):
    """Bug #1: PUT e DELETE /tags/{id} exigem category quando há ambiguidade e respeitam category se informada."""
    tecnico = create_test_user(email="tec_bug1@empresa.com", role="tecnico")
    token = create_access_token({"sub": str(tecnico.id), "role": "tecnico"})
    client.cookies.set("access_token", token)

    # Cria dois itens com mesmo ID em tabelas diferentes
    t_item = EquipmentType(id=50, name="Tipo 50")
    s_item = Sector(id=50, name="Setor 50")
    db_session.add_all([t_item, s_item])
    db_session.commit()

    # Sem categoria com ID duplicado entre categorias -> 400
    res_upd_ambig = await client.put("/api/v1/equipments/tags/50", json={"name": "Novo Nome"})
    assert res_upd_ambig.status_code == 400
    assert "category" in res_upd_ambig.json()["detail"]

    res_del_ambig = await client.delete("/api/v1/equipments/tags/50")
    assert res_del_ambig.status_code == 400
    assert "category" in res_del_ambig.json()["detail"]

    # Categoria inválida -> 400
    res_inv_cat = await client.put(
        "/api/v1/equipments/tags/50",
        params={"category": "invalida"},
        json={"name": "Novo Nome"},
    )
    assert res_inv_cat.status_code == 400

    res_inv_cat_del = await client.delete(
        "/api/v1/equipments/tags/50",
        params={"category": "invalida"},
    )
    assert res_inv_cat_del.status_code == 400

    # Com categoria correta -> Sucesso na tabela certa
    res_upd_tipo = await client.put(
        "/api/v1/equipments/tags/50",
        params={"category": "tipo"},
        json={"name": "Tipo 50 Renomeado"},
    )
    assert res_upd_tipo.status_code == 200
    assert res_upd_tipo.json()["name"] == "Tipo 50 Renomeado"

    # Setor 50 permaneceu inalterado
    db_session.refresh(s_item)
    assert s_item.name == "Setor 50"

    # Exclusão com categoria correta
    res_del_tipo = await client.delete(
        "/api/v1/equipments/tags/50",
        params={"category": "tipo"},
    )
    assert res_del_tipo.status_code == 200
    db_session.refresh(t_item)
    assert t_item.deleted_at is not None
    db_session.refresh(s_item)
    assert s_item.deleted_at is None


@pytest.mark.anyio
async def test_bug_02_filter_by_model(client: AsyncClient, create_test_user, test_catalogs, db_session: Session):
    """Bug #2: Filtro por model na listagem e exportação."""
    tecnico = create_test_user(email="tec_bug2@empresa.com", role="tecnico")
    token = create_access_token({"sub": str(tecnico.id), "role": "tecnico"})
    client.cookies.set("access_token", token)

    eq1 = Equipment(
        patrimony_number="PAT-MOD-1",
        model="Latitude 5420",
        equipment_type_id=test_catalogs["type"].id,
        sector_id=test_catalogs["sector_ti"].id,
        status_id=test_catalogs["status_em_uso"].id,
    )
    eq2 = Equipment(
        patrimony_number="PAT-MOD-2",
        model="ThinkPad T14",
        equipment_type_id=test_catalogs["type"].id,
        sector_id=test_catalogs["sector_ti"].id,
        status_id=test_catalogs["status_em_uso"].id,
    )
    db_session.add_all([eq1, eq2])
    db_session.commit()

    # Filtro listagem
    res = await client.get("/api/v1/equipments", params={"model": ["Latitude 5420"]})
    assert res.status_code == 200
    data = res.json()
    assert data["total"] == 1
    assert data["items"][0]["model"] == "Latitude 5420"

    # Filtro exportação
    res_export = await client.get("/api/v1/equipments/export", params={"model": ["ThinkPad T14"]})
    assert res_export.status_code == 200
    assert res_export.headers["content-type"] == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@pytest.mark.anyio
async def test_bug_03_sort_by_allowlist(client: AsyncClient, create_test_user, test_catalogs, db_session: Session):
    """Bug #3: Ordenação por allowlist explícita (equipment_type, sector, last_maintenance_at) sem HTTP 500."""
    tecnico = create_test_user(email="tec_bug3@empresa.com", role="tecnico")
    token = create_access_token({"sub": str(tecnico.id), "role": "tecnico"})
    client.cookies.set("access_token", token)

    # sort_by com relationship ou coluna calculada
    for valid_sort in ["equipment_type", "sector", "last_maintenance_at", "model", "brand", "hostname"]:
        res = await client.get("/api/v1/equipments", params={"sort_by": valid_sort, "sort_dir": "asc"})
        assert res.status_code == 200, f"Falhou para sort_by={valid_sort}: {res.text}"

    # sort_by inválido -> 400 Bad Request
    res_inv = await client.get("/api/v1/equipments", params={"sort_by": "coluna_inexistente"})
    assert res_inv.status_code == 400
    assert "Campo de ordenação" in res_inv.json()["detail"]

    res_dunder = await client.get("/api/v1/equipments", params={"sort_by": "__init__"})
    assert res_dunder.status_code == 400

    # exportação com sort_by inválido -> 400
    res_exp_inv = await client.get("/api/v1/equipments/export", params={"sort_by": "invalido"})
    assert res_exp_inv.status_code == 400


@pytest.mark.anyio
async def test_bug_04_07_19_last_maintenance_at_and_version_id(
    client: AsyncClient, create_test_user, test_catalogs, db_session: Session
):
    """Bug #7 e #19: last_maintenance_at populado e lock otimista version_id com 409 Conflict."""
    tecnico = create_test_user(email="tec_bug4@empresa.com", role="tecnico")
    token = create_access_token({"sub": str(tecnico.id), "role": "tecnico"})
    client.cookies.set("access_token", token)

    create_res = await client.post(
        "/api/v1/equipments",
        json={
            "patrimony_number": "PAT-V-1",
            "equipment_type_id": test_catalogs["type"].id,
            "sector_id": test_catalogs["sector_ti"].id,
            "status_id": test_catalogs["status_em_uso"].id,
        },
    )
    assert create_res.status_code == 201
    eq_data = create_res.json()
    eq_id = eq_data["id"]
    assert "version_id" in eq_data
    assert eq_data["last_maintenance_at"] is None

    # Registra manutenção
    now = datetime.now(timezone.utc)
    maint_res = await client.post(
        f"/api/v1/equipments/{eq_id}/maintenances",
        json={
            "maintenance_type_id": test_catalogs["maint_prev"].id,
            "started_at": now.isoformat(),
            "description": "Limpeza",
        },
    )
    assert maint_res.status_code == 201

    # Detalhe do equipamento deve expor last_maintenance_at
    detail_res = await client.get(f"/api/v1/equipments/{eq_id}")
    assert detail_res.status_code == 200
    detail_data = detail_res.json()
    assert detail_data["last_maintenance_at"] is not None

    # Listagem também deve expor last_maintenance_at
    list_res = await client.get("/api/v1/equipments", params={"patrimony_number": ["PAT-V-1"]})
    assert list_res.status_code == 200
    assert list_res.json()["items"][0]["last_maintenance_at"] is not None

    # Update com version_id divergente -> 409 Conflict
    upd_conflict = await client.put(
        f"/api/v1/equipments/{eq_id}",
        json={"description": "Nova desc", "version_id": 999},
    )
    assert upd_conflict.status_code == 409
    assert "lock otimista" in upd_conflict.json()["detail"]


@pytest.mark.anyio
async def test_bug_05_08_clear_optional_fields(
    client: AsyncClient, create_test_user, test_catalogs, db_session: Session
):
    """Bug #8: Limpar campos opcionais enviando null."""
    tecnico = create_test_user(email="tec_bug8@empresa.com", role="tecnico")
    token = create_access_token({"sub": str(tecnico.id), "role": "tecnico"})
    client.cookies.set("access_token", token)

    create_res = await client.post(
        "/api/v1/equipments",
        json={
            "patrimony_number": "PAT-CLR-1",
            "equipment_type_id": test_catalogs["type"].id,
            "sector_id": test_catalogs["sector_ti"].id,
            "status_id": test_catalogs["status_em_uso"].id,
            "ip_address": "192.168.10.15",
            "notes": "Nota original",
            "brand": "Dell",
            "hostname": "host-clr-1",
            "serial_number": "SN-CLR-1",
            "model": "OptiPlex",
            "description": "Desc original",
            "printer_identifier": "PRN-CLR-1",
            "windows_product_key": "XXXXX-XXXXX-XXXXX-XXXXX-XXXXX",
        },
    )
    assert create_res.status_code == 201
    eq_id = create_res.json()["id"]

    # Limpa todos os campos opcionais passando null
    upd_res = await client.put(
        f"/api/v1/equipments/{eq_id}",
        json={
            "ip_address": None,
            "notes": None,
            "brand": None,
            "hostname": None,
            "serial_number": None,
            "model": None,
            "description": None,
            "printer_identifier": None,
            "windows_product_key": None,
        },
    )
    assert upd_res.status_code == 200
    data = upd_res.json()
    assert data["ip_address"] is None
    assert data["notes"] is None
    assert data["brand"] is None
    assert data["hostname"] is None
    assert data["serial_number"] is None
    assert data["model"] is None
    assert data["description"] is None
    assert data["printer_identifier"] is None
    assert data["windows_product_key"] is None


@pytest.mark.anyio
async def test_bug_06_15_schemas_validation_and_normalization(client: AsyncClient, create_test_user, test_catalogs):
    """Bug #15: Validação e normalização de patrimony_number, mac_address e printer_identifier."""
    tecnico = create_test_user(email="tec_bug15@empresa.com", role="tecnico")
    token = create_access_token({"sub": str(tecnico.id), "role": "tecnico"})
    client.cookies.set("access_token", token)

    # Patrimônio com apenas espaços -> 422
    res_pat_space = await client.post(
        "/api/v1/equipments",
        json={
            "patrimony_number": "    ",
            "equipment_type_id": test_catalogs["type"].id,
            "sector_id": test_catalogs["sector_ti"].id,
            "status_id": test_catalogs["status_em_uso"].id,
        },
    )
    assert res_pat_space.status_code == 422

    # MAC inválido -> 422
    res_bad_mac = await client.post(
        "/api/v1/equipments",
        json={
            "patrimony_number": "PAT-MAC-BAD",
            "equipment_type_id": test_catalogs["type"].id,
            "sector_id": test_catalogs["sector_ti"].id,
            "status_id": test_catalogs["status_em_uso"].id,
            "mac_address": "nao-e-mac",
        },
    )
    assert res_bad_mac.status_code == 422

    # Strings vazias convertidas para None sem causar conflito 409 no 2º cadastro
    res_empty_1 = await client.post(
        "/api/v1/equipments",
        json={
            "patrimony_number": "PAT-EMPTY-1",
            "equipment_type_id": test_catalogs["type"].id,
            "sector_id": test_catalogs["sector_ti"].id,
            "status_id": test_catalogs["status_em_uso"].id,
            "printer_identifier": "",
            "mac_address": "",
            "serial_number": "",
            "hostname": "",
        },
    )
    assert res_empty_1.status_code == 201
    assert res_empty_1.json()["printer_identifier"] is None
    assert res_empty_1.json()["mac_address"] is None

    # Segundo cadastro com strings vazias NÃO colide
    res_empty_2 = await client.post(
        "/api/v1/equipments",
        json={
            "patrimony_number": "PAT-EMPTY-2",
            "equipment_type_id": test_catalogs["type"].id,
            "sector_id": test_catalogs["sector_ti"].id,
            "status_id": test_catalogs["status_em_uso"].id,
            "printer_identifier": "",
            "mac_address": "",
        },
    )
    assert res_empty_2.status_code == 201


@pytest.mark.anyio
async def test_bug_07_16_maintenance_state_machine(
    client: AsyncClient, create_test_user, test_catalogs, db_session: Session
):
    """Bug #16: Máquina de estados de manutenção e restauração de status soft-deleted."""
    tecnico = create_test_user(email="tec_bug16@empresa.com", role="tecnico")
    token = create_access_token({"sub": str(tecnico.id), "role": "tecnico"})
    client.cookies.set("access_token", token)

    eq_res = await client.post(
        "/api/v1/equipments",
        json={
            "patrimony_number": "PAT-MAINT-1",
            "equipment_type_id": test_catalogs["type"].id,
            "sector_id": test_catalogs["sector_ti"].id,
            "status_id": test_catalogs["status_em_uso"].id,
        },
    )
    eq_id = eq_res.json()["id"]

    # Inicia manutenção
    maint_res = await client.post(
        f"/api/v1/equipments/{eq_id}/maintenances",
        json={"maintenance_type_id": test_catalogs["maint_prev"].id},
    )
    assert maint_res.status_code == 201
    maint_id = maint_res.json()["id"]

    # Tentativa de alterar status_id manualmente com manutenção aberta -> 409 Conflict
    upd_status_conflict = await client.put(
        f"/api/v1/equipments/{eq_id}",
        json={"status_id": test_catalogs["status_em_uso"].id},
    )
    assert upd_status_conflict.status_code == 409
    assert "manutenção em andamento" in upd_status_conflict.json()["detail"]

    # Tentativa de concluir via PUT /maintenances/{id} -> 400
    now = datetime.now(timezone.utc)
    upd_maint_complete = await client.put(
        f"/api/v1/equipments/{eq_id}/maintenances/{maint_id}",
        json={"completed_at": now.isoformat()},
    )
    assert upd_maint_complete.status_code == 400
    assert "/complete" in upd_maint_complete.json()["detail"]

    # Conclusão correta via /complete
    complete_res = await client.post(
        f"/api/v1/equipments/{eq_id}/maintenances/{maint_id}/complete",
        json={"new_status_id": test_catalogs["status_em_uso"].id},
    )
    assert complete_res.status_code == 200

    # Testa restauração de status "Em manutenção" soft-deleted
    status_maint = test_catalogs["status_em_manutencao"]
    status_maint.deleted_at = datetime.now(timezone.utc)
    db_session.flush()

    # Nova manutenção restaura o status
    maint_res_2 = await client.post(
        f"/api/v1/equipments/{eq_id}/maintenances",
        json={"maintenance_type_id": test_catalogs["maint_prev"].id},
    )
    assert maint_res_2.status_code == 201
    db_session.refresh(status_maint)
    assert status_maint.deleted_at is None


@pytest.mark.anyio
async def test_bug_08_20_movements_validation(
    client: AsyncClient, create_test_user, test_catalogs, db_session: Session
):
    """Bug #20: Validação de setores e equipamento ativo em MovementsUseCase."""
    tecnico = create_test_user(email="tec_bug20@empresa.com", role="tecnico")
    token = create_access_token({"sub": str(tecnico.id), "role": "tecnico"})
    client.cookies.set("access_token", token)

    eq_res = await client.post(
        "/api/v1/equipments",
        json={
            "patrimony_number": "PAT-MOV-1",
            "equipment_type_id": test_catalogs["type"].id,
            "sector_id": test_catalogs["sector_ti"].id,
            "status_id": test_catalogs["status_em_uso"].id,
        },
    )
    eq_id = eq_res.json()["id"]

    # Cria movimentação válida
    mov_res = await client.post(
        f"/api/v1/equipments/{eq_id}/movements",
        json={
            "origin_sector_id": test_catalogs["sector_ti"].id,
            "destination_sector_id": test_catalogs["sector_com"].id,
        },
    )
    assert mov_res.status_code == 201
    mov_id = mov_res.json()["id"]

    # PUT com setor inexistente -> 400
    res_bad_sec = await client.put(
        f"/api/v1/equipments/{eq_id}/movements/{mov_id}",
        json={"destination_sector_id": 99999},
    )
    assert res_bad_sec.status_code == 400
    assert "não encontrado" in res_bad_sec.json()["detail"]

    # PUT com data futura -> 400 sem corromper objeto
    future_date = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    res_future = await client.put(
        f"/api/v1/equipments/{eq_id}/movements/{mov_id}",
        json={"movement_date": future_date},
    )
    assert res_future.status_code == 400
    assert "futura" in res_future.json()["detail"]


@pytest.mark.anyio
async def test_bug_10_27_ilike_escape_and_invalid_token(
    client: AsyncClient, create_test_user, test_catalogs, db_session: Session
):
    """Bug #27: Escape de curingas em ILIKE e captura de InvalidToken em /windows-key."""
    tecnico = create_test_user(email="tec_bug27@empresa.com", role="tecnico")
    token = create_access_token({"sub": str(tecnico.id), "role": "tecnico"})
    client.cookies.set("access_token", token)

    # 1. ILIKE Escape
    eq1 = Equipment(
        patrimony_number="PAT_100",
        equipment_type_id=test_catalogs["type"].id,
        sector_id=test_catalogs["sector_ti"].id,
        status_id=test_catalogs["status_em_uso"].id,
    )
    eq2 = Equipment(
        patrimony_number="PATX100",
        equipment_type_id=test_catalogs["type"].id,
        sector_id=test_catalogs["sector_ti"].id,
        status_id=test_catalogs["status_em_uso"].id,
    )
    db_session.add_all([eq1, eq2])
    db_session.commit()

    # Busca com "_" deve casar apenas PAT_100 (não PATX100)
    res_search = await client.get("/api/v1/equipments", params={"patrimony_number": ["PAT_100"]})
    assert res_search.status_code == 200
    items = res_search.json()["items"]
    assert len(items) == 1
    assert items[0]["patrimony_number"] == "PAT_100"

    # 2. InvalidToken em /windows-key
    eq_corrupt = Equipment(
        patrimony_number="PAT-CORRUPT",
        windows_product_key_encrypted="invalid_fernet_token_garbage",
        equipment_type_id=test_catalogs["type"].id,
        sector_id=test_catalogs["sector_ti"].id,
        status_id=test_catalogs["status_em_uso"].id,
    )
    db_session.add(eq_corrupt)
    db_session.commit()

    res_corrupt = await client.get(f"/api/v1/equipments/{eq_corrupt.id}/windows-key")
    assert res_corrupt.status_code == 422
    assert "Não foi possível decriptografar" in res_corrupt.json()["detail"]


@pytest.mark.anyio
async def test_tags_single_match_and_not_found(client: AsyncClient, create_test_user, db_session: Session):
    """Bug #1: PUT e DELETE /tags/{id} sem category funcionam se houver 1 match e retornam 404 se não houver."""
    tecnico = create_test_user(email="tec_tags_extra@empresa.com", role="tecnico")
    token = create_access_token({"sub": str(tecnico.id), "role": "tecnico"})
    client.cookies.set("access_token", token)

    # 404 quando ID não existe em nenhuma categoria
    res_404_put = await client.put("/api/v1/equipments/tags/999999", json={"name": "Inexistente"})
    assert res_404_put.status_code == 404

    res_404_del = await client.delete("/api/v1/equipments/tags/999999")
    assert res_404_del.status_code == 404

    # Tag com ID único (só em EquipmentType)
    unique_type = EquipmentType(id=7777, name="Tipo Unico")
    db_session.add(unique_type)
    db_session.commit()

    res_put_ok = await client.put("/api/v1/equipments/tags/7777", json={"name": "Tipo Unico Atualizado"})
    assert res_put_ok.status_code == 200
    assert res_put_ok.json()["name"] == "Tipo Unico Atualizado"

    res_del_ok = await client.delete("/api/v1/equipments/tags/7777")
    assert res_del_ok.status_code == 200


def test_update_equipment_sector_user_validation(db_session: Session, test_catalogs, create_test_user):
    """Bug #20: Validação de usuário ao atualizar setor de equipamento."""
    user = create_test_user(email="user_sec_audit@empresa.com", role="tecnico")
    use_case = UpdateEquipmentUseCase(db_session)
    eq = Equipment(
        patrimony_number="PAT-SEC-AUDIT",
        equipment_type_id=test_catalogs["type"].id,
        sector_id=test_catalogs["sector_ti"].id,
        status_id=test_catalogs["status_em_uso"].id,
    )
    db_session.add(eq)
    db_session.commit()

    # Usuário inexistente
    with pytest.raises(ValueError, match="não encontrado ou está inativo"):
        use_case.execute(
            eq.id,
            EquipmentUpdate(sector_id=test_catalogs["sector_com"].id),
            performed_by_user_id=999999,
        )

    # Nenhum usuário ativo no sistema
    db_session.query(User).update({User.deleted_at: datetime.now(timezone.utc)})
    db_session.commit()

    with pytest.raises(ValueError, match="Não há usuário ativo no sistema"):
        use_case.execute(
            eq.id,
            EquipmentUpdate(sector_id=test_catalogs["sector_dir"].id),
            performed_by_user_id=None,
        )


def test_movements_integrity_error_and_deleted_sector(db_session: Session, test_catalogs, create_test_user):
    """Bug #20: Validação de integridade e setores deletados em movimentações."""
    user = create_test_user(email="user_mov_integ@empresa.com", role="tecnico")
    movements_uc = MovementsUseCase(db_session)
    eq = Equipment(
        patrimony_number="PAT-MOV-INTEG",
        equipment_type_id=test_catalogs["type"].id,
        sector_id=test_catalogs["sector_ti"].id,
        status_id=test_catalogs["status_em_uso"].id,
    )
    db_session.add(eq)
    db_session.commit()

    ti_id = test_catalogs["sector_ti"].id
    com_id = test_catalogs["sector_com"].id

    # Setor de destino inativo (soft deleted)
    deleted_sector = Sector(name="Setor Deletado", deleted_at=datetime.now(timezone.utc))
    db_session.add(deleted_sector)
    db_session.commit()

    with pytest.raises(ValueError, match="Setor de destino.*não encontrado ou está inativo"):
        movements_uc.record_movement(
            eq.id,
            EquipmentMovementCreate(
                origin_sector_id=ti_id,
                destination_sector_id=deleted_sector.id,
                movement_date=datetime.now(timezone.utc),
            ),
            performed_by_user_id=user.id,
        )

    # Simular IntegrityError em record_movement
    from sqlalchemy.exc import IntegrityError
    with db_session.no_autoflush:
        with patch.object(db_session, "flush", side_effect=IntegrityError("stmt", "params", "orig")):
            with pytest.raises(ValueError, match="Erro de integridade referencial ao registrar movimentação"):
                movements_uc.record_movement(
                    eq.id,
                    EquipmentMovementCreate(
                        origin_sector_id=ti_id,
                        destination_sector_id=com_id,
                        movement_date=datetime.now(timezone.utc),
                    ),
                    performed_by_user_id=user.id,
                )

    # Criar movimentação válida para testar update_movement
    mov = movements_uc.record_movement(
        eq.id,
        EquipmentMovementCreate(
            origin_sector_id=ti_id,
            destination_sector_id=com_id,
            movement_date=datetime.now(timezone.utc),
        ),
        performed_by_user_id=user.id,
    )

    # Simular IntegrityError em update_movement
    with db_session.no_autoflush:
        with patch.object(db_session, "flush", side_effect=IntegrityError("stmt", "params", "orig")):
            with pytest.raises(ValueError, match="Erro de integridade referencial ao atualizar movimentação"):
                movements_uc.update_movement(
                    eq.id,
                    mov.id,
                    EquipmentMovementUpdate(notes="Teste erro de integridade"),
                )

    # update_movement em equipamento inexistente
    with pytest.raises(KeyError, match="não foi encontrado ou está inativo"):
        movements_uc.update_movement(
            999999,
            mov.id,
            EquipmentMovementUpdate(notes="Equipamento ausente"),
        )

    # update_movement com setor de origem inativo/deletado
    with pytest.raises(ValueError, match="Setor de origem.*não encontrado ou está inativo"):
        movements_uc.update_movement(
            eq.id,
            mov.id,
            EquipmentMovementUpdate(origin_sector_id=deleted_sector.id),
        )


def test_update_equipment_and_schema_coverage_branches(
    db_session: Session, test_catalogs, create_test_user
):
    """Cobre branches residuais de validação de patrimônio e atualização de setor com usuário válido."""
    # Schema validate_patrimony_str com None
    schema_none = EquipmentUpdate(patrimony_number=None)
    assert schema_none.patrimony_number is None

    user = create_test_user(email="user_valid_cov@empresa.com", role="tecnico")
    use_case = UpdateEquipmentUseCase(db_session)
    eq = Equipment(
        patrimony_number="PAT-COV-BRANCH",
        equipment_type_id=test_catalogs["type"].id,
        sector_id=test_catalogs["sector_ti"].id,
        status_id=test_catalogs["status_em_uso"].id,
    )
    db_session.add(eq)
    db_session.commit()

    # Atualização de setor informando usuário ativo válido
    updated = use_case.execute(
        eq.id,
        EquipmentUpdate(sector_id=test_catalogs["sector_com"].id),
        performed_by_user_id=user.id,
    )
    assert updated.sector_id == test_catalogs["sector_com"].id

    # Atualização mantendo o mesmo número de patrimônio (case-insensitive)
    same_pat = use_case.execute(
        eq.id,
        EquipmentUpdate(patrimony_number="pat-cov-branch"),
        performed_by_user_id=user.id,
    )
    assert same_pat.patrimony_number == "PAT-COV-BRANCH"

    # Defesa em profundidade: patrimônio somente espaços bypassando validação Pydantic
    blank_payload = EquipmentUpdate.model_construct(
        patrimony_number="   ",
        _fields_set={"patrimony_number"},
    )
    with pytest.raises(ValueError, match="Número de patrimônio não pode ser vazio"):
        use_case.execute(eq.id, blank_payload, performed_by_user_id=user.id)

    # Cobertura de started_at naive em complete_maintenance (independente de dialeto PostgreSQL/SQLite)
    from src.domain.models import EquipmentMaintenance
    from src.domain.schemas import EquipmentMaintenanceComplete

    maint_uc = MaintenancesUseCase(db_session)
    maint = EquipmentMaintenance(
        equipment_id=eq.id,
        maintenance_type_id=test_catalogs["maint_prev"].id,
        performed_by_user_id=user.id,
        description="Manutenção teste naive",
        started_at=datetime(2025, 1, 1, 10, 0, 0, tzinfo=timezone.utc),
    )
    db_session.add(maint)
    db_session.flush()
    maint.started_at = datetime(2025, 1, 1, 10, 0, 0)  # naive datetime
    with patch.object(maint_uc.maint_repo, "get_by_id", return_value=maint):
        done_maint = maint_uc.complete_maintenance(
            eq.id,
            maint.id,
            EquipmentMaintenanceComplete(
                new_status_id=test_catalogs["status_em_uso"].id,
                completed_at=datetime(2025, 1, 1, 12, 0, 0, tzinfo=timezone.utc),
            ),
        )
    assert done_maint.completed_at is not None


