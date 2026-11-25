"""Testes unitários para os casos de uso de importação de planilhas."""
from datetime import datetime, timezone
import pytest
from sqlalchemy.orm import Session
from src.core.security import decrypt_windows_product_key
from src.domain.models import Equipment, EquipmentType, Sector, EquipmentStatus
from src.infrastructure.repositories import (
    EquipmentRepository,
    CatalogsRepository,
)
from src.use_cases.import_spreadsheet_use_cases import (
    PreviewSpreadsheetUseCase,
    ExecuteSpreadsheetImportUseCase,
)
from tests.test_spreadsheet_parser import create_mock_excel


def test_preview_spreadsheet_use_case():
    headers = ["TIPO", "LOCALIZAÇÃO", "SITUAÇÃO", "DESCRIÇÃO", "Nº PATRIMÔNIO", "Nº SÉRIE", "ÚLTIMA MANUTENÇÃO"]
    rows = [headers]
    for i in range(15):
        rows.append(["DESKTOP", f"SALA {i}", "EM USO", f"PC {i}", f"PAT-{i}", f"SN-{i}", datetime(2023, 1, 1)])

    excel_bytes = create_mock_excel("Patrimônio", rows)
    use_case = PreviewSpreadsheetUseCase()
    preview = use_case.execute(excel_bytes, "inventario.xlsx")

    assert preview.total_rows == 15
    assert len(preview.sample_rows) == 10
    assert preview.detected_sheet == "Patrimônio"
    assert preview.sample_rows[0].patrimony_number == "PAT-0"
    assert preview.sample_rows[0].last_maintenance_at == "01/01/2023"


def test_execute_spreadsheet_import_empty_rows(db_session: Session):
    headers = ["TIPO", "LOCALIZAÇÃO", "SITUAÇÃO", "DESCRIÇÃO"]
    excel_bytes = create_mock_excel("Patrimônio", [headers])
    use_case = ExecuteSpreadsheetImportUseCase(db_session)
    result = use_case.execute(excel_bytes, "vazio.xlsx")

    assert result.success is True
    assert result.total_rows == 0
    assert result.created_count == 0


def test_execute_spreadsheet_import_creation_and_catalogs(db_session: Session):
    headers = [
        "TIPO", "LOCALIZAÇÃO", "SITUAÇÃO", "DESCRIÇÃO", "Nº PATRIMÔNIO",
        "Nº SÉRIE", "MARCA", "ÚLTIMA MANUTENÇÃO", "HISTÓRICO DE MOVIMENTAÇÕES", "OBSERVAÇÕES"
    ]
    row1 = [
        "NOTEBOOK", "SALA DIRETORIA", "EM USO", "Dell Latitude 5420", "PAT-1001",
        "SN-NOTE-1", "Dell", "10/05/2023", "Troca de teclado e limpeza", "Uso exclusivo da gerência"
    ]
    row_sem_ident = [
        "PERIFÉRICO", "ALMOXARIFADO", "OCIOSO", "Mouse USB", None,
        None, "Logitech", None, None, "Reserva de estoque"
    ]

    excel_bytes = create_mock_excel("Patrimônio", [headers, row1, row_sem_ident])
    use_case = ExecuteSpreadsheetImportUseCase(db_session)
    result = use_case.execute(excel_bytes, "lote1.xlsx")

    assert result.success is True
    assert result.total_rows == 2
    assert result.created_count == 2
    assert result.updated_count == 0
    assert result.catalogs_created_count >= 4  # NOTEBOOK, PERIFÉRICO, SALA DIRETORIA, ALMOXARIFADO, etc.
    assert result.maintenances_created_count == 1

    # Valida no banco
    eq_repo = EquipmentRepository(db_session)
    eq1 = eq_repo.get_by_patrimony_number("PAT-1001")
    assert eq1 is not None
    assert eq1.description == "Dell Latitude 5420"
    assert eq1.serial_number == "SN-NOTE-1"
    assert eq1.notes == "Uso exclusivo da gerência"
    assert len(eq1.maintenances) == 1
    assert eq1.maintenances[0].description == "Troca de teclado e limpeza"
    assert eq1.maintenances[0].started_at.astimezone(timezone.utc).strftime("%Y-%m-%d") == "2023-05-10"

    # Valida criação do catálogo
    cat_repo = CatalogsRepository(db_session)
    cat_note = cat_repo.get_by_name_lower(EquipmentType, "NOTEBOOK")
    assert cat_note is not None


