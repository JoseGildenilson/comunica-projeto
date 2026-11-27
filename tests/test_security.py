"""Testes unitários para os serviços de segurança, Argon2id, JWT e criptografia de chaves Windows."""
from datetime import timedelta
import base64
import pytest
from src.core.security import (
    hash_password,
    verify_password,
    create_access_token,
    create_refresh_token,
    decode_token,
    create_token,
    _base64url_encode,
    encrypt_windows_product_key,
    decrypt_windows_product_key,
    mask_windows_product_key,
)


def test_password_hashing_and_verification():
    """Testa a geração de hash Argon2id e a verificação de senhas corretas e incorretas."""
    password = "MinhaSenhaSuperSegura123!"
    hashed = hash_password(password)

    assert hashed is not None
    assert hashed != password
    assert verify_password(password, hashed) is True
    assert verify_password("SenhaIncorreta", hashed) is False
    assert verify_password(password, "hash_invalido_corrompido") is False


def test_password_hashing_entropy_and_dynamic_salt():
    """Testa se senhas idênticas geram hashes distintos devido ao salt dinâmico (TASK-QA-02)."""
    password = "SenhaIdentica123!"
    h1 = hash_password(password)
    h2 = hash_password(password)

    assert h1 != h2
    assert verify_password(password, h1) is True
    assert verify_password(password, h2) is True
    assert verify_password("OutraSenhaErrada", h1) is False
    assert verify_password("OutraSenhaErrada", h2) is False


def test_verify_password_fallback_formats_and_exceptions():
    """Testa que verify_password valida hashes Argon2id oficiais e rejeita formatos legados scrypt (CRIT-02)."""
    # Formato legado scrypt deve retornar False (fallback inseguro removido)
    fake_scrypt_hash = "$argon2id$v=19$m=65536,t=3,p=4$1234567890abcdef$derived"
    assert verify_password("minhasenha", fake_scrypt_hash) is False

    # Hash corrompido que dispara exceção no hasher
    broken_hash = "$argon2id$v=19$m=65536,t=3,p=4$===invalid_base64_salt===$$$"
    assert verify_password("minhasenha", broken_hash) is False

    # Entrada nula, não-string ou vazia
    assert verify_password("minhasenha", None) is False
    assert verify_password("minhasenha", 12345) is False
    assert verify_password("minhasenha", "") is False

    # Validação do formato padrão gerado por hash_password
    generated_hash = hash_password("minhasenha")
    assert generated_hash.startswith("$argon2id$v=19$m=65536,t=3,p=4$")
    assert generated_hash.count("$") == 5
    assert verify_password("minhasenha", generated_hash) is True
    assert verify_password("senhaerrada", generated_hash) is False




def test_jwt_access_token_lifecycle():
    """Testa a geração e decodificação de access token JWT."""
    payload = {"sub": "1", "email": "tecnico@empresa.com", "role": "tecnico"}
    token = create_access_token(data=payload)

    assert isinstance(token, str)
    decoded = decode_token(token)

    assert decoded["sub"] == "1"
    assert decoded["email"] == "tecnico@empresa.com"
    assert decoded["role"] == "tecnico"
    assert decoded["type"] == "access"
    assert "exp" in decoded
    assert "iat" in decoded


def test_jwt_refresh_token_lifecycle():
    """Testa a geração e decodificação de refresh token JWT."""
    payload = {"sub": "1"}
    token = create_refresh_token(data=payload)

    assert isinstance(token, str)
    decoded = decode_token(token)

    assert decoded["sub"] == "1"
    assert decoded["type"] == "refresh"


def test_jwt_expired_token():
    """Testa a rejeição de tokens expirados."""
    payload = {"sub": "1"}
    token = create_token(data=payload, expires_delta=timedelta(seconds=-10), token_type="access")

    with pytest.raises(ValueError, match="expirado"):
        decode_token(token)


def test_jwt_invalid_token_format_or_signature():
    """Testa a decodificação de tokens com formato ou assinatura inválida."""
    with pytest.raises(ValueError, match="Token inválido ou expirado"):
        decode_token("token_invalido_sem_pontos")

    with pytest.raises(ValueError, match="Token inválido ou expirado"):
        decode_token("header.payload.assinatura_falsa")


