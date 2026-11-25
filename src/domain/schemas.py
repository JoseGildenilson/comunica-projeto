"""Schemas Pydantic para validação e transporte de dados (DTOs)."""

import ipaddress
import re
from datetime import datetime, timezone
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


# --- Schemas de Usuários e Autenticação ---


class LoginRequest(BaseModel):
    """Schema para requisição de login."""

    email: EmailStr = Field(..., description="Endereço de email do usuário")
    password: str = Field(..., min_length=1, description="Senha do usuário")


class UserResponse(BaseModel):
    """Schema de resposta representando os dados públicos do usuário."""

    id: int
    email: str
    role: str
    is_active: bool
    created_at: datetime | None = None
    deleted_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class TokenResponse(BaseModel):
    """Schema para resposta de autenticação com token."""

    access_token: str
    token_type: str = "bearer"
    user: UserResponse


class MessageResponse(BaseModel):
    """Schema genérico para respostas de mensagem ou erro."""

    message: str


class LoginAttemptResponse(BaseModel):
    """Schema para resposta de tentativa de login (auditoria)."""

    id: int
    email_attempted: str
    ip_address: str
    attempted_at: datetime
    success: bool

    model_config = ConfigDict(from_attributes=True)


# --- Schemas de Catálogos Estruturais ---


class CatalogItemCreate(BaseModel):
    """Schema base para criação de item de catálogo."""

    name: str = Field(..., min_length=1, description="Nome padronizado do item de catálogo")

    @field_validator("name")
    @classmethod
    def strip_and_validate_name(cls, v: str) -> str:
        clean = v.strip()
        if not clean:
            raise ValueError("O nome do item não pode ser vazio.")
        return clean


class CatalogItemUpdate(BaseModel):
    """Schema base para atualização de item de catálogo."""

    name: str = Field(..., min_length=1, description="Novo nome do item de catálogo")

    @field_validator("name")
    @classmethod
    def strip_and_validate_name(cls, v: str) -> str:
        clean = v.strip()
        if not clean:
            raise ValueError("O nome do item não pode ser vazio.")
        return clean


class CatalogItemResponse(BaseModel):
    """Schema base de resposta para item de catálogo."""

    id: int
    name: str
    created_at: datetime
    deleted_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


# Tipos específicos para cada catálogo
class EquipmentTypeCreate(CatalogItemCreate):
    pass


class EquipmentTypeUpdate(CatalogItemUpdate):
    pass


class EquipmentTypeResponse(CatalogItemResponse):
    pass


class SectorCreate(CatalogItemCreate):
    pass


class SectorUpdate(CatalogItemUpdate):
    pass


class SectorResponse(CatalogItemResponse):
    pass


class EquipmentStatusCreate(CatalogItemCreate):
    pass


class EquipmentStatusUpdate(CatalogItemUpdate):
    pass


class EquipmentStatusResponse(CatalogItemResponse):
    pass


class MaintenanceTypeCreate(CatalogItemCreate):
    pass


class MaintenanceTypeUpdate(CatalogItemUpdate):
    pass


class MaintenanceTypeResponse(CatalogItemResponse):
    pass


# --- Schemas de Movimentação ---


class EquipmentMovementCreate(BaseModel):
    """Schema para registro de movimentação de localização/setor."""

    origin_sector_id: int = Field(..., description="ID do setor de origem")
    destination_sector_id: int = Field(..., description="ID do setor de destino")
    movement_date: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Data da movimentação",
    )
    notes: str | None = Field(default=None, description="Observação opcional")


class EquipmentMovementUpdate(BaseModel):
    """Schema para alteração de movimentação."""

    origin_sector_id: int | None = Field(default=None, description="ID do setor de origem")
    destination_sector_id: int | None = Field(default=None, description="ID do setor de destino")
    movement_date: datetime | None = Field(default=None, description="Data da movimentação")
    notes: str | None = Field(default=None, description="Observação opcional")


class EquipmentMovementResponse(BaseModel):
    """Schema de resposta para movimentação."""

    id: int
    equipment_id: int
    origin_sector_id: int
    origin_sector: SectorResponse | None = None
    destination_sector_id: int
    destination_sector: SectorResponse | None = None
    movement_date: datetime
    performed_by_user_id: int
    notes: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


# --- Schemas de Manutenção ---


class EquipmentMaintenanceStart(BaseModel):
    """Schema para início de manutenção."""

    maintenance_type_id: int = Field(..., description="ID do tipo de manutenção")
    started_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Data/hora de início",
    )
    description: str | None = Field(default=None, description="Descrição da intervenção")
    notes: str | None = Field(default=None, description="Observações técnicas adicionais")