def test_execute_spreadsheet_import_upsert_all_fields(db_session: Session, test_catalogs):
    eq_repo = EquipmentRepository(db_session)
    type_id = test_catalogs["type"].id
    sector_id = test_catalogs["sector_ti"].id
    status_id = test_catalogs["status_ocioso"].id

    # Cria equipamento inicial com apenas serial
    eq_existing = Equipment(
        patrimony_number="PAT-TEMP-1",
        equipment_type_id=type_id,
        sector_id=sector_id,
        status_id=status_id,
        description="Equipamento Antigo",
        serial_number="SN-MATCH-1",
        brand=None,
        hostname=None,
        windows_product_key_encrypted=None,
        notes=None,
    )
    eq_repo.create(eq_existing)

    # Cria equipamento inicial com apenas patrimônio
    eq_existing_pat = Equipment(
        patrimony_number="PAT-MATCH-2",
        equipment_type_id=type_id,
        sector_id=sector_id,
        status_id=status_id,
        description="Monitor Antigo",
        serial_number=None,
    )
    eq_repo.create(eq_existing_pat)
    db_session.flush()

    # Planilha atualizando ambos
    headers = [
        "TIPO", "LOCALIZAÇÃO", "SITUAÇÃO", "DESCRIÇÃO", "Nº PATRIMÔNIO",
        "Nº SÉRIE", "MARCA", "ÚLTIMA MANUTENÇÃO", "HISTÓRICO DE MOVIMENTAÇÕES",
        "HOSTNAME", "MODELO", "CHAVE WINDOWS", "OBSERVAÇÕES", "IP", "MAC"
    ]
    row1 = [
        "DESKTOP", "TI", "EM USO", "Desktop Atualizado Completo", "PAT-TEMP-1",
        "SN-MATCH-1", "HP", "01/02/2024", "Manutenção realizada",
        "HOST-100", "OptiPlex 7090", "AAAAA-BBBBB-CCCCC-DDDDD-EEEEE", "Observação nova 1",
        "192.168.1.50", "AA:BB:CC:DD:EE:01"
    ]
    row2 = [
        "DESKTOP", "TI", "EM USO", "Monitor Atualizado Completo", "PAT-MATCH-2",
        "SN-FILLED-2", "Dell", "05/03/2024", None,
        "HOST-200", "Dell UltraSharp", "11111-22222-33333-44444-55555", "Observação nova 2",
        "192.168.1.51", "AA:BB:CC:DD:EE:02"
    ]
    excel_bytes = create_mock_excel("Patrimônio", [headers, row1, row2])

    use_case = ExecuteSpreadsheetImportUseCase(db_session)
    result = use_case.execute(excel_bytes, "update_all.xlsx")

    assert result.success is True
    assert result.updated_count == 2
    assert result.created_count == 0

    # Verifica atualização de todos os campos
    db_session.refresh(eq_existing)
    assert eq_existing.hostname == "HOST-100"
    assert eq_existing.model == "OptiPlex 7090"
    assert decrypt_windows_product_key(eq_existing.windows_product_key_encrypted) == "AAAAA-BBBBB-CCCCC-DDDDD-EEEEE"
    assert eq_existing.notes == "Observação nova 1"
    assert eq_existing.brand == "HP"
    assert eq_existing.ip_address == "192.168.1.50"
    assert eq_existing.mac_address.lower() == "aa:bb:cc:dd:ee:01"

    db_session.refresh(eq_existing_pat)
    assert eq_existing_pat.serial_number == "SN-FILLED-2"
    assert eq_existing_pat.hostname == "HOST-200"