def test_jwt_invalid_payload_json():
    """Testa o tratamento de exceção em tokens com payload corrompido/não-JSON."""
    import hmac, hashlib
    from src.core.config import settings

    header_b64 = _base64url_encode(b'{"alg":"HS256","typ":"JWT"}')
    invalid_payload_b64 = _base64url_encode(b"not_a_json_string")
    signing_input = f"{header_b64}.{invalid_payload_b64}".encode()
    signature = hmac.new(settings.JWT_SECRET_KEY.encode(), signing_input, hashlib.sha256).digest()
    sig_b64 = base64.urlsafe_b64encode(signature).decode().rstrip("=")

    bad_token = f"{header_b64}.{invalid_payload_b64}.{sig_b64}"

    with pytest.raises(ValueError, match="Token inválido ou expirado"):
        decode_token(bad_token)


def test_extract_client_ip_trusted_and_untrusted():
    """Testa a extração de IP garantindo que apenas proxies configurados em settings.TRUSTED_PROXIES tenham cabeçalhos aceitos (TASK-QA-03 / HIGH-02)."""
    from starlette.requests import Request
    from src.api.routes import _extract_client_ip, _is_trusted_proxy
    from src.core.config import settings

    # Configura rede Docker bridge e proxy interno via CIDR em TRUSTED_PROXIES
    settings.TRUSTED_PROXIES.add("172.20.0.0/16")
    settings.TRUSTED_PROXIES.add("10.0.0.1")
    try:
        def build_req(client_host, headers=None):
            raw_headers = []
            for k, v in (headers or {}).items():
                raw_headers.append((k.lower().encode("latin-1"), v.encode("latin-1")))
            scope = {
                "type": "http",
                "client": (client_host, 12345) if client_host is not None else None,
                "headers": raw_headers,
            }
            return Request(scope)

        # 1. Host não confiável tenta forjar X-Forwarded-For e X-Real-IP -> cabeçalhos devem ser ignorados
        untrusted_req = build_req("198.51.100.2", {"X-Forwarded-For": "203.0.113.1", "X-Real-IP": "203.0.113.2"})
        assert _extract_client_ip(untrusted_req) == "198.51.100.2"

        # 2. Proxy confiável (127.0.0.1) com X-Forwarded-For contendo múltiplos IPs -> extrai o cliente não confiável à direita
        trusted_req_xff = build_req("127.0.0.1", {"X-Forwarded-For": "203.0.113.195, 10.0.0.1"})
        assert _extract_client_ip(trusted_req_xff) == "203.0.113.195"

        # 3. Proxy confiável (testserver) com X-Real-IP -> extrai X-Real-IP
        trusted_req_real_ip = build_req("testserver", {"X-Real-IP": "198.51.100.77"})
        assert _extract_client_ip(trusted_req_real_ip) == "198.51.100.77"

        # 4. Proxy confiável sem nenhum cabeçalho de proxy -> retorna o próprio host
        trusted_req_direct = build_req("localhost")
        assert _extract_client_ip(trusted_req_direct) == "localhost"

        # 5. Request sem client -> fallback seguro para 127.0.0.1
        no_client_req = build_req(None)
        assert _extract_client_ip(no_client_req) == "127.0.0.1"

        # 6. Proxy confiável Docker bridge (172.20.0.3) com X-Real-IP -> extrai X-Real-IP
        docker_req_real_ip = build_req("172.20.0.3", {"X-Real-IP": "203.0.113.50"})
        assert _extract_client_ip(docker_req_real_ip) == "203.0.113.50"

        # 7. Proxy confiável (172.20.0.3) com X-Forwarded-For contendo prefixo forjado -> extrai o IP real do cliente (à direita)
        docker_req_spoofed = build_req("172.20.0.3", {"X-Forwarded-For": "10.99.0.1, 1.2.3.4"})
        assert _extract_client_ip(docker_req_spoofed) == "1.2.3.4"

        # 8. Proxy confiável onde todos os IPs em X-Forwarded-For são privados (não confiáveis) -> retorna o IP original (à direita)
        internal_chain_req = build_req("172.20.0.3", {"X-Forwarded-For": "10.99.0.1, 10.99.0.2"})
        assert _extract_client_ip(internal_chain_req) == "10.99.0.2"

        # 9. Proxy confiável com X-Real-IP contendo apenas espaços -> cai para X-Forwarded-For ou host
        empty_real_ip_req = build_req("127.0.0.1", {"X-Real-IP": "   ", "X-Forwarded-For": "203.0.113.77"})
        assert _extract_client_ip(empty_real_ip_req) == "203.0.113.77"

        # 10. Proxy confiável com X-Forwarded-For contendo apenas espaços -> cai para client_host
        empty_xff_req = build_req("127.0.0.1", {"X-Forwarded-For": "   "})
        assert _extract_client_ip(empty_xff_req) == "127.0.0.1"

        # 11. Proxy confiável onde todas as entradas X-Forwarded-For são proxies confiáveis -> retorna a primeira
        all_trusted_xff_req = build_req("127.0.0.1", {"X-Forwarded-For": "127.0.0.1, 127.0.0.2"})
        assert _extract_client_ip(all_trusted_xff_req) == "127.0.0.1"

        # 12. Host não resolvível / inválido -> não é proxy confiável e não dispara exceção
        invalid_host_req = build_req("invalid_hostname_format", {"X-Real-IP": "1.2.3.4"})
        assert _extract_client_ip(invalid_host_req) == "invalid_hostname_format"

        # 13. Validação direta do helper _is_trusted_proxy: apenas loopback e TRUSTED_PROXIES
        assert _is_trusted_proxy("") is False
        assert _is_trusted_proxy(None) is False
        assert _is_trusted_proxy("127.0.0.1") is True
        assert _is_trusted_proxy("127.0.0.2") is True  # loopback subnet não explícito em set
        assert _is_trusted_proxy("::1") is True
        assert _is_trusted_proxy("localhost") is True
        assert _is_trusted_proxy("testserver") is True
        assert _is_trusted_proxy("172.20.0.5") is True  # confiável via CIDR 172.20.0.0/16
        assert _is_trusted_proxy("10.10.10.10") is False  # rede privada 10/8 não é confiável automaticamente
        assert _is_trusted_proxy("192.168.1.1") is False  # rede privada 192.168/16 não é confiável automaticamente
        assert _is_trusted_proxy("203.0.113.1") is False
        assert _is_trusted_proxy("not-an-ip") is False
    finally:
        settings.TRUSTED_PROXIES.discard("172.20.0.0/16")
        settings.TRUSTED_PROXIES.discard("10.0.0.1")