class EquipmentMaintenanceComplete(BaseModel):
    """Schema para conclusão de manutenção."""

    completed_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Data/hora de conclusão",
    )
    new_status_id: int = Field(..., description="Nova situação patrimonial do equipamento")
    description: str | None = Field(default=None, description="Descrição final da intervenção")
    notes: str | None = Field(default=None, description="Observações finais")


class EquipmentMaintenanceUpdate(BaseModel):
    """Schema para edição de manutenção existente."""

    maintenance_type_id: int | None = Field(default=None, description="ID do tipo de manutenção")
    started_at: datetime | None = Field(default=None, description="Data/hora de início")
    completed_at: datetime | None = Field(default=None, description="Data/hora de conclusão")
    description: str | None = Field(default=None, description="Descrição da intervenção")
    notes: str | None = Field(default=None, description="Observações técnicas")


class EquipmentMaintenanceResponse(BaseModel):
    """Schema de resposta para manutenção."""

    id: int
    equipment_id: int
    started_at: datetime
    completed_at: datetime | None = None
    maintenance_type_id: int
    maintenance_type: MaintenanceTypeResponse | None = None
    performed_by_user_id: int | None = None
    description: str | None = None
    notes: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


# --- Schemas de Equipamentos (Patrimônio) ---

MAC_REGEX = re.compile(r"^([0-9A-Fa-f]{2}[:-]){5}([0-9A-Fa-f]{2})$")


def validate_ieee802_mac(v: str | None) -> str | None:
    if v is None or not str(v).strip():
        return None
    clean = str(v).strip()
    if not MAC_REGEX.match(clean):
        raise ValueError(
            f"Endereço MAC inválido: '{clean}'. Deve seguir o formato IEEE 802 (ex: 00:1A:2B:3C:4D:5E ou 00-1A-2B-3C-4D-5E)."
        )
    return clean.upper()


def validate_patrimony_str(v: str | None) -> str | None:
    if v is None:
        return None
    clean = str(v).strip()
    if not clean:
        raise ValueError("Número de patrimônio não pode ser vazio ou conter apenas espaços.")
    return clean


def normalize_optional_str(v: str | None) -> str | None:
    if v is None:
        return None
    clean = str(v).strip()
    return clean if clean else None


def validate_host_ip(v: str | None) -> str | None:
    if v is None or not str(v).strip():
        return None
    clean = str(v).strip()
    if "/" in clean:
        try:
            iface = ipaddress.ip_interface(clean)
            if iface.network.prefixlen not in (32, 128):
                raise ValueError(
                    "Endereço IP deve ser de host único (/32 ou /128), sem máscara de sub-rede."
                )
            return str(iface.ip)
        except ValueError as e:
            if "host único" in str(e):
                raise
            raise ValueError(f"Endereço IP inválido: {clean}") from e
    else:
        try:
            ipaddress.ip_address(clean)
            return clean
        except ValueError as e:
            raise ValueError(f"Endereço IP inválido: {clean}") from e


class EquipmentCreate(BaseModel):
    """Schema para cadastro de equipamento."""

    patrimony_number: str = Field(
        ..., min_length=1, description="Nº de Patrimônio (Obrigatório e único)"
    )
    equipment_type_id: int = Field(..., description="ID do Tipo de Equipamento")
    sector_id: int = Field(..., description="ID do Setor / Localização")
    status_id: int = Field(..., description="ID da Situação Patrimonial")
    description: str | None = Field(default=None, description="Descrição do equipamento")
    serial_number: str | None = Field(
        default=None, description="Nº de Série (Opcional, único se preenchido)"
    )
    hostname: str | None = Field(default=None, description="Hostname (Opcional, único ativo)")
    brand: str | None = Field(default=None, description="Marca")
    model: str | None = Field(
        default=None, description="Modelo comercial (substitui product_number)"
    )
    ip_address: str | None = Field(default=None, description="Endereço IP de host (/32 ou /128)")
    mac_address: str | None = Field(default=None, description="Endereço MAC")
    printer_identifier: str | None = Field(default=None, description="Identificador de Impressora")
    windows_product_key: str | None = Field(
        default=None, description="Chave Windows em texto simples"
    )
    notes: str | None = Field(default=None, description="Observações")

    @field_validator("patrimony_number")
    @classmethod
    def validate_patrimony(cls, v: str) -> str:
        return validate_patrimony_str(v)

    @field_validator("ip_address")
    @classmethod
    def validate_ip(cls, v: str | None) -> str | None:
        return validate_host_ip(v)

    @field_validator("mac_address")
    @classmethod
    def validate_mac(cls, v: str | None) -> str | None:
        return validate_ieee802_mac(v)

    @field_validator(
        "printer_identifier",
        "serial_number",
        "hostname",
        "brand",
        "model",
        "notes",
        "description",
    )
    @classmethod
    def normalize_str(cls, v: str | None) -> str | None:
        return normalize_optional_str(v)