def test_execute_spreadsheet_import_rollback_on_error(db_session: Session, monkeypatch):
    headers = ["TIPO", "LOCALIZAÇÃO", "SITUAÇÃO", "DESCRIÇÃO", "Nº PATRIMÔNIO", "Nº SÉRIE"]
    row = ["DESKTOP", "TI", "EM USO", "PC Teste", "PAT-FAIL", "SN-FAIL"]
    excel_bytes = create_mock_excel("Patrimônio", [headers, row])

    use_case = ExecuteSpreadsheetImportUseCase(db_session)

    # Simula erro de banco durante o flush/commit
    def mock_create(self, eq):
        raise RuntimeError("Falha forçada de banco de dados")

    monkeypatch.setattr(EquipmentRepository, "create", mock_create)

    with pytest.raises(RuntimeError, match="Falha forçada de banco de dados"):
        use_case.execute(excel_bytes, "falha.xlsx")

    # Verifica que não salvou
    eq_repo = EquipmentRepository(db_session)
    assert eq_repo.get_by_patrimony_number("PAT-FAIL") is None


def test_execute_spreadsheet_import_edge_branches(db_session: Session, test_catalogs):
    cat_repo = CatalogsRepository(db_session)
    eq_repo = EquipmentRepository(db_session)

    # 1. Catálogo deletado que deve ser restaurado
    deleted_type = EquipmentType(name="Projetor", deleted_at=datetime.now(timezone.utc))
    cat_repo.create(deleted_type)

    # 2. Equipamento deletado que deve ser restaurado, com serial e patrimônio vazio
    deleted_eq = Equipment(
        patrimony_number="",
        serial_number="SN-RESTORE-IMPORT",
        equipment_type_id=test_catalogs["type"].id,
        sector_id=test_catalogs["sector_ti"].id,
        status_id=test_catalogs["status_em_uso"].id,
        deleted_at=datetime.now(timezone.utc),
    )
    eq_repo.create(deleted_eq)
    db_session.flush()

    headers = [
        "TIPO", "LOCALIZAÇÃO", "SITUAÇÃO", "DESCRIÇÃO", "Nº PATRIMÔNIO",
        "Nº SÉRIE", "IP", "CHAVE WINDOWS"
    ]
    # row com tipo deletado, IP inválido, sem chave windows, preenchendo serial
    row = [
        "Projetor", "TI", "EM USO", "Projetor Epson", "PAT-RESTORE-01",
        "SN-RESTORE-IMPORT", "999.999.999.999", None
    ]
    excel_bytes = create_mock_excel("Patrimônio", [headers, row])

    use_case = ExecuteSpreadsheetImportUseCase(db_session)
    result = use_case.execute(excel_bytes, "restore_test.xlsx")

    assert result.success is True
    assert result.updated_count == 1

    db_session.refresh(deleted_type)
    assert deleted_type.deleted_at is None

    db_session.refresh(deleted_eq)
    assert deleted_eq.deleted_at is None
    assert deleted_eq.serial_number == "SN-RESTORE-IMPORT"
    assert deleted_eq.ip_address is None


def test_round_trip_export_reimport_preserves_windows_key_and_no_duplicate_maint(
    db_session: Session, test_catalogs
):
    from src.core.security import encrypt_windows_product_key, decrypt_windows_product_key
    from src.infrastructure.spreadsheet_exporter import generate_equipments_excel
    from src.domain.models import EquipmentMaintenance, MaintenanceType

    eq_repo = EquipmentRepository(db_session)
    cat_repo = CatalogsRepository(db_session)

    # 1. Cria equipamento com chave do Windows e 1 manutenção
    maint_type = cat_repo.get_by_name_lower(MaintenanceType, "Corretiva")
    if not maint_type:
        maint_type = MaintenanceType(name="Corretiva")
        cat_repo.create(maint_type)
        db_session.flush()

    raw_key = "ABCDE-12345-FGHIJ-67890-KLMNO"
    eq = Equipment(
        patrimony_number="PAT-ROUND-01",
        serial_number="SN-ROUND-01",
        description="Notebook Roundtrip Original",
        equipment_type_id=test_catalogs["type"].id,
        sector_id=test_catalogs["sector_ti"].id,
        status_id=test_catalogs["status_em_uso"].id,
        windows_product_key_encrypted=encrypt_windows_product_key(raw_key),
    )
    eq_repo.create(eq)
    db_session.flush()

    maint = EquipmentMaintenance(
        equipment_id=eq.id,
        started_at=datetime(2023, 8, 15, tzinfo=timezone.utc),
        completed_at=datetime(2023, 8, 15, tzinfo=timezone.utc),
        maintenance_type_id=maint_type.id,
        description="Troca de bateria",
        notes=None,
    )
    db_session.add(maint)
    db_session.commit()

    # 2. Exporta a planilha (contém chave mascarada •••••••••••••••• e histórico formatado)
    db_session.refresh(eq)
    excel_bytes = generate_equipments_excel([eq])

    # 3. Reimporta a planilha exportada
    use_case = ExecuteSpreadsheetImportUseCase(db_session)
    result = use_case.execute(excel_bytes, "export_reimport.xlsx")

    assert result.success is True
    assert result.updated_count == 1
    assert result.maintenances_created_count == 0  # Deduplicou! Não inseriu duplicata

    # 4. Valida preservação no banco
    db_session.refresh(eq)
    assert decrypt_windows_product_key(eq.windows_product_key_encrypted) == raw_key
    assert len(eq.maintenances) == 1
    assert eq.description == "Notebook Roundtrip Original"