def test_login_rate_limiting_blocks_spoofed_x_forwarded_for(db_session):
    """Testa que atacante com host não confiável não consegue burlar rate limit rotacionando X-Forwarded-For (CRIT-02)."""
    from starlette.testclient import TestClient
    from src.main import app
    from src.core.database import get_db

    def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    try:
        untrusted_client = TestClient(app, client=("198.51.100.99", 54321))

        # Executa 10 tentativas falhas com cabeçalhos X-Forwarded-For diferentes
        for i in range(10):
            resp = untrusted_client.post(
                "/api/v1/auth/login",
                json={"email": f"attacker_{i}@example.com", "password": "wrongpassword"},
                headers={"X-Forwarded-For": f"10.200.0.{i}"},
            )
            assert resp.status_code == 401

        # A 11ª tentativa originada do mesmo host não confiável deve ser bloqueada com 429
        blocked_resp = untrusted_client.post(
            "/api/v1/auth/login",
            json={"email": "attacker_final@example.com", "password": "wrongpassword"},
            headers={"X-Forwarded-For": "10.200.0.99"},
        )
        assert blocked_resp.status_code == 429
        assert "bloqueado" in blocked_resp.json()["detail"].lower()
    finally:
        app.dependency_overrides.clear()


def test_login_rate_limiting_blocks_spoofed_x_forwarded_for_through_trusted_proxy(db_session):
    """Testa que atacante enviando requisições através de proxy confiável não burla rate limit com prefixo XFF rotacionado."""
    from starlette.testclient import TestClient
    from src.main import app
    from src.core.database import get_db
    from src.core.config import settings

    def _override_get_db():
        yield db_session

    settings.TRUSTED_PROXIES.add("172.20.0.2")
    app.dependency_overrides[get_db] = _override_get_db
    try:
        # Simula requisições passando por proxy Docker confiável (172.20.0.2)
        trusted_proxy_client = TestClient(app, client=("172.20.0.2", 50000))

        # Atacante conecta com IP real 198.51.100.99 e tenta forjar prefixos X-Forwarded-For diferentes
        for i in range(10):
            resp = trusted_proxy_client.post(
                "/api/v1/auth/login",
                json={"email": f"attacker_{i}@example.com", "password": "wrongpassword"},
                headers={"X-Forwarded-For": f"10.99.0.{i}, 198.51.100.99"},
            )
            assert resp.status_code == 401

        # A 11ª tentativa deve ser bloqueada com 429
        blocked_resp = trusted_proxy_client.post(
            "/api/v1/auth/login",
            json={"email": "attacker_final@example.com", "password": "wrongpassword"},
            headers={"X-Forwarded-For": "10.99.0.99, 198.51.100.99"},
        )
        assert blocked_resp.status_code == 429
        assert "bloqueado" in blocked_resp.json()["detail"].lower()

        # Usuário legítimo de outro IP através do mesmo proxy NÃO deve ser bloqueado (evita DoS global)
        legit_resp = trusted_proxy_client.post(
            "/api/v1/auth/login",
            json={"email": "legit@example.com", "password": "anypassword"},
            headers={"X-Forwarded-For": "203.0.113.5"},
        )
        assert legit_resp.status_code == 401
    finally:
        settings.TRUSTED_PROXIES.discard("172.20.0.2")
        app.dependency_overrides.clear()



