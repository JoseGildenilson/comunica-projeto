"""Rotas da API de Autenticação."""

from datetime import datetime, timezone
import ipaddress
import secrets
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from src.api.dependencies import get_current_user
from src.core.config import settings
from src.core.database import get_db
from src.core.security import (
    decode_token,
    create_access_token,
    create_refresh_token,
    is_token_revoked,
)
from src.domain.models import RevokedToken, User
from src.domain.schemas import LoginRequest, UserResponse, MessageResponse
from src.infrastructure.repositories import UserRepository
from src.use_cases.authenticate_user import (
    AuthenticateUserUseCase,
    InvalidCredentialsException,
    RateLimitExceededException,
)

router = APIRouter(prefix="/api/v1/auth", tags=["Autenticação"])


class AuthResponse(BaseModel):
    """Schema para resposta de autenticação com dados do usuário (tokens emitidos via cookies HttpOnly)."""

    token_type: str = "bearer"
    user: UserResponse


def _is_trusted_proxy(host: str) -> bool:
    """Verifica se o host de origem é um proxy confiável configurado em settings.TRUSTED_PROXIES."""
    if not host or not settings.TRUSTED_PROXIES:
        return False

    if host in settings.TRUSTED_PROXIES:
        return True

    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False

    for entry in settings.TRUSTED_PROXIES:
        try:
            net = ipaddress.ip_network(entry, strict=False)
            if ip in net:
                return True
        except ValueError:
            continue

    return False


def _extract_client_ip(request: Request) -> str:
    """Extrai o IP do cliente considerando os cabeçalhos apenas para proxies confiáveis com validação rigorosa."""
    client_host = request.client.host if request.client and request.client.host else "127.0.0.1"

    if _is_trusted_proxy(client_host):
        # 1. Prioriza X-Real-IP
        real_ip = request.headers.get("X-Real-IP")
        if real_ip and real_ip.strip():
            candidate = real_ip.strip()
            try:
                ipaddress.ip_address(candidate)
                return candidate
            except ValueError:
                pass

        # 2. Processa X-Forwarded-For da direita para a esquerda contra spoofing
        forwarded_for = request.headers.get("X-Forwarded-For")
        if forwarded_for:
            ips = [item.strip() for item in forwarded_for.split(",") if item.strip()]
            for candidate in reversed(ips):
                try:
                    ipaddress.ip_address(candidate)
                    if not _is_trusted_proxy(candidate):
                        return candidate
                except ValueError:
                    continue

            for candidate in ips:
                try:
                    ipaddress.ip_address(candidate)
                    return candidate
                except ValueError:
                    continue

    return client_host


@router.post(
    "/login",
    response_model=AuthResponse,
    status_code=status.HTTP_200_OK,
    responses={
        401: {"model": MessageResponse, "description": "Credenciais inválidas"},
        429: {
            "model": MessageResponse,
            "description": "Bloqueado por excesso de tentativas (Rate Limit)",
        },
    },
)
def login(
    request_data: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """Endpoint HTTP para login de usuários com emissão de cookies seguros e token CSRF."""
    ip_address = _extract_client_ip(request)
    use_case = AuthenticateUserUseCase(db)

    try:
        result = use_case.execute(
            email=request_data.email,
            password=request_data.password,
            ip_address=ip_address,
        )
    except RateLimitExceededException as e:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=e.message,
        )
    except InvalidCredentialsException as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=e.message,
        )

    access_token = result["access_token"]
    refresh_token = result["refresh_token"]

    # Define os cookies de autenticação
    response.set_cookie(
        key="access_token",
        value=access_token,
        httponly=True,
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        samesite="lax",
        secure=settings.COOKIE_SECURE,
        path="/",
    )
    response.set_cookie(
        key="refresh_token",
        value=refresh_token,
        httponly=True,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 24 * 60 * 60,
        samesite="lax",
        secure=settings.COOKIE_SECURE,
        path="/api/v1/auth",
    )

    # Token CSRF (Double-Submit Cookie legível pelo cliente via JS, validade alinhada à sessão)
    csrf_token = secrets.token_hex(32)
    response.set_cookie(
        key="csrf_token",
        value=csrf_token,
        httponly=False,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 24 * 60 * 60,
        samesite="lax",
        secure=settings.COOKIE_SECURE,
        path="/",
    )

    return AuthResponse(
        token_type="bearer",
        user=UserResponse.model_validate(result["user"]),
    )