def test_second_import_without_patrimony_generates_unique_synthetic(db_session: Session):
    headers = ["TIPO", "LOCALIZAÇÃO", "SITUAÇÃO", "DESCRIÇÃO"]
    row_a = ["DESKTOP", "CTM", "EM USO", "PC 1 sem pat"]
    row_b = ["DESKTOP", "CTM", "EM USO", "PC 2 sem pat"]

    excel1 = create_mock_excel("Patrimônio", [headers, row_a, row_b])
    use_case = ExecuteSpreadsheetImportUseCase(db_session)
    res1 = use_case.execute(excel1, "lote1.xlsx")

    assert res1.success is True
    assert res1.created_count == 2

    # Segunda importação de outro lote também sem patrimônio
    row_c = ["NOTEBOOK", "TI", "EM USO", "Note 3 sem pat"]
    row_d = ["NOTEBOOK", "TI", "EM USO", "Note 4 sem pat"]
    excel2 = create_mock_excel("Patrimônio", [headers, row_c, row_d])
    res2 = use_case.execute(excel2, "lote2.xlsx")

    assert res2.success is True
    assert res2.created_count == 2
    assert res2.errors == []

    # Valida no banco que temos 4 patrimônios IMPORT- distintos
    from sqlalchemy import select
    pats = [eq.patrimony_number for eq in db_session.execute(select(Equipment)).scalars().all()]
    import_pats = [p for p in pats if p and p.startswith("IMPORT-")]
    assert len(import_pats) >= 4
    assert len(set(import_pats)) == len(import_pats)


def test_import_preserves_description_when_sheet_lacks_it(db_session: Session, test_catalogs):
    eq_repo = EquipmentRepository(db_session)
    eq = Equipment(
        patrimony_number="PAT-DESC-01",
        description="Descrição Importante Já Existente",
        equipment_type_id=test_catalogs["type"].id,
        sector_id=test_catalogs["sector_ti"].id,
        status_id=test_catalogs["status_em_uso"].id,
    )
    eq_repo.create(eq)
    db_session.commit()

    # Planilha sem coluna de descrição
    headers = ["TIPO", "LOCALIZAÇÃO", "SITUAÇÃO", "Nº PATRIMÔNIO"]
    row = ["NOTEBOOK", "DIRETORIA", "EM USO", "PAT-DESC-01"]
    excel_bytes = create_mock_excel("Patrimônio", [headers, row])

    use_case = ExecuteSpreadsheetImportUseCase(db_session)
    result = use_case.execute(excel_bytes, "sem_desc.xlsx")

    assert result.success is True
    assert result.updated_count == 1
    db_session.refresh(eq)
    assert eq.description == "Descrição Importante Já Existente"


