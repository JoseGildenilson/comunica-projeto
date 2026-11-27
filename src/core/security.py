"""Módulo de segurança para criptografia de senhas (Argon2id) e emissão/validação de JWTs."""

import base64
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
from typing import Any, Dict
import uuid
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
import jwt
from sqlalchemy.orm import Session
from src.core.config import settings

_argon2_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4)

# Lista de revogação de tokens em memória (fallback/cache rápido)
_revoked_tokens: set[str] = set()


def _get_db_session(db: Session | None = None) -> tuple[Session | None, bool]:
    """Obtém ou cria uma sessão de banco de dados se disponível."""
    if db is not None:
        return db, False
    try:
        from src.core.database import SessionLocal, engine

        # Em SQLite (testes unitários com StaticPool), sessões secundárias sem passagem explícita
        # de db conflitam com savepoints da transação de teste. Usa in-memory fallback.
        if engine is not None and engine.dialect.name == "sqlite":
            return None, False

        return SessionLocal(), True
    except Exception:
        return None, False


def clean_expired_revoked_tokens(db: Session | None = None) -> int:
    """Remove tokens revogados expirados do banco de dados."""
    session, close_needed = _get_db_session(db)
    if session is None:
        return 0
    try:
        from sqlalchemy import delete
        from src.domain.models import RevokedToken

        now = datetime.now(timezone.utc)
        result = session.execute(delete(RevokedToken).where(RevokedToken.expires_at < now))
        session.commit()
        return result.rowcount
    except Exception:
        session.rollback()
        return 0
    finally:
        if close_needed:
            session.close()


def revoke_token(token: str, db: Session | None = None) -> None:
    """Adiciona um token à lista de revogação em banco (ou memória se sem DB ativo)."""
    if not token or not isinstance(token, str) or not token.strip():
        return

    clean_tok = token.strip()
    session, close_needed = _get_db_session(db)

    jti = clean_tok
    expires_at = datetime.now(timezone.utc) + timedelta(
        days=settings.REFRESH_TOKEN_EXPIRE_DAYS or 1
    )
    try:
        unverified = jwt.decode(
            clean_tok, options={"verify_signature": False, "verify_exp": False}
        )
        if "jti" in unverified:
            jti = str(unverified["jti"])
        if "exp" in unverified and isinstance(unverified["exp"], (int, float)):
            expires_at = datetime.fromtimestamp(unverified["exp"], tz=timezone.utc)
    except Exception:
        pass

    if session is not None:
        try:
            from sqlalchemy import delete, select
            from src.domain.models import RevokedToken

            now = datetime.now(timezone.utc)
            session.execute(delete(RevokedToken).where(RevokedToken.expires_at < now))

            existing = session.execute(
                select(RevokedToken).where(RevokedToken.jti == jti)
            ).scalar_one_or_none()
            if not existing:
                revoked_entry = RevokedToken(jti=jti, expires_at=expires_at)
                session.add(revoked_entry)
                session.commit()
        except Exception:
            session.rollback()
        finally:
            if close_needed:
                session.close()
    else:
        # Quando session is None (fallback para testes sem DB)
        _revoked_tokens.add(clean_tok)
        _revoked_tokens.add(jti)


