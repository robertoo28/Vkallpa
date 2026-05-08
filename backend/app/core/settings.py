from __future__ import annotations

from pathlib import Path
from typing import List

from dotenv import load_dotenv
from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

_root_env = Path(__file__).resolve().parents[3] / ".env"
_backend_env = Path(__file__).resolve().parents[1] / ".env"
load_dotenv(_root_env)
load_dotenv(_backend_env)


class Settings(BaseSettings):
    mongo_uri: str = Field(
        "mongodb://localhost:27017",
        validation_alias=AliasChoices("MONGO_URI", "mongo_uri"),
    )
    mongo_db_name: str = Field(
        "vkallpa",
        validation_alias=AliasChoices("MONGO_DB_NAME", "mongo_db_name"),
    )
    mongo_root_username: str = Field(
        "vkallpa",
        validation_alias=AliasChoices("MONGO_ROOT_USERNAME", "mongo_root_username"),
    )
    mongo_root_password: str = Field(
        "vkallpa_dev",
        validation_alias=AliasChoices("MONGO_ROOT_PASSWORD", "mongo_root_password"),
    )
    bootstrap_admin_username: str = Field(
        "admin",
        validation_alias=AliasChoices(
            "BOOTSTRAP_ADMIN_USERNAME",
            "AUTH_USERNAME",
            "bootstrap_admin_username",
        ),
    )
    bootstrap_admin_password_hash: str = Field(
        "plain:admin",
        validation_alias=AliasChoices(
            "BOOTSTRAP_ADMIN_PASSWORD_HASH",
            "AUTH_PASSWORD_HASH",
            "bootstrap_admin_password_hash",
        ),
    )
    jwt_secret: str = Field(
        "change_me",
        validation_alias=AliasChoices("JWT_SECRET", "jwt_secret"),
    )
    jwt_expire_minutes: int = Field(
        60,
        validation_alias=AliasChoices("JWT_EXPIRE_MINUTES", "jwt_expire_minutes"),
    )
    jwt_refresh_expire_minutes: int = Field(
        10080,
        validation_alias=AliasChoices(
            "JWT_REFRESH_EXPIRE_MINUTES",
            "jwt_refresh_expire_minutes",
        ),
    )
    password_reset_expire_minutes: int = Field(
        30,
        validation_alias=AliasChoices(
            "PASSWORD_RESET_EXPIRE_MINUTES",
            "password_reset_expire_minutes",
        ),
    )
    smtp_enabled: bool = Field(
        False,
        validation_alias=AliasChoices("SMTP_ENABLED", "smtp_enabled"),
    )
    smtp_host: str = Field(
        "127.0.0.1",
        validation_alias=AliasChoices("SMTP_HOST", "smtp_host"),
    )
    smtp_port: int = Field(
        1025,
        validation_alias=AliasChoices("SMTP_PORT", "smtp_port"),
    )
    smtp_from_email: str = Field(
        "no-reply@vkallpa.local",
        validation_alias=AliasChoices("SMTP_FROM_EMAIL", "smtp_from_email"),
    )
    smtp_username: str | None = Field(
        None,
        validation_alias=AliasChoices("SMTP_USERNAME", "smtp_username"),
    )
    smtp_password: str | None = Field(
        None,
        validation_alias=AliasChoices("SMTP_PASSWORD", "smtp_password"),
    )
    smtp_starttls: bool = Field(
        False,
        validation_alias=AliasChoices("SMTP_STARTTLS", "smtp_starttls"),
    )
    smtp_timeout_seconds: float = Field(
        10.0,
        validation_alias=AliasChoices(
            "SMTP_TIMEOUT_SECONDS",
            "smtp_timeout_seconds",
        ),
    )
    frontend_base_url: str = Field(
        "http://127.0.0.1:5173",
        validation_alias=AliasChoices("FRONTEND_BASE_URL", "frontend_base_url"),
    )
    jwt_algorithm: str = "HS256"
    cors_allow_origins: List[str] = ["*"]

    model_config = SettingsConfigDict(
        env_file=None,
        case_sensitive=False,
        extra="ignore",
    )


settings = Settings()  # pyright: ignore[reportCallIssue]