@router.post(
    "/refresh",
    response_model=AuthResponse,
    status_code=status.HTTP_200_OK,
)
def refresh(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """Endpoint HTTP para renovar a sessão utilizando refresh_token persistente com rotação obrigatória."""
    refresh_token = request.cookies.get("refresh_token")
    if not refresh_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token ausente.",
        )

    # Verifica fallback de teste e decodificação
    if is_token_revoked(refresh_token):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token inválido ou revogado.",
        )

    try:
        payload = decode_token(refresh_token)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token inválido ou expirado.",
        )

    if payload.get("type") != "refresh":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Tipo de token inválido.",
        )

    old_jti = payload.get("jti")
    if not old_jti or db.get(RevokedToken, old_jti) is not None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token inválido ou revogado.",
        )

    user_id = int(payload.get("sub", "0"))
    user = UserRepository(db).get_by_id(user_id)

    if not user or not user.is_active or user.deleted_at is not None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuário inativo ou não encontrado.",
        )

    # Rotação de Refresh Token: revoga o anterior no banco de dados
    exp_ts = payload["exp"]
    exp_dt = datetime.fromtimestamp(exp_ts, tz=timezone.utc)
    db.add(RevokedToken(jti=old_jti, expires_at=exp_dt))
    db.commit()

    new_access_token = create_access_token(
        data={"sub": str(user.id), "email": user.email, "role": user.role}
    )
    new_refresh_token = create_refresh_token(data={"sub": str(user.id)})

    response.set_cookie(
        key="access_token",
        value=new_access_token,
        httponly=True,
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        samesite="lax",
        secure=settings.COOKIE_SECURE,
        path="/",
    )
    response.set_cookie(
        key="refresh_token",
        value=new_refresh_token,
        httponly=True,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 24 * 60 * 60,
        samesite="lax",
        secure=settings.COOKIE_SECURE,
        path="/api/v1/auth",
    )

    csrf_token = secrets.token_hex(32)
    response.set_cookie(
        key="csrf_token",
        value=csrf_token,
        httponly=False,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 24 * 60 * 60,
        samesite="lax",
        secure=settings.COOKIE_SECURE,
        path="/",
    )

    return AuthResponse(
        token_type="bearer",
        user=UserResponse.model_validate(user),
    )


@router.post(
    "/logout",
    response_model=MessageResponse,
    status_code=status.HTTP_200_OK,
)
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """Endpoint HTTP para encerrar a sessão revogando tokens no banco e limpando cookies com proteção anti-DoS."""
    # Limpeza oportunista de tokens expirados
    now = datetime.now(timezone.utc)
    try:
        db.query(RevokedToken).filter(RevokedToken.expires_at < now).delete(
            synchronize_session=False
        )
    except Exception:
        pass

    tokens_to_revoke = []
    access_token = request.cookies.get("access_token")
    if not access_token:
        auth_header = request.headers.get("Authorization")
        if auth_header and auth_header.startswith("Bearer "):
            access_token = auth_header.split(" ")[1]

    if access_token:
        tokens_to_revoke.append(access_token)

    refresh_token = request.cookies.get("refresh_token")
    if refresh_token:
        tokens_to_revoke.append(refresh_token)

    for tok in tokens_to_revoke:
        try:
            payload = decode_token(tok)
            jti = payload.get("jti")
            exp = payload.get("exp")
            if jti and exp:
                exp_dt = datetime.fromtimestamp(exp, tz=timezone.utc)
                if not db.get(RevokedToken, jti):
                    db.add(RevokedToken(jti=jti, expires_at=exp_dt))
        except ValueError:
            # Token inválido/malformado ignorado com segurança para eliminar DoS OOM
            pass

    try:
        db.commit()
    except Exception:
        db.rollback()

    # Limpeza de cookies com caminhos e flags idênticos
    response.delete_cookie(
        key="access_token",
        path="/",
        secure=settings.COOKIE_SECURE,
        httponly=True,
        samesite="lax",
    )
    response.delete_cookie(
        key="refresh_token",
        path="/api/v1/auth",
        secure=settings.COOKIE_SECURE,
        httponly=True,
        samesite="lax",
    )
    response.delete_cookie(
        key="csrf_token",
        path="/",
        secure=settings.COOKIE_SECURE,
        samesite="lax",
    )

    return MessageResponse(message="Logout realizado com sucesso.")


@router.get(
    "/me",
    response_model=UserResponse,
    status_code=status.HTTP_200_OK,
)
def get_me(current_user: User = Depends(get_current_user)):
    """Endpoint de rota protegida que retorna as informações do usuário autenticado."""
    return UserResponse.model_validate(current_user)
