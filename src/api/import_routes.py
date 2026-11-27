"""Roteador HTTP do FastAPI para Importação de Planilhas de Equipamentos."""

import logging
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, status
from sqlalchemy.exc import IntegrityError, DataError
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

MAX_UPLOAD_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB
CHUNK_SIZE = 64 * 1024  # 64 KB


async def _read_upload_file_bounded(
    file: UploadFile, max_size: int = MAX_UPLOAD_SIZE_BYTES
) -> bytes:
    """Lê UploadFile em chunks com limite defensivo de tamanho."""
    chunks: list[bytes] = []
    total_size = 0
    while True:
        chunk = await file.read(CHUNK_SIZE)
        if not chunk:
            break
        total_size += len(chunk)
        if total_size > max_size:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail=f"Arquivo excede o tamanho máximo permitido de {max_size // (1024 * 1024)} MB.",
            )
        chunks.append(chunk)
    return b"".join(chunks)


@router.post("/preview", response_model=SpreadsheetImportPreviewResponse)
async def preview_spreadsheet(
    file: UploadFile = File(..., description="Arquivo de planilha (.xlsx ou .csv)"),
    current_user: User = Depends(require_tecnico_role),
):
    """
    Gera uma pré-visualização dos dados contidos na planilha enviada (Role: Técnico).
    Não realiza persistência no banco de dados.
    """
    content = await _read_upload_file_bounded(file)
    try:
        use_case = PreviewSpreadsheetUseCase()
        return use_case.execute(content, file.filename or "")
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )
    except Exception as exc:
        logger.exception("Erro interno ao processar a planilha na pré-visualização: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Erro interno ao processar a planilha.",
        )


@router.post("/execute", response_model=SpreadsheetImportResultResponse)
async def execute_spreadsheet_import(
    file: UploadFile = File(..., description="Arquivo de planilha (.xlsx ou .csv)"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_tecnico_role),
):
    """
    Executa a importação transacional dos dados da planilha no banco de dados (Role: Técnico).
    Cria novos equipamentos, atualiza os existentes (upsert), registra manutenções e cadastra tags dinâmicas.
    """
    content = await _read_upload_file_bounded(file)
    try:
        use_case = ExecuteSpreadsheetImportUseCase(db)
        return use_case.execute(
            content,
            file.filename or "",
            performed_by_user_id=current_user.id,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )
    except IntegrityError as exc:
        logger.exception("Erro de integridade relacional ao importar planilha: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Conflito de integridade de dados ao importar planilha.",
        )
    except DataError as exc:
        logger.exception("Erro de formato/tipo de dados ao importar planilha: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Dados inválidos ou incompatíveis fornecidos na planilha.",
        )
    except Exception as exc:
        logger.exception("Erro interno ao importar a planilha: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Erro interno ao importar a planilha.",
        )
