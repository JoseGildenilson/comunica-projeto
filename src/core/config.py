"""Módulo de configurações centrais da aplicação."""

import os
from typing import Optional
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


def _get_int_env(key: str, default: int) -> int:
    val = os.getenv(key)
    if val is not None:
        try:
            return int(val.strip())
        except (ValueError, TypeError):
            pass
    return default


def _get_bool_env(key: str, default: bool) -> bool:
    val = os.getenv(key)
    if val is not None:
        return val.strip().lower() in ("true", "1", "yes", "on")
    return default


def _get_set_env(key: str, default: str) -> set[str]:
    raw = os.getenv(key, default)
    return {item.strip() for item in raw.split(",") if item.strip()}


class Settings(BaseModel):
    """Configurações da aplicação."""

    PROJECT_NAME: str = "Gestão de Patrimônio e Suporte"
    ENVIRONMENT: str = Field(
        default_factory=lambda: os.getenv("ENVIRONMENT", os.getenv("ENV", "development"))
    )
    SECRET_KEY: str = Field(
        default_factory=lambda: os.getenv(
            "SECRET_KEY", "super-secret-key-change-in-production-1234567890"
        )
    )
    JWT_SECRET_KEY: str = Field(default_factory=lambda: os.getenv("JWT_SECRET_KEY", ""))
    ENCRYPTION_KEY: str = Field(default_factory=lambda: os.getenv("ENCRYPTION_KEY", ""))
    ENCRYPTION_KEY_PREVIOUS: Optional[str] = Field(
        default_factory=lambda: os.getenv("ENCRYPTION_KEY_PREVIOUS", None)
    )
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(
        default_factory=lambda: _get_int_env("ACCESS_TOKEN_EXPIRE_MINUTES", 15)
    )
    REFRESH_TOKEN_EXPIRE_DAYS: int = Field(
        default_factory=lambda: _get_int_env("REFRESH_TOKEN_EXPIRE_DAYS", 1)
    )
    DATABASE_URL: str = Field(
        default_factory=lambda: os.getenv(
            "DATABASE_URL", "postgresql://postgres@localhost:5432/comunica_patrimonio"
        )
    )
    RATE_LIMIT_MAX_ATTEMPTS: int = Field(
        default_factory=lambda: _get_int_env("RATE_LIMIT_MAX_ATTEMPTS", 10)
    )
    RATE_LIMIT_WINDOW_MINUTES: int = Field(
        default_factory=lambda: _get_int_env("RATE_LIMIT_WINDOW_MINUTES", 15)
    )
    COOKIE_SECURE: bool = Field(
        default_factory=lambda: _get_bool_env(
            "COOKIE_SECURE",
            os.getenv("ENVIRONMENT", os.getenv("ENV", "development")).lower() == "production",
        )
    )
    TRUSTED_PROXIES: set[str] = Field(
        default_factory=lambda: _get_set_env(
            "TRUSTED_PROXIES", "127.0.0.1,::1,localhost,testserver"
        )
    )

    def __init__(self, **data):
        if "TRUSTED_PROXIES" in data:
            raw_proxies = data["TRUSTED_PROXIES"]
            if isinstance(raw_proxies, str):
                data["TRUSTED_PROXIES"] = {p.strip() for p in raw_proxies.split(",") if p.strip()}
            else:
                data["TRUSTED_PROXIES"] = set(raw_proxies)

        super().__init__(**data)

        if "COOKIE_SECURE" not in data and "COOKIE_SECURE" not in os.environ:
            self.COOKIE_SECURE = self.ENVIRONMENT.lower() == "production"

        # Fora de produção: fallback seguro se não especificado
        if not self.JWT_SECRET_KEY:
            self.JWT_SECRET_KEY = self.SECRET_KEY
        if not self.ENCRYPTION_KEY and self.ENVIRONMENT.lower() != "production":
            self.ENCRYPTION_KEY = self.SECRET_KEY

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
