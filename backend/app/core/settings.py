from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Any, List

from dotenv import load_dotenv
from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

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
    oauth_redirect_uri: str = Field(
        "http://127.0.0.1:5173/login/oauth/callback/google",
        validation_alias=AliasChoices("OAUTH_REDIRECT_URI", "oauth_redirect_uri"),
    )
    oauth_state_expire_minutes: int = Field(
        10,
        validation_alias=AliasChoices(
            "OAUTH_STATE_EXPIRE_MINUTES",
            "oauth_state_expire_minutes",
        ),
    )
    oauth_http_timeout_seconds: float = Field(
        10.0,
        validation_alias=AliasChoices(
            "OAUTH_HTTP_TIMEOUT_SECONDS",
            "oauth_http_timeout_seconds",
        ),
    )
    oauth_google_client_id: str | None = Field(
        None,
        validation_alias=AliasChoices(
            "OAUTH_GOOGLE_CLIENT_ID",
            "oauth_google_client_id",
        ),
    )
    oauth_google_client_secret: str | None = Field(
        None,
        validation_alias=AliasChoices(
            "OAUTH_GOOGLE_CLIENT_SECRET",
            "oauth_google_client_secret",
        ),
    )
    oauth_google_authorize_url: str = Field(
        "https://accounts.google.com/o/oauth2/v2/auth",
        validation_alias=AliasChoices(
            "OAUTH_GOOGLE_AUTHORIZE_URL",
            "oauth_google_authorize_url",
        ),
    )
    oauth_google_token_url: str = Field(
        "https://oauth2.googleapis.com/token",
        validation_alias=AliasChoices(
            "OAUTH_GOOGLE_TOKEN_URL",
            "oauth_google_token_url",
        ),
    )
    oauth_google_userinfo_url: str = Field(
        "https://openidconnect.googleapis.com/v1/userinfo",
        validation_alias=AliasChoices(
            "OAUTH_GOOGLE_USERINFO_URL",
            "oauth_google_userinfo_url",
        ),
    )
    oauth_google_scopes: str = Field(
        "openid email profile",
        validation_alias=AliasChoices(
            "OAUTH_GOOGLE_SCOPES",
            "oauth_google_scopes",
        ),
    )
    oauth_microsoft_client_id: str | None = Field(
        None,
        validation_alias=AliasChoices(
            "OAUTH_MICROSOFT_CLIENT_ID",
            "oauth_microsoft_client_id",
        ),
    )
    oauth_microsoft_client_secret: str | None = Field(
        None,
        validation_alias=AliasChoices(
            "OAUTH_MICROSOFT_CLIENT_SECRET",
            "oauth_microsoft_client_secret",
        ),
    )
    oauth_microsoft_authorize_url: str = Field(
        "https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
        validation_alias=AliasChoices(
            "OAUTH_MICROSOFT_AUTHORIZE_URL",
            "oauth_microsoft_authorize_url",
        ),
    )
    oauth_microsoft_token_url: str = Field(
        "https://login.microsoftonline.com/common/oauth2/v2.0/token",
        validation_alias=AliasChoices(
            "OAUTH_MICROSOFT_TOKEN_URL",
            "oauth_microsoft_token_url",
        ),
    )
    oauth_microsoft_userinfo_url: str = Field(
        "https://graph.microsoft.com/oidc/userinfo",
        validation_alias=AliasChoices(
            "OAUTH_MICROSOFT_USERINFO_URL",
            "oauth_microsoft_userinfo_url",
        ),
    )
    oauth_microsoft_scopes: str = Field(
        "openid email profile",
        validation_alias=AliasChoices(
            "OAUTH_MICROSOFT_SCOPES",
            "oauth_microsoft_scopes",
        ),
    )
    jwt_algorithm: str = "HS256"
    cors_allow_origins: Annotated[List[str], NoDecode] = Field(
        default_factory=lambda: ["*"],
        validation_alias=AliasChoices(
            "CORS_ALLOW_ORIGINS",
            "cors_allow_origins",
        ),
    )

    @field_validator("cors_allow_origins", mode="before")
    @classmethod
    def parse_cors_allow_origins(cls, value: Any) -> list[str] | Any:
        """Accept JSON or comma-separated origins from environment variables."""
        if not isinstance(value, str):
            return value

        stripped = value.strip()
        if not stripped:
            return []
        if stripped.startswith("["):
            parsed = json.loads(stripped)
            if not isinstance(parsed, list):
                raise ValueError("CORS_ALLOW_ORIGINS must be a list")
            return [str(origin).strip() for origin in parsed if str(origin).strip()]

        return [origin.strip() for origin in stripped.split(",") if origin.strip()]

    model_config = SettingsConfigDict(
        env_file=None,
        case_sensitive=False,
        extra="ignore",
    )


settings = Settings()  # pyright: ignore[reportCallIssue]
