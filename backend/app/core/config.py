"""Typed application configuration using pydantic-settings."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BACKEND_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "AI Structural Quantity Intelligence"
    app_version: str = "2.5.0-enterprise"
    app_env: str = "development"
    api_prefix: str = "/api/v1"

    # PostgreSQL in production; automatic SQLite local fallback for immediate execution
    database_url: str = f"sqlite:///{(BACKEND_ROOT / 'data' / 'sqi_dev.db').as_posix()}"

    # Security & Auth
    jwt_secret_key: str = "sqi-local-dev-secret-change-in-production-0f91a2e7b5c4d8e3f6a1"
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 480

    # Storage & Uploads
    storage_root: str = str(BACKEND_ROOT / "data" / "vault")
    max_upload_mb: int = 100
    allowed_extensions: List[str] = [".dxf", ".pdf", ".ifc", ".png", ".jpg", ".jpeg", ".dwg"]

    # CORS
    cors_origins: str = "http://localhost:5174,http://localhost:5173,http://127.0.0.1:5174,http://127.0.0.1:5173"

    # Engineering Engine Metadata
    algorithm_version: str = "math-engine-2.0.0"
    dxf_parser_version: str = "dxf-engine-2.5.0"

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def storage_path(self) -> Path:
        path = Path(self.storage_root)
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    if settings.is_sqlite:
        # Ensure parent directory exists for SQLite file
        raw_path = settings.database_url.replace("sqlite:///", "", 1)
        if raw_path and raw_path != ":memory:":
            Path(raw_path).parent.mkdir(parents=True, exist_ok=True)
    settings.storage_path.mkdir(parents=True, exist_ok=True)
    return settings