def test_import_uniqueness_conflicts_isolated_by_row(db_session: Session, test_catalogs):
    eq_repo = EquipmentRepository(db_session)
    eq_ativo = Equipment(
        patrimony_number="PAT-ACT-01",
        hostname="HOST-EXISTENTE",
        ip_address="192.168.10.100",
        mac_address="AA:BB:CC:11:22:33",
        printer_identifier="PRN-EXISTENTE",
        serial_number="SN-EXISTENTE",
        equipment_type_id=test_catalogs["type"].id,
        sector_id=test_catalogs["sector_ti"].id,
        status_id=test_catalogs["status_em_uso"].id,
    )
    eq_repo.create(eq_ativo)
    db_session.commit()

    headers = [
        "TIPO", "LOCALIZAÇÃO", "SITUAÇÃO", "DESCRIÇÃO", "Nº PATRIMÔNIO",
        "HOSTNAME", "IP", "MAC", "ID IMPRESSORA", "Nº SÉRIE"
    ]
    # Conflito de hostname
    row_host_conflict = ["DESKTOP", "TI", "EM USO", "PC", "PAT-CONF-01", "HOST-EXISTENTE", None, None, None, "SN-NEW-1"]
    # Conflito de IP
    row_ip_conflict = ["DESKTOP", "TI", "EM USO", "PC", "PAT-CONF-02", "HOST-NEW-2", "192.168.10.100", None, None, "SN-NEW-2"]
    # Conflito de MAC
    row_mac_conflict = ["DESKTOP", "TI", "EM USO", "PC", "PAT-CONF-03", "HOST-NEW-3", None, "AA:BB:CC:11:22:33", None, "SN-NEW-3"]
    # Conflito de printer
    row_prn_conflict = ["DESKTOP", "TI", "EM USO", "PC", "PAT-CONF-04", "HOST-NEW-4", None, None, "PRN-EXISTENTE", "SN-NEW-4"]
    # Conflito de serial
    row_sn_conflict = ["DESKTOP", "TI", "EM USO", "PC", "PAT-CONF-05", "HOST-NEW-5", None, None, None, "SN-EXISTENTE"]
    # Linha válida
    row_ok = ["DESKTOP", "TI", "EM USO", "PC OK", "PAT-OK-01", "HOST-OK", "192.168.10.200", "AA:BB:CC:99:99:99", "PRN-OK", "SN-OK"]

    excel_bytes = create_mock_excel(
        "Patrimônio",
        [headers, row_host_conflict, row_ip_conflict, row_mac_conflict, row_prn_conflict, row_sn_conflict, row_ok]
    )
    use_case = ExecuteSpreadsheetImportUseCase(db_session)
    result = use_case.execute(excel_bytes, "conflicts.xlsx")

    assert result.success is True
    assert result.created_count == 1  # Apenas a linha válida foi inserida
    assert len(result.errors) == 5
    assert any("Hostname 'HOST-EXISTENTE'" in e for e in result.errors)
    assert any("Endereço IP '192.168.10.100'" in e for e in result.errors)
    assert any("Endereço MAC 'AA:BB:CC:11:22:33'" in e for e in result.errors)
    assert any("Identificador de impressora 'PRN-EXISTENTE'" in e for e in result.errors)
    assert any("Nº de Série 'SN-EXISTENTE'" in e for e in result.errors)


def test_import_helpers_and_error_branches():
    from src.use_cases.import_spreadsheet_use_cases import (
        _is_masked_windows_key,
        _validate_mac_address,
    )
    # _is_masked_windows_key
    assert _is_masked_windows_key(None) is False
    assert _is_masked_windows_key("") is False
    assert _is_masked_windows_key("   ") is False
    assert _is_masked_windows_key("••••••••••••••••") is True
    assert _is_masked_windows_key("*****") is True
    assert _is_masked_windows_key("•••-•••") is True
    assert _is_masked_windows_key("AAAAA-BBBBB-CCCCC-DDDDD-EEEEE") is False

    # _validate_mac_address
    assert _validate_mac_address(None) is None
    assert _validate_mac_address("") is None
    assert _validate_mac_address("   ") is None
    assert _validate_mac_address("AA:BB:CC:DD:EE:FF") == "AA:BB:CC:DD:EE:FF"
    assert _validate_mac_address("aa-bb-cc-dd-ee-ff") == "aa-bb-cc-dd-ee-ff"
    with pytest.raises(ValueError, match="Endereço MAC inválido"):
        _validate_mac_address("123.456")


