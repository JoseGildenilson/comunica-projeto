"""Roteador HTTP do FastAPI para Importação de Planilhas de Equipamentos."""

import logging
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, status
from sqlalchemy.orm import Session
from src.api.dependencies import require_tecnico_role
from src.core.database import get_db
from src.domain.models import User
from src.domain.schemas import (
    SpreadsheetImportPreviewResponse,
    SpreadsheetImportResultResponse,
)
from src.use_cases.import_spreadsheet_use_cases import (
    PreviewSpreadsheetUseCase,
    ExecuteSpreadsheetImportUseCase,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/equipments/import", tags=["Importação de Equipamentos"])

MAX_UPLOAD_SIZE = 10 * 1024 * 1024  # 10 MB


def _validate_and_read_file(file: UploadFile) -> tuple[bytes, str]:
    """Valida nome, formato e tamanho do arquivo enviado e retorna o conteúdo."""
    filename = file.filename or ""
    if not filename.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Nome do arquivo inválido ou ausente.",
        )

    if filename.lower().endswith(".xls"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Formato .xls binário não é suportado. Salve o arquivo no formato .xlsx ou .csv antes de importar.",
        )

    content = file.file.read(MAX_UPLOAD_SIZE + 1)
    if len(content) > MAX_UPLOAD_SIZE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="O arquivo enviado excede o limite máximo permitido de 10 MB.",
        )

    return content, filename


@router.post("/preview", response_model=SpreadsheetImportPreviewResponse)
def preview_spreadsheet(
    file: UploadFile = File(..., description="Arquivo de planilha (.xlsx ou .csv)"),
    current_user: User = Depends(require_tecnico_role),
):
    """
    Gera uma pré-visualização dos dados contidos na planilha enviada (Role: Técnico).
    Executado no threadpool do FastAPI para não bloquear o event loop.
    Não realiza persistência no banco de dados.
    """
    try:
        content, filename = _validate_and_read_file(file)
        use_case = PreviewSpreadsheetUseCase()
        return use_case.execute(content, filename)
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )
    except Exception as exc:
        logger.exception("Erro interno ao processar a planilha: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Erro interno ao processar a planilha.",
        )


@router.post("/execute", response_model=SpreadsheetImportResultResponse)
def execute_spreadsheet_import(
    file: UploadFile = File(..., description="Arquivo de planilha (.xlsx ou .csv)"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_tecnico_role),
):
    """
    Executa a importação transacional dos dados da planilha no banco de dados (Role: Técnico).
    Executado no threadpool do FastAPI para não bloquear o event loop.
    Cria novos equipamentos, atualiza os existentes (upsert), registra manutenções e cadastra tags dinâmicas.
    """
    try:
        content, filename = _validate_and_read_file(file)
        use_case = ExecuteSpreadsheetImportUseCase(db)
        return use_case.execute(content, filename)
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )
    except Exception as exc:
        logger.exception("Erro interno ao importar a planilha: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Erro interno ao importar a planilha.",
        )
