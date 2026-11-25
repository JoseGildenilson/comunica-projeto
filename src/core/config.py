"""Módulo de configurações centrais da aplicação."""

import os
from pydantic import BaseModel, Field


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
        super().__init__(**data)
        if "COOKIE_SECURE" not in data and "COOKIE_SECURE" not in os.environ:
            self.COOKIE_SECURE = self.ENVIRONMENT.lower() == "production"
        if self.ENVIRONMENT.lower() == "production":
            if (
                not self.SECRET_KEY
                or self.SECRET_KEY == "super-secret-key-change-in-production-1234567890"
            ):
                raise RuntimeError(
                    "A variável de ambiente SECRET_KEY deve ser configurada obrigatoriamente em ambiente de produção."
                )


settings = Settings()
