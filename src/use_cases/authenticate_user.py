"""Caso de uso para autenticação de usuário com controle de rate limit e auditoria."""

import hashlib
import threading
from typing import Any, Dict

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.core.config import settings
from src.core.security import (
    _argon2_hasher,
    create_access_token,
    create_refresh_token,
    verify_password,
)
from src.infrastructure.repositories import LoginAttemptRepository, UserRepository

_rate_limit_lock = threading.Lock()
# Hash Argon2id pré-computado para mitigação de timing attack na enumeração de usuários
_DUMMY_ARGON2_HASH = _argon2_hasher.hash("dummy-timing-protection-password")


def _advisory_lock_id(key: str) -> int:
    """Gera identificador de 64-bit assinado para pg_advisory_xact_lock."""
    h = hashlib.sha256(key.encode("utf-8")).digest()
    return int.from_bytes(h[:8], byteorder="big", signed=True)


class RateLimitExceededException(Exception):
    """Exceção lançada quando o limite de tentativas de login é excedido por IP ou conta (HTTP 429)."""

    def __init__(
        self,
        message: str = "Acesso temporariamente bloqueado por motivos de segurança devido ao excesso de tentativas malsucedidas.",
    ):
        self.message = message
        super().__init__(self.message)


class InvalidCredentialsException(Exception):
    """Exceção genérica lançada quando as credenciais fornecidas são inválidas (HTTP 401)."""

    def __init__(self, message: str = "Credenciais de acesso inválidas."):
        self.message = message
        super().__init__(self.message)


class AuthenticateUserUseCase:
    """Caso de uso de autenticação de usuário com auditoria por email_attempted e IP."""

    def __init__(self, db: Session):
        self.db = db
        self.user_repo = UserRepository(db)
        self.login_attempt_repo = LoginAttemptRepository(db)

    def execute(self, email: str, password: str, ip_address: str) -> Dict[str, Any]:
        """Executa validação, rate limiting e auditoria no login com proteção contra corrida.

        Em conformidade com a Constituição e RN-REF-03 / RN-REF-04:
        - Bloqueia IP com RATE_LIMIT_MAX_ATTEMPTS falhas nos últimos RATE_LIMIT_WINDOW_MINUTES.
        - Bloqueia conta com max(1, RATE_LIMIT_MAX_ATTEMPTS // 2) falhas no mesmo período.
        - Protege contra corrida via pg_advisory_xact_lock ordenado (PostgreSQL) ou _rate_limit_lock (SQLite).
        - Mitiga timing attack de enumeração de usuários com verificação contra hash Argon2id dummy.
        """
        is_pg = False
        try:
            bind = self.db.get_bind()
            if bind is not None and bind.dialect.name == "postgresql":
                is_pg = True
        except Exception:
            is_pg = False

        if is_pg:
            clean_email = (email or "").lower().strip()
            clean_ip = (ip_address or "").strip()
            email_lock_id = _advisory_lock_id(f"login_email:{clean_email}")
            ip_lock_id = _advisory_lock_id(f"login_ip:{clean_ip}")
            self.db.execute(select(func.pg_advisory_xact_lock(email_lock_id)))
            self.db.execute(select(func.pg_advisory_xact_lock(ip_lock_id)))
            return self._execute_locked(email, password, ip_address)

        with _rate_limit_lock:
            return self._execute_locked(email, password, ip_address)

    def _execute_locked(self, email: str, password: str, ip_address: str) -> Dict[str, Any]:
        window_minutes = settings.RATE_LIMIT_WINDOW_MINUTES
        max_ip_attempts = settings.RATE_LIMIT_MAX_ATTEMPTS

        # 1. Verifica taxa de tentativas malsucedidas por IP
        failed_ip_count = self.login_attempt_repo.count_recent_failed_attempts(
            ip_address, window_minutes=window_minutes
        )
        if failed_ip_count >= max_ip_attempts:
            raise RateLimitExceededException()

        # 2. Verifica taxa de tentativas malsucedidas por conta/email
        account_limit = max(1, max_ip_attempts // 2)
        failed_email_count = self.login_attempt_repo.count_recent_failed_attempts_by_email(
            email, window_minutes=window_minutes
        )
        if failed_email_count >= account_limit:
            raise RateLimitExceededException(
                "Acesso temporariamente bloqueado por motivos de segurança devido ao excesso de tentativas malsucedidas."
            )

        # 3. Busca usuário por email (case-insensitive e deleted_at IS NULL)
        user = self.user_repo.get_by_email(email)

        # 4. Validação de credenciais com proteção contra timing attack
        if user is None or not user.is_active or user.deleted_at is not None:
            verify_password(password, _DUMMY_ARGON2_HASH)
            self.login_attempt_repo.record_attempt(
                ip_address=ip_address,
                email_attempted=email,
                success=False,
            )
            self.db.commit()
            raise InvalidCredentialsException()

        if not verify_password(password, user.hashed_password):
            self.login_attempt_repo.record_attempt(
                ip_address=ip_address,
                email_attempted=email,
                success=False,
            )
            self.db.commit()
            raise InvalidCredentialsException()

        # 5. Registra sucesso da tentativa de login
        self.login_attempt_repo.record_attempt(
            ip_address=ip_address,
            email_attempted=email,
            success=True,
        )
        self.db.commit()

        # 6. Gera tokens JWT
        token_data = {
            "sub": str(user.id),
            "email": user.email,
            "role": user.role,
        }
        access_token = create_access_token(data=token_data)
        refresh_token = create_refresh_token(data={"sub": str(user.id)})

        return {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "user": user,
        }
