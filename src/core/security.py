"""Módulo de segurança para criptografia de senhas (Argon2id) e emissão/validação de JWTs."""

import base64
from datetime import datetime, timedelta, timezone
import hashlib
from typing import Any, Dict
import uuid

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from cryptography.fernet import Fernet, MultiFernet
import jwt

from src.core.config import settings

_argon2_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4)

# Fallback de compatibilidade apenas para chamadas sem banco em testes unitários legados
_test_fallback_revoked: set[str] = set()


def revoke_token(token: str) -> None:
    """Compatibilidade de teste: adiciona ao conjunto de revogação em memória."""
    if token:
        _test_fallback_revoked.add(token.strip())


def is_token_revoked(token: str) -> bool:
    """Compatibilidade de teste: verifica se token consta na revogação em memória."""
    if not token:
        return True
    return token.strip() in _test_fallback_revoked


def _base64url_encode(data: bytes) -> str:
    """Codifica bytes em base64 URL-safe sem padding."""
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def hash_password(password: str) -> str:
    """Gera o hash da senha utilizando o algoritmo Argon2id oficial."""
    return _argon2_hasher.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verifica se a senha fornecida corresponde ao hash Argon2id."""
    if not hashed_password or not isinstance(hashed_password, str):
        return False
    if not plain_password or not isinstance(plain_password, str):
        return False

    try:
        return _argon2_hasher.verify(hashed_password, plain_password)
    except VerifyMismatchError:
        return False
    except Exception:
        return False


def create_token(data: Dict[str, Any], expires_delta: timedelta, token_type: str = "access") -> str:
    """Cria um token JWT (access ou refresh) utilizando a biblioteca PyJWT."""
    to_encode = data.copy()
    now = datetime.now(timezone.utc)
    expire = now + expires_delta
    if "jti" not in to_encode:
        to_encode["jti"] = str(uuid.uuid4())
    to_encode.update(
        {
            "exp": int(expire.timestamp()),
            "iat": int(now.timestamp()),
            "type": token_type,
        }
    )
    return jwt.encode(to_encode, settings.JWT_SECRET_KEY, algorithm=settings.ALGORITHM)


def create_access_token(data: Dict[str, Any], expires_delta: timedelta | None = None) -> str:
    """Cria um token de acesso de curta duração (padrão 15 min)."""
    delta = expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    return create_token(data, delta, token_type="access")


def create_refresh_token(data: Dict[str, Any], expires_delta: timedelta | None = None) -> str:
    """Cria um token de renovação de longa duração (padrão 24h)."""
    delta = expires_delta or timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    return create_token(data, delta, token_type="refresh")


def decode_token(token: str) -> Dict[str, Any]:
    """Decodifica e valida um token JWT. Lança ValueError se inválido, malformado ou expirado."""
    if not token or not isinstance(token, str):
        raise ValueError("Token inválido ou expirado")

    try:
        return jwt.decode(
            token,
            settings.JWT_SECRET_KEY,
            algorithms=[settings.ALGORITHM],
            options={"require": ["exp", "iat", "sub", "type", "jti"]},
        )
    except jwt.PyJWTError as e:
        raise ValueError("Token inválido ou expirado") from e


def _derive_fernet_key(key_material: str, domain_salt: bytes = b"equipment-encryption:") -> bytes:
    """Deriva chave Fernet de 32 bytes URL-safe a partir de material textual."""
    try:
        decoded = base64.urlsafe_b64decode(key_material.encode("utf-8"))
        if len(decoded) == 32:
            return key_material.encode("utf-8")
    except Exception:
        pass
    digest = hashlib.sha256(domain_salt + key_material.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


def _get_fernet():
    """Retorna instância de Fernet ou MultiFernet configurada com ENCRYPTION_KEY e rotação."""
    if settings.ENCRYPTION_KEY:
        primary_key = _derive_fernet_key(
            settings.ENCRYPTION_KEY, domain_salt=b"equipment-encryption:"
        )
    else:
        # Fallback legado para dev/test baseado em SECRET_KEY
        digest = hashlib.sha256(settings.SECRET_KEY.encode("utf-8")).digest()
        primary_key = base64.urlsafe_b64encode(digest)

    primary_fernet = Fernet(primary_key)

    if settings.ENCRYPTION_KEY_PREVIOUS:
        prev_key = _derive_fernet_key(
            settings.ENCRYPTION_KEY_PREVIOUS, domain_salt=b"equipment-encryption:"
        )
        return MultiFernet([primary_fernet, Fernet(prev_key)])

    return primary_fernet


def encrypt_windows_product_key(plain_key: str | None) -> str | None:
    """Criptografa simetricamente a chave de produto do Windows usando Fernet."""
    if plain_key is None or not plain_key.strip():
        return None
    fernet = _get_fernet()
    return fernet.encrypt(plain_key.strip().encode("utf-8")).decode("utf-8")


def decrypt_windows_product_key(encrypted_key: str | None) -> str | None:
    """Decriptografa a chave de produto do Windows encriptada."""
    if encrypted_key is None or not encrypted_key.strip():
        return None
    fernet = _get_fernet()
    return fernet.decrypt(encrypted_key.strip().encode("utf-8")).decode("utf-8")


def mask_windows_product_key(encrypted_or_plain_key: str | None) -> str | None:
    """Retorna máscara fixa para chave do Windows existente ou None."""
    if encrypted_or_plain_key is None or not str(encrypted_or_plain_key).strip():
        return None
    return "••••••••••••••••"
