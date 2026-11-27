"""Caso de uso para autenticação de usuário com controle de rate limit e auditoria."""

import threading
from typing import Any, Dict
from sqlalchemy import text
from sqlalchemy.orm import Session
from src.core.config import settings
from src.core.security import create_access_token, create_refresh_token, verify_password
from src.infrastructure.repositories import LoginAttemptRepository, UserRepository

_rate_limit_lock = threading.Lock()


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
        """Executa validação, rate limiting e auditoria no login.

        Em conformidade com a Constituição e RN-REF-03 / RN-REF-04:
        - Bloqueia IP com RATE_LIMIT_MAX_ATTEMPTS falhas nos últimos RATE_LIMIT_WINDOW_MINUTES.
        - Bloqueia conta com RATE_LIMIT_MAX_ATTEMPTS // 2 (mín 5) falhas no mesmo período.
        - Protege contra corrida via pg_advisory_xact_lock (PostgreSQL) ou _rate_limit_lock (SQLite).
        - Busca usuário de forma case-insensitive e valida deleted_at IS NULL e is_active.
        - Grava email_attempted e ip_address na tabela login_attempts sem armazenar a senha.
        - Controla transação unificada.
        """
        is_pg = False
        try:
            bind = self.db.get_bind()
            if bind is not None and bind.dialect.name == "postgresql":
                is_pg = True
        except Exception:
            is_pg = False

        lock_acquired = False
        if is_pg:
            clean_email = (email or "").lower().strip()
            clean_ip = (ip_address or "").strip()
            self.db.execute(
                text("SELECT pg_advisory_xact_lock(1, hashtext(:email_key))"),
                {"email_key": f"login_email_{clean_email}"},
            )
            self.db.execute(
                text("SELECT pg_advisory_xact_lock(2, hashtext(:ip_key))"),
                {"ip_key": f"login_ip_{clean_ip}"},
            )
        else:
            _rate_limit_lock.acquire()
            lock_acquired = True

        try:
            # 1. Verifica taxa de tentativas malsucedidas por IP e por conta
            failed_ip_count = self.login_attempt_repo.count_recent_failed_attempts(
                ip_address, window_minutes=settings.RATE_LIMIT_WINDOW_MINUTES
            )
            if failed_ip_count >= settings.RATE_LIMIT_MAX_ATTEMPTS:
                raise RateLimitExceededException()

            account_limit = max(1, settings.RATE_LIMIT_MAX_ATTEMPTS // 2)
            failed_email_count = self.login_attempt_repo.count_recent_failed_attempts_by_email(
                email, window_minutes=settings.RATE_LIMIT_WINDOW_MINUTES
            )
            if failed_email_count >= account_limit:
                raise RateLimitExceededException(
                    "Acesso temporariamente bloqueado por motivos de segurança devido ao excesso de tentativas malsucedidas."
                )

            # 2. Busca usuário por email (case-insensitive e deleted_at IS NULL)
            user = self.user_repo.get_by_email(email)

            # 3. Valida credenciais (existência do usuário, ativo, não deletado e senha correta)
            is_valid = (
                user is not None
                and user.is_active
                and user.deleted_at is None
                and verify_password(password, user.hashed_password)
            )

            if not is_valid:
                # Registra falha de tentativa para auditoria sem expor credenciais
                self.login_attempt_repo.record_attempt(
                    ip_address=ip_address,
                    email_attempted=email,
                    success=False,
                )
                self.db.commit()
                raise InvalidCredentialsException()

            # 4. Registra sucesso da tentativa de login
            self.login_attempt_repo.record_attempt(
                ip_address=ip_address,
                email_attempted=email,
                success=True,
            )
            self.db.commit()

            # 5. Gera tokens JWT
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
        finally:
            if lock_acquired:
                _rate_limit_lock.release()
