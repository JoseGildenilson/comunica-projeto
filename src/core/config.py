"""Módulo de configurações centrais da aplicação."""

import os
from typing import List, Optional
from pydantic import BaseModel, Field

KNOWN_INSECURE_PLACEHOLDERS = {
    "super-secret-key-change-in-production-1234567890",
    "change-me",
    "changeme",
    "secret",
    "secretkey",
    "password",
    "12345678",
    "1234567890",
    "admin",
}


class Settings(BaseModel):
    """Configurações da aplicação."""

    PROJECT_NAME: str = "Gestão de Patrimônio e Suporte"
    ENVIRONMENT: str = "development"
    SECRET_KEY: str = "super-secret-key-change-in-production-1234567890"
    JWT_SECRET_KEY: str = ""
    ENCRYPTION_KEY: str = ""
    ENCRYPTION_KEY_PREVIOUS: Optional[str] = None
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 1
    DATABASE_URL: str = "postgresql://postgres@localhost:5432/comunica_patrimonio"
    RATE_LIMIT_MAX_ATTEMPTS: int = 10
    RATE_LIMIT_WINDOW_MINUTES: int = 15
    TRUSTED_PROXIES: List[str] = Field(default_factory=list)
    COOKIE_SECURE: bool = False

    def __init__(self, **data):
        env = data.get("ENVIRONMENT", os.getenv("ENVIRONMENT", os.getenv("ENV", "development")))
        secret_key = data.get(
            "SECRET_KEY",
            os.getenv("SECRET_KEY", "super-secret-key-change-in-production-1234567890"),
        )
        jwt_secret_key = data.get("JWT_SECRET_KEY", os.getenv("JWT_SECRET_KEY", ""))
        encryption_key = data.get("ENCRYPTION_KEY", os.getenv("ENCRYPTION_KEY", ""))
        enc_prev = data.get("ENCRYPTION_KEY_PREVIOUS", os.getenv("ENCRYPTION_KEY_PREVIOUS", None))
        db_url = data.get(
            "DATABASE_URL",
            os.getenv("DATABASE_URL", "postgresql://postgres@localhost:5432/comunica_patrimonio"),
        )

        acc_exp = data.get(
            "ACCESS_TOKEN_EXPIRE_MINUTES",
            int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "15")),
        )
        ref_exp = data.get(
            "REFRESH_TOKEN_EXPIRE_DAYS",
            int(os.getenv("REFRESH_TOKEN_EXPIRE_DAYS", "1")),
        )
        rl_max = data.get(
            "RATE_LIMIT_MAX_ATTEMPTS",
            int(os.getenv("RATE_LIMIT_MAX_ATTEMPTS", "10")),
        )
        rl_win = data.get(
            "RATE_LIMIT_WINDOW_MINUTES",
            int(os.getenv("RATE_LIMIT_WINDOW_MINUTES", "15")),
        )

        raw_proxies = data.get("TRUSTED_PROXIES")
        if raw_proxies is None:
            proxies_env = os.getenv("TRUSTED_PROXIES", "")
            trusted_proxies = [p.strip() for p in proxies_env.split(",") if p.strip()]
        elif isinstance(raw_proxies, str):
            trusted_proxies = [p.strip() for p in raw_proxies.split(",") if p.strip()]
        else:
            trusted_proxies = list(raw_proxies)

        raw_cookie_sec = data.get("COOKIE_SECURE")
        if raw_cookie_sec is None:
            sec_env = os.getenv("COOKIE_SECURE")
            if sec_env is not None:
                cookie_secure = sec_env.lower() in ("true", "1", "yes")
            else:
                cookie_secure = env.lower() == "production"
        else:
            cookie_secure = bool(raw_cookie_sec)

        # Fora de produção: fallback seguro se não especificado
        if not jwt_secret_key:
            jwt_secret_key = secret_key
        if not encryption_key and env.lower() != "production":
            encryption_key = secret_key

        merged_data = {
            "PROJECT_NAME": data.get("PROJECT_NAME", "Gestão de Patrimônio e Suporte"),
            "ENVIRONMENT": env,
            "SECRET_KEY": secret_key,
            "JWT_SECRET_KEY": jwt_secret_key,
            "ENCRYPTION_KEY": encryption_key,
            "ENCRYPTION_KEY_PREVIOUS": enc_prev,
            "ALGORITHM": data.get("ALGORITHM", "HS256"),
            "ACCESS_TOKEN_EXPIRE_MINUTES": acc_exp,
            "REFRESH_TOKEN_EXPIRE_DAYS": ref_exp,
            "DATABASE_URL": db_url,
            "RATE_LIMIT_MAX_ATTEMPTS": rl_max,
            "RATE_LIMIT_WINDOW_MINUTES": rl_win,
            "TRUSTED_PROXIES": trusted_proxies,
            "COOKIE_SECURE": cookie_secure,
        }

        super().__init__(**merged_data)

        if self.ENVIRONMENT.lower() == "production":
            # 1. SECRET_KEY obrigatória e sem placeholder
            if not self.SECRET_KEY or self.SECRET_KEY in KNOWN_INSECURE_PLACEHOLDERS:
                raise RuntimeError(
                    "A variável de ambiente SECRET_KEY deve ser configurada obrigatoriamente em ambiente de produção."
                )

            # 2. JWT_SECRET_KEY obrigatória, >= 32 chars e sem placeholder
            if (
                not self.JWT_SECRET_KEY
                or len(self.JWT_SECRET_KEY) < 32
                or self.JWT_SECRET_KEY.lower() in KNOWN_INSECURE_PLACEHOLDERS
            ):
                raise RuntimeError(
                    "A variável de ambiente JWT_SECRET_KEY deve ter no mínimo 32 caracteres e não pode utilizar valores conhecidos/inseguros em ambiente de produção."
                )

            # 3. ENCRYPTION_KEY obrigatória, >= 32 chars e sem placeholder
            if (
                not self.ENCRYPTION_KEY
                or len(self.ENCRYPTION_KEY) < 32
                or self.ENCRYPTION_KEY.lower() in KNOWN_INSECURE_PLACEHOLDERS
            ):
                raise RuntimeError(
                    "A variável de ambiente ENCRYPTION_KEY deve ter no mínimo 32 caracteres e não pode utilizar valores conhecidos/inseguros em ambiente de produção."
                )

            # 4. JWT_SECRET_KEY e ENCRYPTION_KEY devem ser distintas
            if self.JWT_SECRET_KEY == self.ENCRYPTION_KEY:
                raise RuntimeError(
                    "As chaves JWT_SECRET_KEY e ENCRYPTION_KEY devem ser obrigatoriamente distintas em ambiente de produção."
                )


settings = Settings()
