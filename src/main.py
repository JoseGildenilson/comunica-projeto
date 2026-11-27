"""Aplicação principal do FastAPI."""

from contextlib import asynccontextmanager
import hmac
from urllib.parse import urlparse
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from src.api.routes import router as auth_router
from src.api.dashboard_routes import router as dashboard_router
from src.api.equipment_routes import router as equipment_router
from src.api.import_routes import router as import_router
from src.api.catalog_routes import (
    equipment_types_router,
    sectors_router,
    equipment_statuses_router,
    maintenance_types_router,
)
from src.core.config import settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Eventos de ciclo de vida da aplicação (migrações gerenciadas exclusivamente pelo Alembic)."""
    yield


is_prod = settings.ENVIRONMENT.lower() == "production"

app = FastAPI(
    title=settings.PROJECT_NAME,
    description="Sistema de Gestão de Patrimônio e Suporte",
    version="0.1.0",
    lifespan=lifespan,
    docs_url=None if is_prod else "/docs",
    redoc_url=None if is_prod else "/redoc",
    openapi_url=None if is_prod else "/openapi.json",
)


@app.middleware("http")
async def csrf_protect_middleware(request: Request, call_next):
    """Middleware de proteção CSRF via Double-Submit Cookie para requisições mutáveis baseadas em Cookie."""
    # 1. Ignora métodos seguros
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return await call_next(request)

    # 2. Ignora rota de login (emite o primeiro csrf_token)
    if request.url.path in ("/api/v1/auth/login", "/api/v1/auth/login/"):
        return await call_next(request)

    # 3. Não interfere em clientes com autenticação via cabeçalho Authorization: Bearer
    auth_header = request.headers.get("authorization", "")
    if auth_header.startswith("Bearer "):
        return await call_next(request)

    # 4. Verifica se a requisição está autenticada via cookies
    has_auth_cookie = bool(
        request.cookies.get("access_token") or request.cookies.get("refresh_token")
    )
    if not has_auth_cookie:
        return await call_next(request)

    # 5. Validação de cabeçalho Origin contra Host quando presente
    origin = request.headers.get("origin")
    if origin:
        origin_netloc = urlparse(origin).netloc
        host = request.headers.get("host")
        origin_host = origin_netloc.split(":")[0]
        host_only = host.split(":")[0] if host else ""
        allowed_hosts = {"localhost", "127.0.0.1", "testserver"}
        if host_only:
            allowed_hosts.add(host_only)

        if origin_host not in allowed_hosts:
            return JSONResponse(
                status_code=403,
                content={"detail": "Origem da requisição não confiável."},
            )

    # 6. Validação Double-Submit Cookie
    csrf_cookie = request.cookies.get("csrf_token")
    csrf_header = request.headers.get("x-csrf-token")

    # Em produção ou quando csrf_cookie estiver definido, exige conformidade estrita
    if settings.ENVIRONMENT.lower() == "production" or csrf_cookie:
        if not csrf_cookie or not csrf_header or not hmac.compare_digest(csrf_cookie, csrf_header):
            return JSONResponse(
                status_code=403,
                content={"detail": "CSRF token inválido ou ausente."},
            )

    return await call_next(request)


# Inclui os roteadores da aplicação
app.include_router(auth_router)
app.include_router(dashboard_router)
app.include_router(equipment_router)
app.include_router(import_router)
app.include_router(equipment_types_router)
app.include_router(sectors_router)
app.include_router(equipment_statuses_router)
app.include_router(maintenance_types_router)


@app.get("/health", tags=["Health"])
def health_check():
    """Endpoint de verificação de saúde da aplicação."""
    return {"status": "ok", "app": settings.PROJECT_NAME}