def test_windows_product_key_encryption_decryption_and_masking():
    """Testa encriptação Fernet, decriptação fiel e mascaramento de chaves Windows."""
    raw_key = "VK9X2-N8Y4R-W3M2T-K7P1Q-L9Z0A"

    # Encriptação e decriptação válidas
    encrypted = encrypt_windows_product_key(raw_key)
    assert encrypted is not None
    assert encrypted != raw_key
    assert len(encrypted) > 20

    decrypted = decrypt_windows_product_key(encrypted)
    assert decrypted == raw_key

    # Mascaramento
    assert mask_windows_product_key(encrypted) == "••••••••••••••••"
    assert mask_windows_product_key(raw_key) == "••••••••••••••••"
    assert mask_windows_product_key(None) is None
    assert mask_windows_product_key("") is None
    assert mask_windows_product_key("   ") is None

    # Entradas vazias na encriptação e decriptação
    assert encrypt_windows_product_key(None) is None
    assert encrypt_windows_product_key("") is None
    assert encrypt_windows_product_key("   ") is None

    assert decrypt_windows_product_key(None) is None
    assert decrypt_windows_product_key("") is None
    assert decrypt_windows_product_key("   ") is None


def test_multifernet_encryption_key_rotation():
    """Testa o suporte a MultiFernet quando ENCRYPTION_KEY_PREVIOUS está configurada (CRIT-01)."""
    from unittest.mock import patch
    from src.core.config import settings

    old_key = "antiga-chave-secreta-de-32-chars-longa"
    new_key = "nova-chave-secreta-de-32-chars-longa"

    with patch.object(settings, "ENCRYPTION_KEY", old_key), patch.object(settings, "ENCRYPTION_KEY_PREVIOUS", None):
        plain = "WINDOWS-PRODUCT-KEY-OLD-KEY"
        encrypted_with_old = encrypt_windows_product_key(plain)

    # Com a chave nova e a antiga como previous, deve decriptar dados encriptados com a chave antiga
    with patch.object(settings, "ENCRYPTION_KEY", new_key), patch.object(settings, "ENCRYPTION_KEY_PREVIOUS", old_key):
        decrypted = decrypt_windows_product_key(encrypted_with_old)
        assert decrypted == plain

        # E nova encriptação usa a nova chave
        new_encrypted = encrypt_windows_product_key("NOVA-CHAVE-TESTE")
        assert decrypt_windows_product_key(new_encrypted) == "NOVA-CHAVE-TESTE"