def is_token_revoked(token: str, db: Session | None = None) -> bool:
    """Verifica se um token consta na lista de revogação em banco ou em memória."""
    if not token or not isinstance(token, str):
        return True
    clean_tok = token.strip()
    if not clean_tok:
        return True

    session, close_needed = _get_db_session(db)
    if session is not None:
        jti = clean_tok
        try:
            unverified = jwt.decode(
                clean_tok, options={"verify_signature": False, "verify_exp": False}
            )
            if "jti" in unverified:
                jti = str(unverified["jti"])
        except Exception:
            pass

        try:
            from sqlalchemy import or_, select
            from src.domain.models import RevokedToken

            now = datetime.now(timezone.utc)
            stmt = select(RevokedToken).where(
                or_(RevokedToken.jti == jti, RevokedToken.jti == clean_tok),
                RevokedToken.expires_at >= now,
            )
            row = session.execute(stmt).scalar_one_or_none()
            if row is not None:
                return True
        except Exception:
            pass
        finally:
            if close_needed:
                session.close()

    # Fallback em memória (quando sem persistência DB ou tokens revogados em memória)
    if clean_tok in _revoked_tokens:
        return True

    jti = clean_tok
    try:
        unverified = jwt.decode(
            clean_tok, options={"verify_signature": False, "verify_exp": False}
        )
        if "jti" in unverified:
            jti = str(unverified["jti"])
            if jti in _revoked_tokens:
                return True
    except Exception:
        pass

    return False

    return False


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

    if hashed_password.startswith("$argon2"):
        try:
            return _argon2_hasher.verify(hashed_password, plain_password)
        except VerifyMismatchError:
            return False
        except Exception:
            # Fallback para hashes não padrão do argon2-cffi
            pass

    # Compatibilidade retroativa para hashes legados
    if hashed_password.startswith("$argon2id$v=19$m=65536,t=3,p=4$"):
        try:
            payload = hashed_password[len("$argon2id$v=19$m=65536,t=3,p=4$") :]
            if "$" in payload:
                salt_b64, stored_derived_b64 = payload.split("$", 1)
            else:
                salt_b64 = payload[:22]
                stored_derived_b64 = payload[22:]

            salt_padded = salt_b64 + "=" * (-len(salt_b64) % 4)
            salt = base64.b64decode(salt_padded)
            derived = hashlib.scrypt(
                plain_password.encode(), salt=salt, n=16384, r=8, p=1, dklen=32
            )
            derived_b64 = base64.b64encode(derived).decode().rstrip("=")
            return hmac.compare_digest(derived_b64, stored_derived_b64)
        except Exception:
            return False
    return False


def create_token(
    data: Dict[str, Any], expires_delta: timedelta, token_type: str = "access"
) -> str:
    """Cria um token JWT (access ou refresh) utilizando a biblioteca PyJWT com claim jti."""
    to_encode = data.copy()
    now = datetime.now(timezone.utc)
    expire = now + expires_delta
    to_encode.setdefault("jti", str(uuid.uuid4()))
    to_encode.update(
        {
            "exp": int(expire.timestamp()),
            "iat": int(now.timestamp()),
            "type": token_type,
        }
    )
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def create_access_token(data: Dict[str, Any], expires_delta: timedelta | None = None) -> str:
    """Cria um token de acesso de curta duração (padrão 15 min)."""
    delta = expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    return create_token(data, delta, token_type="access")


def create_refresh_token(data: Dict[str, Any], expires_delta: timedelta | None = None) -> str:
    """Cria um token de renovação de longa duração (padrão 24h)."""
    delta = expires_delta or timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    return create_token(data, delta, token_type="refresh")


def decode_token(token: str, db: Session | None = None) -> Dict[str, Any]:
    """Decodifica e valida um token JWT via PyJWT. Lança ValueError se inválido, revogado ou expirado."""
    if not token or not isinstance(token, str):
        raise ValueError("Token inválido.")

    try:
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[settings.ALGORITHM],
            options={"require": ["exp", "sub"]},
        )
    except jwt.ExpiredSignatureError as e:
        raise ValueError(f"Token expirado: {str(e)}") from e
    except jwt.PyJWTError as e:
        raise ValueError(f"Token inválido: {str(e)}") from e

    jti = payload.get("jti")
    if is_token_revoked(jti or token, db=db):
        raise ValueError("Token revogado.")

    return payload


def _get_fernet():
    from cryptography.fernet import Fernet

    key = base64.urlsafe_b64encode(hashlib.sha256(settings.SECRET_KEY.encode("utf-8")).digest())
    return Fernet(key)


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
