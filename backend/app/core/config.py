"""Application settings, loaded from environment variables (see .env.example)."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_JWT_SECRET = "change-me-in-env"  # noqa: S105 - placeholder, rejected in production


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", env_ignore_empty=True
    )

    app_env: Literal["development", "test", "production"] = "development"
    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/taskflow"
    test_database_url: str | None = None
    public_app_url: str = "http://localhost:5173"

    jwt_secret: SecretStr = SecretStr(DEFAULT_JWT_SECRET)
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = Field(default=30, ge=1, le=24 * 60)
    cors_origins: list[str] = ["http://localhost:5173"]
    auth_rate_limit_per_minute: int = Field(default=10, ge=1, le=1000)
    # Proxies in front of the API that append to X-Forwarded-For (see app/core/client_ip.py).
    # 0 ignores the header. Set it only to the number of proxies the deployment really has.
    trusted_proxy_hops: int = Field(default=0, ge=0, le=5)
    api_rate_limit_per_minute: int = Field(default=600, ge=1)
    invitation_ttl_hours: int = Field(default=72, ge=1)
    password_reset_ttl_minutes: int = Field(default=30, ge=5)

    # Feature flags
    ai_enabled: bool = True
    ai_provider: Literal["mock", "anthropic"] = "mock"
    anthropic_api_key: SecretStr | None = None
    anthropic_model: str = "claude-opus-5-5"
    anthropic_max_tokens: int = Field(default=4000, ge=256, le=16000)
    ai_per_minute: int = Field(default=10, ge=1)
    ai_max_brief_chars: int = Field(default=4000, ge=50, le=20000)

    email_enabled: bool = False
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_from: str = "TaskFlow <no-reply@example.com>"

    # Background reminders (in-process scheduler; 0 disables it, `taskflow reminders` runs once)
    reminder_interval_seconds: int = Field(default=0, ge=0)
    reminder_window_hours: int = Field(default=24, ge=1, le=168)

    max_attachment_mb: int = Field(default=25, ge=1, le=1024)
    max_import_rows: int = Field(default=2000, ge=1)
    demo_password: SecretStr | None = None
    log_level: str = "INFO"

    @field_validator("database_url", "test_database_url")
    @classmethod
    def _psycopg_driver(cls, url: str | None) -> str | None:
        if url is None:
            return None
        for prefix in ("postgres://", "postgresql://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url[len(prefix) :]
        return url

    @model_validator(mode="after")
    def _production_guard(self) -> "Settings":
        if self.app_env == "production":
            value = self.jwt_secret.get_secret_value()
            if value == DEFAULT_JWT_SECRET or len(value) < 32:
                raise ValueError("JWT_SECRET must be a random value of at least 32 characters")
            if "*" in self.cors_origins:
                raise ValueError("CORS_ORIGINS must list explicit origins in production")
        if self.email_enabled and not self.smtp_host:
            raise ValueError("EMAIL_ENABLED needs SMTP_HOST")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