def test_settings_production_validation_strict():
    """Testa validações rigorosas de Settings em produção (CRIT-01 / LOW-03)."""
    from src.core.config import Settings

    # Rejeita chaves idênticas em produção
    with pytest.raises(RuntimeError, match="distintas"):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY="chave-de-producao-verdadeiramente-segura-e-longa-32-chars",
            JWT_SECRET_KEY="chave-compartilhada-insegura-32-chars-longa",
            ENCRYPTION_KEY="chave-compartilhada-insegura-32-chars-longa",
        )

    # Rejeita chaves curtas (< 32 caracteres)
    with pytest.raises(RuntimeError, match="no mínimo 32 caracteres"):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY="chave-de-producao-verdadeiramente-segura-e-longa-32-chars",
            JWT_SECRET_KEY="curta",
            ENCRYPTION_KEY="chave-de-criptografia-longa-suficiente-32-chars",
        )

    # Rejeita placeholders conhecidos
    with pytest.raises(RuntimeError, match="conhecidos/inseguros"):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY="chave-de-producao-verdadeiramente-segura-e-longa-32-chars",
            JWT_SECRET_KEY="super-secret-key-change-in-production-1234567890",
            ENCRYPTION_KEY="chave-de-criptografia-longa-suficiente-32-chars",
        )


def test_verify_password_does_not_call_scrypt_on_wrong_argon2_password():
    """Valida que verify_password com senha incorreta para Argon2id não executa fallback scrypt (Bug #23)."""
    from unittest.mock import patch
    import hashlib

    password = "CorrectPassword123!"
    hashed = hash_password(password)

    with patch("hashlib.scrypt", wraps=hashlib.scrypt) as mock_scrypt:
        result = verify_password("WrongPassword!", hashed)
        assert result is False
        mock_scrypt.assert_not_called()


def test_decode_token_algorithm_mismatch_and_missing_claims():
    """Valida rejeição de tokens com algoritmo incorreto ou claims obrigatórias ausentes (Bug #18)."""
    import jwt
    from datetime import datetime, timezone
    from src.core.config import settings

    now_ts = int(datetime.now(timezone.utc).timestamp())

    # Algoritmo incorreto (ex: 'none' ou 'HS512')
    token_bad_alg = jwt.encode(
        {"sub": "1", "exp": now_ts + 3600},
        "wrong_or_other_secret",
        algorithm="HS512",
    )
    with pytest.raises(ValueError, match="Token inválido"):
        decode_token(token_bad_alg)

    # Token sem sub
    token_no_sub = jwt.encode(
        {"exp": now_ts + 3600, "type": "access"},
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )
    with pytest.raises(ValueError, match="Token inválido"):
        decode_token(token_no_sub)

    # Token sem exp
    token_no_exp = jwt.encode(
        {"sub": "1", "type": "access"},
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )
    with pytest.raises(ValueError, match="Token inválido"):
        decode_token(token_no_exp)


def test_persistent_revocation_in_database(db_session):
    """Valida revogação persistente no banco de dados via tabela RevokedToken (Bug #6)."""
    from src.core.security import (
        create_access_token,
        revoke_token,
        is_token_revoked,
        decode_token,
        clean_expired_revoked_tokens,
    )
    from src.domain.models import RevokedToken
    from sqlalchemy import select

    token = create_access_token(data={"sub": "100", "role": "tecnico"})
    assert not is_token_revoked(token, db=db_session)

    # Revoga com sessão do banco
    revoke_token(token, db=db_session)
    assert is_token_revoked(token, db=db_session)

    # Token não pode mais ser decodificado
    with pytest.raises(ValueError, match="Token revogado"):
        decode_token(token, db=db_session)

    # Verifica se jti foi persistido no banco
    rows = db_session.execute(select(RevokedToken)).scalars().all()
    assert len(rows) >= 1

    # Limpeza de tokens não deve apagar token que ainda não expirou
    deleted_count = clean_expired_revoked_tokens(db=db_session)
    assert deleted_count == 0


def test_clean_expired_revoked_tokens_deletes_expired(db_session):
    """Testa se clean_expired_revoked_tokens remove apenas tokens cuja expiração já passou."""
    from datetime import datetime, timedelta, timezone
    from src.core.security import clean_expired_revoked_tokens
    from src.domain.models import RevokedToken
    from sqlalchemy import select

    expired_entry = RevokedToken(
        jti="expired-test-uuid-1",
        expires_at=datetime.now(timezone.utc) - timedelta(hours=2),
    )
    db_session.add(expired_entry)
    db_session.commit()

    deleted = clean_expired_revoked_tokens(db=db_session)
    assert deleted >= 1

    check = db_session.execute(
        select(RevokedToken).where(RevokedToken.jti == "expired-test-uuid-1")
    ).scalar_one_or_none()
    assert check is None