class EquipmentUpdate(BaseModel):
    """Schema para atualização parcial/total de equipamento."""

    patrimony_number: str | None = None
    equipment_type_id: int | None = None
    sector_id: int | None = None
    status_id: int | None = None
    description: str | None = None
    serial_number: str | None = None
    hostname: str | None = None
    brand: str | None = None
    model: str | None = None
    ip_address: str | None = None
    mac_address: str | None = None
    printer_identifier: str | None = None
    windows_product_key: str | None = None
    notes: str | None = None
    version_id: int | None = None

    @field_validator("patrimony_number")
    @classmethod
    def validate_patrimony(cls, v: str | None) -> str | None:
        return validate_patrimony_str(v)

    @field_validator("ip_address")
    @classmethod
    def validate_ip(cls, v: str | None) -> str | None:
        return validate_host_ip(v)

    @field_validator("mac_address")
    @classmethod
    def validate_mac(cls, v: str | None) -> str | None:
        return validate_ieee802_mac(v)

    @field_validator(
        "printer_identifier",
        "serial_number",
        "hostname",
        "brand",
        "model",
        "notes",
        "description",
    )
    @classmethod
    def normalize_str(cls, v: str | None) -> str | None:
        return normalize_optional_str(v)


class EquipmentListItemResponse(BaseModel):
    """DTO enxuto para listagem paginada de equipamentos."""

    id: int
    patrimony_number: str
    description: str | None = None
    serial_number: str | None = None
    hostname: str | None = None
    brand: str | None = None
    model: str | None = None
    equipment_type_id: int
    equipment_type: EquipmentTypeResponse
    sector_id: int
    sector: SectorResponse
    status_id: int
    status: EquipmentStatusResponse
    ip_address: str | None = None
    mac_address: str | None = None
    printer_identifier: str | None = None
    windows_product_key: str | None = None
    notes: str | None = None
    last_maintenance_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class EquipmentResponse(EquipmentListItemResponse):
    """Schema de resposta completo do equipamento com históricos."""

    version_id: int = 1
    movements: list[EquipmentMovementResponse] = []
    maintenances: list[EquipmentMaintenanceResponse] = []


class EquipmentListResponse(BaseModel):
    """Schema para resposta paginada de equipamentos."""

    items: list[EquipmentListItemResponse]
    total: int
    page: int
    limit: int
    pages: int


class EquipmentSecretKeyResponse(BaseModel):
    """DTO específico para retorno da chave de produto do Windows decriptografada."""

    equipment_id: int
    windows_product_key: str | None = None


# --- Schemas do Dashboard ---


class DashboardMetricsResponse(BaseModel):
    """Schema para resposta dos indicadores do Dashboard patrimonial."""

    equipments_total: int
    equipments_in_maintenance: int
    equipments_in_use: int
    equipments_idle: int
    by_status: dict[str, int] = {}
    by_type: dict[str, int] = {}
    by_sector: dict[str, int] = {}


# --- Schemas de Importação de Planilha ---


class SpreadsheetRowPreview(BaseModel):
    """Schema representando uma linha na pré-visualização da planilha."""

    row_number: int
    equipment_type: str | None = None
    location: str | None = None
    status: str | None = None
    description: str | None = None
    patrimony_number: str | None = None
    serial_number: str | None = None
    brand: str | None = None
    model: str | None = None
    ip_address: str | None = None
    mac_address: str | None = None
    printer_identifier: str | None = None
    windows_key: str | None = None
    last_maintenance_at: str | None = None
    hist_mov: str | None = None
    hostname: str | None = None
    notes: str | None = None


class SpreadsheetImportPreviewResponse(BaseModel):
    """Schema de resposta para pré-visualização da planilha importada."""

    filename: str
    total_rows: int
    sample_rows: list[SpreadsheetRowPreview]
    detected_sheet: str | None = None
    headers: list[str]


class SpreadsheetImportResultResponse(BaseModel):
    """Schema de resposta para o resultado final da importação."""

    success: bool
    total_rows: int
    created_count: int
    updated_count: int
    catalogs_created_count: int = 0
    tags_created_count: int = 0
    maintenances_created_count: int
    errors: list[str] = []
    message: str


# --- Schemas de Tags Legadas / Catálogos Adaptados ---


class TagResponse(BaseModel):
    """Schema para tags de equipamentos mapeadas aos catálogos."""

    id: int
    category: str
    name: str
    created_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class TagCreate(BaseModel):
    """Schema para criação de tag associada a categoria."""

    category: str
    name: str


class TagUpdate(BaseModel):
    """Schema para atualização do nome de uma tag."""

    name: str
