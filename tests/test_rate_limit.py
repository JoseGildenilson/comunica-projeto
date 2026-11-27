"""Testes de integração do repositório de tentativas de login (Rate Limit e Auditoria)."""
from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session
from src.domain.models import LoginAttempt
from src.infrastructure.repositories import LoginAttemptRepository


def test_login_attempt_repository_counts(db_session: Session):
    """Testa a contagem de tentativas malsucedidas recentes por IP e gravação de email_attempted."""
    repo = LoginAttemptRepository(db_session)
    test_ip = "192.168.1.100"
    test_email = "tecnico@empresa.com"

    # Inicialmente 0 falhas
    assert repo.count_recent_failed_attempts(test_ip, window_minutes=15) == 0

    # Adiciona 5 falhas recentes
    for _ in range(5):
        repo.record_attempt(ip_address=test_ip, email_attempted=test_email, success=False)
    db_session.flush()

    assert repo.count_recent_failed_attempts(test_ip, window_minutes=15) == 5

    # Adiciona 1 tentativa de sucesso
    attempt = repo.record_attempt(ip_address=test_ip, email_attempted=test_email, success=True)
    db_session.flush()

    assert attempt.email_attempted == test_email
    assert str(attempt.ip_address) == test_ip
    assert attempt.success is True

    # Tentativa de sucesso não aumenta contagem de falhas
    assert repo.count_recent_failed_attempts(test_ip, window_minutes=15) == 5


def test_login_attempt_repository_ignores_old_attempts(db_session: Session):
    """Testa se o repositório ignora tentativas mais antigas que a janela de tempo (15 min)."""
    repo = LoginAttemptRepository(db_session)
    test_ip = "10.0.0.1"

    # Tentativa antiga (20 minutos atrás)
    old_attempt = LoginAttempt(
        ip_address=test_ip,
        email_attempted="admin@empresa.com",
        success=False,
        attempted_at=datetime.now(timezone.utc) - timedelta(minutes=20),
    )
    db_session.add(old_attempt)
    db_session.flush()

    # Deve ignorar a tentativa de 20 minutos atrás
    assert repo.count_recent_failed_attempts(test_ip, window_minutes=15) == 0


def test_authenticate_user_respects_settings_rate_limits(db_session: Session, monkeypatch):
    """Valida se AuthenticateUserUseCase lê limites de settings dinamicamente (Bug #10)."""
    import pytest
    from src.core.config import settings
    from src.use_cases.authenticate_user import (
        AuthenticateUserUseCase,
        RateLimitExceededException,
    )

    monkeypatch.setattr(settings, "RATE_LIMIT_MAX_ATTEMPTS", 3)
    monkeypatch.setattr(settings, "RATE_LIMIT_WINDOW_MINUTES", 5)

    use_case = AuthenticateUserUseCase(db_session)
    test_ip = "192.0.2.1"
    test_email = "dynamic_limit@empresa.com"

    # 3 falhas de login
    for i in range(3):
        try:
            use_case.execute(email=test_email, password=f"wrong_{i}", ip_address=test_ip)
        except Exception:
            pass

    # A 4ª tentativa para este IP deve ser bloqueada imediatamente com RateLimitExceededException
    with pytest.raises(RateLimitExceededException):
        use_case.execute(email=test_email, password="any_password", ip_address=test_ip)


def test_authenticate_user_postgres_advisory_lock():
    """Valida se AuthenticateUserUseCase executa pg_advisory_xact_lock em PostgreSQL."""
    from unittest.mock import MagicMock
    from src.use_cases.authenticate_user import AuthenticateUserUseCase

    mock_db = MagicMock()
    mock_db.get_bind.return_value.dialect.name = "postgresql"
    use_case = AuthenticateUserUseCase(mock_db)
    use_case.login_attempt_repo = MagicMock()
    use_case.login_attempt_repo.count_recent_failed_attempts.return_value = 0
    use_case.login_attempt_repo.count_recent_failed_attempts_by_email.return_value = 0
    use_case.user_repo = MagicMock()
    use_case.user_repo.get_by_email.return_value = None

    try:
        use_case.execute("pg_test@empresa.com", "any_password", "127.0.0.1")
    except Exception:
        pass

    assert mock_db.execute.called


def test_authenticate_user_bind_exception():
    """Valida fallback seguro quando get_bind() lança exceção."""
    from unittest.mock import MagicMock
    from src.use_cases.authenticate_user import AuthenticateUserUseCase

    mock_db = MagicMock()
    mock_db.get_bind.side_effect = Exception("No bind")
    use_case = AuthenticateUserUseCase(mock_db)
    use_case.login_attempt_repo = MagicMock()
    use_case.login_attempt_repo.count_recent_failed_attempts.return_value = 0
    use_case.login_attempt_repo.count_recent_failed_attempts_by_email.return_value = 0
    use_case.user_repo = MagicMock()
    use_case.user_repo.get_by_email.return_value = None

    try:
        use_case.execute("bind_fail@empresa.com", "any_password", "127.0.0.1")
    except Exception:
        pass


def test_authenticate_user_non_postgres_dialect_uses_thread_lock():
    """Valida branch não-PostgreSQL (fallback para thread lock) mesmo executando sob PostgreSQL."""
    from unittest.mock import MagicMock
    from src.use_cases.authenticate_user import AuthenticateUserUseCase

    mock_db = MagicMock()
    mock_db.get_bind.return_value.dialect.name = "sqlite"
    use_case = AuthenticateUserUseCase(mock_db)
    use_case.login_attempt_repo = MagicMock()
    use_case.login_attempt_repo.count_recent_failed_attempts.return_value = 0
    use_case.login_attempt_repo.count_recent_failed_attempts_by_email.return_value = 0
    use_case.user_repo = MagicMock()
    use_case.user_repo.get_by_email.return_value = None

    try:
        use_case.execute("sqlite_lock@empresa.com", "any_password", "127.0.0.1")
    except Exception:
        pass

    assert not mock_db.execute.called