def test_extract_client_ip_with_invalid_ip_headers():
    """Testa que cabeçalhos com valores que não são IP válidos são rejeitados e sofrem fallback seguro."""
    from starlette.requests import Request
    from src.api.routes import _extract_client_ip

    def build_req(client_host, headers=None):
        raw_headers = []
        for k, v in (headers or {}).items():
            raw_headers.append((k.lower().encode("latin-1"), v.encode("latin-1")))
        scope = {
            "type": "http",
            "client": (client_host, 12345) if client_host is not None else None,
            "headers": raw_headers,
        }
        return Request(scope)

    # Proxy confiável enviando X-Real-IP não numérico/inválido
    req_bad_real_ip = build_req("127.0.0.1", {"X-Real-IP": "nao-e-ip-valido"})
    assert _extract_client_ip(req_bad_real_ip) == "127.0.0.1"

    # Proxy confiável enviando X-Forwarded-For com valor não-IP
    req_bad_xff = build_req("127.0.0.1", {"X-Forwarded-For": "garbage_value"})
    assert _extract_client_ip(req_bad_xff) == "127.0.0.1"

    # Proxy confiável enviando X-Forwarded-For misturando lixo e IP válido
    req_mixed_xff = build_req("127.0.0.1", {"X-Forwarded-For": "garbage, 203.0.113.88"})
    assert _extract_client_ip(req_mixed_xff) == "203.0.113.88"


def test_settings_env_and_cookies_configuration(monkeypatch):
    """Testa carregamento de variáveis de ambiente no Settings e helpers auxiliares."""
    from src.core.config import Settings, _get_int_env, _get_bool_env, _get_set_env

    # Testes dos helpers de conversão
    monkeypatch.setenv("TEST_INT_VALID", "42")
    monkeypatch.setenv("TEST_INT_INVALID", "not-an-int")
    assert _get_int_env("TEST_INT_VALID", 10) == 42
    assert _get_int_env("TEST_INT_INVALID", 10) == 10
    assert _get_int_env("TEST_INT_UNSET", 10) == 10

    monkeypatch.setenv("TEST_BOOL_TRUE", "1")
    monkeypatch.setenv("TEST_BOOL_FALSE", "false")
    assert _get_bool_env("TEST_BOOL_TRUE", False) is True
    assert _get_bool_env("TEST_BOOL_FALSE", True) is False
    assert _get_bool_env("TEST_BOOL_UNSET", True) is True

    monkeypatch.setenv("TEST_SET_VAL", "10.0.0.1, 10.0.0.2")
    assert _get_set_env("TEST_SET_VAL", "default") == {"10.0.0.1", "10.0.0.2"}

    # Instanciação de Settings com env vars customizadas
    monkeypatch.setenv("ACCESS_TOKEN_EXPIRE_MINUTES", "30")
    monkeypatch.setenv("REFRESH_TOKEN_EXPIRE_DAYS", "7")
    monkeypatch.setenv("RATE_LIMIT_MAX_ATTEMPTS", "20")
    monkeypatch.setenv("RATE_LIMIT_WINDOW_MINUTES", "10")
    monkeypatch.setenv("COOKIE_SECURE", "true")
    monkeypatch.setenv("TRUSTED_PROXIES", "10.1.1.1,10.1.1.2")

    custom_settings = Settings()
    assert custom_settings.ACCESS_TOKEN_EXPIRE_MINUTES == 30
    assert custom_settings.REFRESH_TOKEN_EXPIRE_DAYS == 7
    assert custom_settings.RATE_LIMIT_MAX_ATTEMPTS == 20
    assert custom_settings.RATE_LIMIT_WINDOW_MINUTES == 10
    assert custom_settings.COOKIE_SECURE is True
    assert "10.1.1.1" in custom_settings.TRUSTED_PROXIES