def test_execute_import_all_rows_fail_message(db_session: Session):
    headers = ["TIPO", "LOCALIZAÇÃO", "SITUAÇÃO", "DESCRIÇÃO", "MAC"]
    row_bad = ["DESKTOP", "CTM", "EM USO", "PC", "MAC_INVALIDO"]
    excel_bytes = create_mock_excel("Patrimônio", [headers, row_bad])

    use_case = ExecuteSpreadsheetImportUseCase(db_session)
    result = use_case.execute(excel_bytes, "falha_total.xlsx")

    assert result.success is False
    assert result.created_count == 0
    assert result.updated_count == 0
    assert len(result.errors) == 1
    assert "Falha na importação" in result.message


def test_execute_import_existing_empty_description_filled(db_session: Session, test_catalogs):
    eq_repo = EquipmentRepository(db_session)
    eq = Equipment(
        patrimony_number="PAT-NODESC-01",
        description="",
        equipment_type_id=test_catalogs["type"].id,
        sector_id=test_catalogs["sector_ti"].id,
        status_id=test_catalogs["status_em_uso"].id,
    )
    eq_repo.create(eq)
    db_session.commit()

    # Planilha sem coluna de descrição -> fallback eq_type preenche se descrição anterior era vazia
    headers = ["TIPO", "LOCALIZAÇÃO", "SITUAÇÃO", "Nº PATRIMÔNIO"]
    row = ["NOTEBOOK", "DIRETORIA", "EM USO", "PAT-NODESC-01"]
    excel_bytes = create_mock_excel("Patrimônio", [headers, row])

    use_case = ExecuteSpreadsheetImportUseCase(db_session)
    result = use_case.execute(excel_bytes, "fill_desc.xlsx")

    assert result.success is True
    db_session.refresh(eq)
    assert eq.description == "NOTEBOOK"


def test_execute_import_maintenance_deduplication_date_prefix(db_session: Session, test_catalogs):
    from src.domain.models import MaintenanceType, EquipmentMaintenance
    eq_repo = EquipmentRepository(db_session)
    cat_repo = CatalogsRepository(db_session)
    maint_type = cat_repo.get_by_name_lower(MaintenanceType, "Histórico Importado")
    if not maint_type:
        maint_type = MaintenanceType(name="Histórico Importado")
        cat_repo.create(maint_type)
        db_session.flush()

    eq = Equipment(
        patrimony_number="PAT-MAINT-DEDUP",
        equipment_type_id=test_catalogs["type"].id,
        sector_id=test_catalogs["sector_ti"].id,
        status_id=test_catalogs["status_em_uso"].id,
    )
    eq_repo.create(eq)
    db_session.flush()

    # Manutenção com descrição nula mais recente (verificada primeiro na ordenação DESC)
    maint_empty = EquipmentMaintenance(
        equipment_id=eq.id,
        started_at=datetime(2024, 1, 1, tzinfo=timezone.utc),
        completed_at=datetime(2024, 1, 1, tzinfo=timezone.utc),
        maintenance_type_id=maint_type.id,
        description=None,
    )
    # Manutenção intermediária com descrição diferente
    maint_diff = EquipmentMaintenance(
        equipment_id=eq.id,
        started_at=datetime(2023, 11, 1, tzinfo=timezone.utc),
        completed_at=datetime(2023, 11, 1, tzinfo=timezone.utc),
        maintenance_type_id=maint_type.id,
        description="Limpeza básica de teclado",
    )
    # Manutenção alvo mais antiga que coincide com a linha importada
    maint_target = EquipmentMaintenance(
        equipment_id=eq.id,
        started_at=datetime(2023, 10, 5, tzinfo=timezone.utc),
        completed_at=datetime(2023, 10, 5, tzinfo=timezone.utc),
        maintenance_type_id=maint_type.id,
        description="Troca de cooler",
    )
    db_session.add(maint_empty)
    db_session.add(maint_diff)
    db_session.add(maint_target)
    db_session.commit()

    headers = ["TIPO", "LOCALIZAÇÃO", "SITUAÇÃO", "Nº PATRIMÔNIO", "HISTÓRICO DE MOVIMENTAÇÕES"]
    # hist_mov contendo formato de exportação com data "05/10/2023: Troca de cooler"
    row = ["DESKTOP", "TI", "EM USO", "PAT-MAINT-DEDUP", "05/10/2023: Troca de cooler"]
    excel_bytes = create_mock_excel("Patrimônio", [headers, row])

    use_case = ExecuteSpreadsheetImportUseCase(db_session)
    result = use_case.execute(excel_bytes, "dedup_date.xlsx")

    assert result.success is True
    assert result.maintenances_created_count == 0


