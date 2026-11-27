"""Casos de uso para pré-visualização e execução de importação de planilhas."""

import re
from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from src.core.security import encrypt_windows_product_key
from src.domain.models import (
    Equipment,
    EquipmentType,
    Sector,
    EquipmentStatus,
    MaintenanceType,
    EquipmentMaintenance,
    EquipmentMovement,
    User,
)
from src.domain.schemas import (
    SpreadsheetImportPreviewResponse,
    SpreadsheetImportResultResponse,
    SpreadsheetRowPreview,
    validate_host_ip,
)
from src.infrastructure.repositories import (
    EquipmentRepository,
    CatalogsRepository,
    EquipmentMaintenanceRepository,
    EquipmentMovementRepository,
)
from src.infrastructure.spreadsheet_parser import _validate_mac_address, parse_spreadsheet


def _is_masked_windows_key(key: str | None) -> bool:
    """Verifica se o valor da chave do Windows é composto apenas por máscara de visualização."""
    if not key or not str(key).strip():
        return False
    chars = [c for c in str(key).strip() if c not in " -_"]
    return bool(chars) and all(c in "•*" for c in chars)


class PreviewSpreadsheetUseCase:
    """Caso de uso para gerar prévia da planilha enviada sem persistência."""

    def execute(self, file_bytes: bytes, filename: str) -> SpreadsheetImportPreviewResponse:
        parsed = parse_spreadsheet(file_bytes, filename)

        sample_rows: list[SpreadsheetRowPreview] = []
        for r in parsed.rows[:10]:
            sample_rows.append(
                SpreadsheetRowPreview(
                    row_number=r.row_number,
                    equipment_type=r.equipment_type,
                    location=r.location,
                    status=r.status,
                    description=r.description,
                    patrimony_number=r.patrimony_number,
                    serial_number=r.serial_number,
                    brand=r.brand,
                    model=r.model,
                    ip_address=r.ip_address,
                    mac_address=r.mac_address,
                    printer_identifier=r.printer_identifier,
                    windows_key=r.windows_key,
                    last_maintenance_at=r.last_maintenance_at.strftime("%d/%m/%Y")
                    if r.last_maintenance_at
                    else None,
                    hist_mov=r.hist_mov,
                    hostname=r.hostname,
                    notes=r.notes,
                )
            )

        return SpreadsheetImportPreviewResponse(
            filename=parsed.filename,
            total_rows=len(parsed.rows),
            sample_rows=sample_rows,
            detected_sheet=parsed.detected_sheet,
            headers=parsed.headers,
        )