def test_security_db_session_and_error_handling(monkeypatch, db_session):
    """Testa branches de sessão de banco, tratamento de exceções e decodificação inválida."""
    from unittest.mock import MagicMock
    import src.core.security as sec
    from src.core.security import (
        _get_db_session,
        clean_expired_revoked_tokens,
        revoke_token,
        is_token_revoked,
        decode_token,
        create_access_token,
    )

    # 1. decode_token com tipos não string
    with pytest.raises(ValueError, match="Token inválido"):
        decode_token(None)
    with pytest.raises(ValueError, match="Token inválido"):
        decode_token(12345)

    # 2. _get_db_session quando engine é postgresql e cria sessão fechável
    mock_engine = MagicMock()
    mock_engine.dialect.name = "postgresql"
    mock_session = MagicMock()
    monkeypatch.setattr("src.core.database.engine", mock_engine)
    monkeypatch.setattr("src.core.database.SessionLocal", lambda: mock_session)

    sess, close_needed = _get_db_session(None)
    assert sess == mock_session
    assert close_needed is True

    # 2b. _get_db_session com exceção ao instanciar SessionLocal
    monkeypatch.setattr("src.core.database.SessionLocal", MagicMock(side_effect=Exception("SessionLocal failed")))
    sess_err, close_err = _get_db_session(None)
    assert sess_err is None
    assert close_err is False
    monkeypatch.setattr("src.core.database.SessionLocal", lambda: mock_session)

    # 3. clean_expired_revoked_tokens com erro no execute (cobre rollback e finally close)
    mock_session.execute.side_effect = Exception("DB error")
    deleted = clean_expired_revoked_tokens(None)
    assert deleted == 0
    mock_session.rollback.assert_called()
    mock_session.close.assert_called()

    # 4. revoke_token com mock postgresql e erro no execute (cobre rollback e finally close)
    mock_session.reset_mock()
    mock_session.execute.side_effect = Exception("DB error")
    revoke_token("test-token-error", None)
    mock_session.rollback.assert_called()
    mock_session.close.assert_called()

    # 5. is_token_revoked com mock postgresql e row encontrada (cobre row is not None e finally close)
    mock_session.reset_mock()
    mock_row = MagicMock()
    mock_session.execute.side_effect = None
    mock_session.execute.return_value.scalar_one_or_none.return_value = mock_row
    sec._revoked_tokens.discard("remote_worker_tok")
    assert is_token_revoked("remote_worker_tok", None) is True
    mock_session.close.assert_called()

    # 6. is_token_revoked com erro no execute
    mock_session.reset_mock()
    mock_session.execute.side_effect = Exception("Query error")
    sec._revoked_tokens.discard("remote_error_tok")
    assert is_token_revoked("remote_error_tok", None) is False
    mock_session.close.assert_called()

    # Restaura monkeypatch para executar testes em memória / SQLite
    monkeypatch.undo()

    # 6b. Cobertura explícita de fallback SQLite/em-memória (independente do banco da suíte)
    mock_sqlite_engine = MagicMock()
    mock_sqlite_engine.dialect.name = "sqlite"
    monkeypatch.setattr("src.core.database.engine", mock_sqlite_engine)
    assert _get_db_session(None) == (None, False)
    sec._revoked_tokens.discard("mem-only-fallback-token")
    revoke_token("mem-only-fallback-token")
    assert is_token_revoked("mem-only-fallback-token") is True
    sec._revoked_tokens.discard("mem-only-fallback-token")
    monkeypatch.undo()

    # 7. revoke_token com token sem exp e token sem jti
    import jwt
    from src.core.config import settings

    no_exp_jwt = jwt.encode(
        {"sub": "1", "jti": "custom-uuid-no-exp"},
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )
    revoke_token(no_exp_jwt)
    assert is_token_revoked(no_exp_jwt) is True

    no_jti_jwt = jwt.encode(
        {"sub": "1", "exp": 1800000000},
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )
    revoke_token(no_jti_jwt)
    assert is_token_revoked(no_jti_jwt) is True

    # 8. is_token_revoked com strings em branco e jti em _revoked_tokens
    assert is_token_revoked("   ") is True
    tok_new = create_access_token(data={"sub": "201", "role": "tecnico"})
    unver = jwt.decode(tok_new, options={"verify_signature": False})
    sec._revoked_tokens.discard(tok_new)
    sec._revoked_tokens.add(str(unver["jti"]))
    assert is_token_revoked(tok_new) is True

    # 8. Revogação dupla no banco para cobrir existing is not None
    tok = create_access_token(data={"sub": "200", "role": "tecnico"})
    revoke_token(tok, db=db_session)
    revoke_token(tok, db=db_session)

    # 9. _get_db_session com exceção no import
    monkeypatch.setattr(
        "src.core.database.SessionLocal", MagicMock(side_effect=Exception("Import fail"))
    )
    s, c = _get_db_session(None)
    assert s is None
    assert c is False
    assert clean_expired_revoked_tokens(None) == 0