def test_execute_import_synthetic_sequence_branches_and_serial_conflict(
    db_session: Session, test_catalogs
):
    eq_repo = EquipmentRepository(db_session)
    # 1. Equipamento com IMPORT- não numérico e outro com IMPORT-00001
    eq_alpha = Equipment(
        patrimony_number="IMPORT-ALPHA",
        serial_number="SN-ALPHA-01",
        equipment_type_id=test_catalogs["type"].id,
        sector_id=test_catalogs["sector_ti"].id,
        status_id=test_catalogs["status_em_uso"].id,
    )
    eq_01 = Equipment(
        patrimony_number="IMPORT-00001",
        serial_number="SN-EXISTING-01",
        equipment_type_id=test_catalogs["type"].id,
        sector_id=test_catalogs["sector_ti"].id,
        status_id=test_catalogs["status_em_uso"].id,
    )
    eq_repo.create(eq_alpha)
    eq_repo.create(eq_01)
    db_session.commit()

    # 2. Planilha sem patrimônio:
    # Insere IMPORT-00002 no banco diretamente após carregar max_seq para forçar a colisão no loop do gerador
    use_case = ExecuteSpreadsheetImportUseCase(db_session)
    # Simula colisão no loop do gerador inserindo IMPORT-00002
    eq_02 = Equipment(
        patrimony_number="IMPORT-00002",
        serial_number="SN-EXISTING-02",
        equipment_type_id=test_catalogs["type"].id,
        sector_id=test_catalogs["sector_ti"].id,
        status_id=test_catalogs["status_em_uso"].id,
    )
    eq_repo.create(eq_02)
    db_session.flush()

    headers = ["TIPO", "LOCALIZAÇÃO", "SITUAÇÃO", "DESCRIÇÃO"]
    row_new = ["DESKTOP", "TI", "EM USO", "PC Novo"]
    excel_bytes = create_mock_excel("Patrimônio", [headers, row_new])

    result = use_case.execute(excel_bytes, "seq_test.xlsx")

    assert result.success is True
    assert result.created_count == 1
    new_eq = eq_repo.get_by_patrimony_number("IMPORT-00003")
    assert new_eq is not None

    # 3. Teste de conflito de serial ao atualizar equipamento existente com serial de outro
    headers_conflict = ["TIPO", "LOCALIZAÇÃO", "SITUAÇÃO", "Nº PATRIMÔNIO", "Nº SÉRIE"]
    # eq_alpha tenta usar o serial do eq_01
    row_conflict_sn = ["DESKTOP", "TI", "EM USO", "IMPORT-ALPHA", "SN-EXISTING-01"]
    excel_conflict = create_mock_excel("Patrimônio", [headers_conflict, row_conflict_sn])

    result_conflict = use_case.execute(excel_conflict, "conflict_sn.xlsx")
    assert len(result_conflict.errors) == 1
    assert "Nº de Série 'SN-EXISTING-01' já cadastrado" in result_conflict.errors[0]


def test_synthetic_patrimony_collision_loop_covered(db_session: Session):
    use_case = ExecuteSpreadsheetImportUseCase(db_session)
    orig_get = use_case.equipment_repo.get_by_patrimony_number
    calls = 0

    def mock_get_pat(cand):
        nonlocal calls
        calls += 1
        if calls == 1:
            return Equipment(id=9999, patrimony_number=cand)
        return orig_get(cand)

    use_case.equipment_repo.get_by_patrimony_number = mock_get_pat

    headers = ["TIPO", "LOCALIZAÇÃO", "SITUAÇÃO"]
    row = ["DESKTOP", "TI", "EM USO"]
    excel_bytes = create_mock_excel("Patrimônio", [headers, row])

    res = use_case.execute(excel_bytes, "collision_loop.xlsx")
    assert res.success is True
    assert res.created_count == 1
    assert calls >= 2