class ExecuteSpreadsheetImportUseCase:
    """Caso de uso para execução transacional da importação da planilha no banco de dados."""

    def __init__(self, db: Session):
        self.db = db
        self.equipment_repo = EquipmentRepository(db)
        self.cat_repo = CatalogsRepository(db)
        self.maintenance_repo = EquipmentMaintenanceRepository(db)
        self.movement_repo = EquipmentMovementRepository(db)

    def execute(
        self,
        file_bytes: bytes,
        filename: str,
        performed_by_user_id: int | None = None,
    ) -> SpreadsheetImportResultResponse:
        parsed = parse_spreadsheet(file_bytes, filename, validate_mac=False)

        if not parsed.rows:
            return SpreadsheetImportResultResponse(
                success=True,
                total_rows=0,
                created_count=0,
                updated_count=0,
                catalogs_created_count=0,
                tags_created_count=0,
                maintenances_created_count=0,
                errors=[],
                message="Nenhuma linha de dados encontrada na planilha.",
            )

        # Caches em memória dos catálogos
        all_types = {t.name.lower(): t for t in self.cat_repo.list_all(EquipmentType)}
        all_sectors = {s.name.lower(): s for s in self.cat_repo.list_all(Sector)}
        all_statuses = {st.name.lower(): st for st in self.cat_repo.list_all(EquipmentStatus)}
        all_maint_types = {mt.name.lower(): mt for mt in self.cat_repo.list_all(MaintenanceType)}

        catalogs_created_count = 0

        def ensure_catalog(model_cls, cache_dict: dict, name: str):
            nonlocal catalogs_created_count
            clean_name = name.strip()
            key = clean_name.lower()
            if key in cache_dict:
                item = cache_dict[key]
                if item.deleted_at is not None:
                    self.cat_repo.restore(item)
                return item

            item = model_cls(name=clean_name)
            self.cat_repo.create(item)
            self.db.flush()
            cache_dict[key] = item
            catalogs_created_count += 1
            return item

        # Pré-calcula a sequência de patrimônios sintéticos consultando o banco
        stmt = select(Equipment.patrimony_number).where(
            Equipment.patrimony_number.ilike("IMPORT-%")
        )
        existing_import_pats = self.db.execute(stmt).scalars().all()
        max_synthetic_seq = 0
        for p in existing_import_pats:
            m = re.match(r"^IMPORT-(\d+)$", str(p), re.IGNORECASE)
            if m:
                max_synthetic_seq = max(max_synthetic_seq, int(m.group(1)))

        def get_synthetic_patrimony() -> str:
            nonlocal max_synthetic_seq
            while True:
                max_synthetic_seq += 1
                cand = f"IMPORT-{max_synthetic_seq:05d}"
                if self.equipment_repo.get_by_patrimony_number(cand) is None:
                    return cand

        def check_conflicts(
            target_eq_id: int | None,
            hostname: str | None,
            ip_address: str | None,
            mac_address: str | None,
            printer_identifier: str | None,
            serial_number: str | None,
        ):
            if hostname:
                other = self.equipment_repo.get_active_by_hostname(
                    hostname, exclude_id=target_eq_id
                )
                if other:
                    raise ValueError(
                        f"Conflito de unicidade: Hostname '{hostname}' já está em uso pelo equipamento ativo ID {other.id}."
                    )
            if ip_address:
                other = self.equipment_repo.get_active_by_ip(ip_address, exclude_id=target_eq_id)
                if other:
                    raise ValueError(
                        f"Conflito de unicidade: Endereço IP '{ip_address}' já está em uso pelo equipamento ativo ID {other.id}."
                    )
            if mac_address:
                other = self.equipment_repo.get_active_by_mac(mac_address, exclude_id=target_eq_id)
                if other:
                    raise ValueError(
                        f"Conflito de unicidade: Endereço MAC '{mac_address}' já está em uso pelo equipamento ativo ID {other.id}."
                    )
            if printer_identifier:
                other = self.equipment_repo.get_active_by_printer_identifier(
                    printer_identifier, exclude_id=target_eq_id
                )
                if other:
                    raise ValueError(
                        f"Conflito de unicidade: Identificador de impressora '{printer_identifier}' já está em uso pelo equipamento ativo ID {other.id}."
                    )
            if serial_number:
                other = self.equipment_repo.get_by_serial_number(
                    serial_number, exclude_id=target_eq_id
                )
                if other:
                    raise ValueError(
                        f"Conflito de unicidade: Nº de Série '{serial_number}' já cadastrado no equipamento ID {other.id}."
                    )

        created_count = 0
        updated_count = 0
        maintenances_created_count = 0
        errors: list[str] = []

        try:
            for row in parsed.rows:
                try:
                    with self.db.begin_nested():
                        # 1. Resolve ou cria catálogos
                        eq_type = ensure_catalog(EquipmentType, all_types, row.equipment_type)
                        sector = ensure_catalog(Sector, all_sectors, row.location)
                        status = ensure_catalog(EquipmentStatus, all_statuses, row.status)

                        # 2. Sanitiza e valida IP e MAC
                        cleaned_ip = None
                        if row.ip_address:
                            try:
                                cleaned_ip = validate_host_ip(row.ip_address)
                            except Exception:
                                cleaned_ip = None

                        clean_mac = _validate_mac_address(row.mac_address)

                        # 3. Chave do Windows criptografada (ignora máscaras de visualização)
                        clean_win_key = (
                            None if _is_masked_windows_key(row.windows_key) else row.windows_key
                        )
                        encrypted_windows_key = encrypt_windows_product_key(clean_win_key)

                        # 4. Busca equipamento existente (patrimônio ou serial)
                        equipment: Equipment | None = None
                        if row.patrimony_number:
                            equipment = self.equipment_repo.get_by_patrimony_number(
                                row.patrimony_number
                            )
                        if equipment is None and row.serial_number:
                            equipment = self.equipment_repo.get_by_serial_number(row.serial_number)

                        if equipment is not None:
                            # Se o equipamento foi localizado por serial mas a linha traz outro patrimônio já cadastrado
                            if (
                                row.patrimony_number
                                and equipment.patrimony_number
                                and row.patrimony_number.strip().lower()
                                != equipment.patrimony_number.strip().lower()
                            ):
                                raise ValueError(
                                    f"Conflito de unicidade: Nº de Série '{row.serial_number}' já cadastrado "
                                    f"no equipamento '{equipment.patrimony_number}', colidindo com '{row.patrimony_number}'."
                                )

                            # Atualiza registro existente (restaura bem soft-deleted validando conflitos)
                            if equipment.deleted_at is not None:
                                rest_conflicts = self.equipment_repo.check_restoration_conflicts(
                                    equipment
                                )
                                if rest_conflicts:
                                    raise ValueError(
                                        f"Conflito ao restaurar equipamento ID {equipment.id} na importação: {'; '.join(rest_conflicts)}"
                                    )
                                self.equipment_repo.restore(equipment)

                            target_host = row.hostname or equipment.hostname
                            target_ip = cleaned_ip or (
                                str(equipment.ip_address) if equipment.ip_address else None
                            )
                            target_mac = clean_mac or (
                                str(equipment.mac_address) if equipment.mac_address else None
                            )
                            target_printer = row.printer_identifier or equipment.printer_identifier
                            target_serial = (
                                row.serial_number and row.serial_number.strip()
                            ) or equipment.serial_number

                            check_conflicts(
                                equipment.id,
                                target_host,
                                target_ip,
                                target_mac,
                                target_printer,
                                target_serial,
                            )

                            # Trilha de auditoria caso o setor seja alterado no upsert
                            old_sector_id = equipment.sector_id
                            new_sector_id = sector.id
                            if old_sector_id != new_sector_id:
                                actor_id = performed_by_user_id
                                if actor_id is None:
                                    actor_id = self.db.execute(
                                        select(User.id).order_by(User.id).limit(1)
                                    ).scalar()
                                if actor_id is not None:
                                    movement = EquipmentMovement(
                                        equipment_id=equipment.id,
                                        origin_sector_id=old_sector_id,
                                        destination_sector_id=new_sector_id,
                                        movement_date=datetime.now(timezone.utc),
                                        performed_by_user_id=actor_id,
                                        notes="Movimentação registrada automaticamente via importação de planilha (upsert).",
                                    )
                                    self.movement_repo.create(movement)

                            equipment.equipment_type_id = eq_type.id
                            equipment.sector_id = sector.id
                            equipment.status_id = status.id

                            # Não sobrescreve descrição existente se a planilha não trouxer descrição real
                            if row.has_real_description:
                                equipment.description = row.description
                            elif not equipment.description:
                                equipment.description = row.description

                            equipment.brand = row.brand or equipment.brand
                            equipment.model = row.model or equipment.model
                            equipment.hostname = row.hostname or equipment.hostname
                            equipment.ip_address = cleaned_ip or equipment.ip_address
                            equipment.mac_address = clean_mac or equipment.mac_address
                            equipment.printer_identifier = (
                                row.printer_identifier or equipment.printer_identifier
                            )
                            if encrypted_windows_key:
                                equipment.windows_product_key_encrypted = encrypted_windows_key
                            equipment.notes = row.notes or equipment.notes
                            if row.patrimony_number and not equipment.patrimony_number:
                                equipment.patrimony_number = row.patrimony_number
                            if row.serial_number and not equipment.serial_number:
                                equipment.serial_number = row.serial_number

                            updated_count += 1
                        else:
                            # Verifica unicidade antes de criar novo equipamento
                            check_conflicts(
                                None,
                                row.hostname,
                                cleaned_ip,
                                clean_mac,
                                row.printer_identifier,
                                row.serial_number,
                            )

                            patrimony = (
                                row.patrimony_number.strip()
                                if row.patrimony_number and row.patrimony_number.strip()
                                else get_synthetic_patrimony()
                            )
                            equipment = Equipment(
                                patrimony_number=patrimony,
                                equipment_type_id=eq_type.id,
                                sector_id=sector.id,
                                status_id=status.id,
                                description=row.description,
                                serial_number=row.serial_number,
                                brand=row.brand,
                                model=row.model,
                                hostname=row.hostname,
                                ip_address=cleaned_ip,
                                mac_address=clean_mac,
                                printer_identifier=row.printer_identifier,
                                windows_product_key_encrypted=encrypted_windows_key,
                                notes=row.notes,
                            )
                            self.equipment_repo.create(equipment)
                            self.db.flush()
                            created_count += 1

                        # 5. Registro consolidado de histórico de manutenção se houver
                        if row.hist_mov:
                            hist_maint_type = ensure_catalog(
                                MaintenanceType, all_maint_types, "Histórico Importado"
                            )
                            maint_date = row.last_maintenance_at or datetime.now(timezone.utc)

                            # Deduplicação antes de inserir
                            existing_maints = self.maintenance_repo.list_by_equipment(equipment.id)
                            clean_hist = row.hist_mov.strip().lower()
                            is_duplicate = False
                            for m in existing_maints:
                                m_desc = (m.description or "").strip().lower()
                                if not m_desc:
                                    continue
                                if m_desc == clean_hist or m_desc in clean_hist:
                                    is_duplicate = True
                                    break

                            if not is_duplicate:
                                maintenance = EquipmentMaintenance(
                                    equipment_id=equipment.id,
                                    started_at=maint_date,
                                    completed_at=maint_date,
                                    maintenance_type_id=hist_maint_type.id,
                                    description=row.hist_mov,
                                    notes=None,
                                )
                                self.maintenance_repo.create(maintenance)
                                maintenances_created_count += 1

                        self.db.flush()
                except (ValueError, SQLAlchemyError) as row_exc:
                    raw_msg = str(row_exc)
                    clean_msg = raw_msg.split("[SQL:")[0].strip() if "[SQL:" in raw_msg else raw_msg
                    errors.append(f"Linha {row.row_number}: {clean_msg}")
                    continue

            self.db.commit()

            is_success = len(errors) == 0 or (created_count > 0 or updated_count > 0)
            if not errors:
                msg = (
                    f"Importação concluída: {created_count} novos equipamentos, "
                    f"{updated_count} atualizados e {catalogs_created_count} itens de catálogo cadastrados."
                )
            elif created_count > 0 or updated_count > 0:
                msg = (
                    f"Importação parcial: {created_count} novos equipamentos, "
                    f"{updated_count} atualizados, com {len(errors)} erro(s)."
                )
            else:
                msg = f"Falha na importação: nenhum equipamento cadastrado. {len(errors)} erro(s) encontrado(s)."

            return SpreadsheetImportResultResponse(
                success=is_success,
                total_rows=len(parsed.rows),
                created_count=created_count,
                updated_count=updated_count,
                catalogs_created_count=catalogs_created_count,
                tags_created_count=catalogs_created_count,
                maintenances_created_count=maintenances_created_count,
                errors=errors,
                message=msg,
            )
        except Exception:
            self.db.rollback()
            raise
