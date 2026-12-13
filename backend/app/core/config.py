"""Application settings loaded from environment variables (never hard-code secrets)."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(BACKEND_ROOT / ".env", BACKEND_ROOT.parent / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "QuantEdge API"
    environment: str = Field(default="development")
    api_prefix: str = "/api/v1"

    database_url: str = "postgresql+psycopg://quantedge:quantedge_dev_password@localhost:5433/quantedge"

    jwt_secret: str = "dev-only-insecure-secret-change-me"
    jwt_algorithm: str = "HS256"
    jwt_expiry_minutes: int = 60 * 12
    cookie_name: str = "qe_session"
    cookie_secure: bool = False

    # Comma-separated in the environment (NoDecode: not parsed as JSON), e.g. "http://localhost:3000,https://app.example.com".
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:3000"]

    artifact_dir: Path = BACKEND_ROOT / "artifacts"

    # Market data
    alpha_vantage_api_key: str | None = None
    market_data_stale_after_hours: int = 36  # daily bars older than this (in trading time) are "stale"
    provider_max_retries: int = 3
    provider_backoff_seconds: float = 1.5

    # Rate limiting (per user / per IP, per minute) for expensive endpoints
    expensive_rate_limit_per_minute: int = 20

    @field_validator("database_url", mode="after")
    @classmethod
    def _psycopg_driver(cls, v: str) -> str:
        # Hosted Postgres (Render, Heroku, Supabase, ...) hands out postgres:// or postgresql:// URLs, which SQLAlchemy
        # would map to psycopg2. QuantEdge ships psycopg 3, so pin the driver explicitly.
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix):]
        return v

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, v: object) -> object:
        if isinstance(v, str):
            if v.strip().startswith("["):
                return json.loads(v)
            return [o.strip() for o in v.split(",") if o.strip()]
        return v

    def assert_safe_for_production(self) -> None:
        """Refuse to start in production with development defaults."""
        if not self.is_production:
            return
        if len(self.jwt_secret) < 32 or "dev-only" in self.jwt_secret or "change-me" in self.jwt_secret:
            raise RuntimeError("JWT_SECRET must be set to a random value of at least 32 characters in production")
        if not self.cookie_secure:
            raise RuntimeError("COOKIE_SECURE must be true in production")

    @property
    def is_production(self) -> bool:
        return self.environment.lower() == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
