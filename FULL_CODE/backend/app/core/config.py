"""Application settings and safe filesystem path resolution."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# FULL_CODE/ directory (backend/app/core/config.py -> parents[3] == FULL_CODE)
FULL_CODE_DIR: Path = Path(__file__).resolve().parents[3]
REPO_ROOT_DIR: Path = FULL_CODE_DIR.parent

VALID_STOCK_STATUSES: tuple[str, ...] = ("in_stock", "low_stock", "out_of_stock")
VALID_FINAL_ACTIONS: tuple[str, ...] = ("answer", "clarify", "refuse")
MAX_CITED_PRODUCTS: int = 10
MAX_EVALUATOR_COUNT: int = 1_000_000_000
MAX_REQUEST_BODY_BYTES: int = 1_048_576


def resolve_safe_path(raw_path: str | Path, base_dir: Path = FULL_CODE_DIR) -> Path:
    """Resolve a path safely without null bytes; relative paths anchor to base_dir."""
    path_str = str(raw_path)
    if "\x00" in path_str:
        raise ValueError("Path must not contain null bytes.")
    candidate = Path(path_str)
    if not candidate.is_absolute():
        candidate = base_dir / candidate
    return candidate.resolve()


class Settings(BaseSettings):
    """Validated runtime settings for RealityCheck 2.0."""

    model_config = SettingsConfigDict(
        env_prefix="REALITYCHECK_",
        env_file=str(FULL_CODE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "RealityCheck"
    team_name: str = "Team Infinity Matrix"
    app_version: str = "2.0.0"
    env: str = "production"

    data_dir: Path = Field(default=FULL_CODE_DIR / "data")
    db_path: Path = Field(default=FULL_CODE_DIR / "storage" / "realitycheck.db")
    persistent_dir: Path | None = None
    conversations_db_path: Path = Field(default=FULL_CODE_DIR / "storage" / "conversations.db")
    feedback_db_path: Path = Field(default=FULL_CODE_DIR / "storage" / "feedback.db")
    indexes_dir: Path = Field(default=FULL_CODE_DIR / "storage" / "indexes")
    sandbox_dir: Path = Field(default=FULL_CODE_DIR / "storage" / "sandbox")
    sandbox_db_path: Path = Field(default=FULL_CODE_DIR / "storage" / "sandbox" / "sandbox_catalogue.db")
    sandbox_conversations_db_path: Path = Field(
        default=FULL_CODE_DIR / "storage" / "sandbox" / "conversations.db"
    )
    sandbox_indexes_dir: Path = Field(default=FULL_CODE_DIR / "storage" / "sandbox" / "indexes")
    sandbox_admin_db_path: Path = Field(default=FULL_CODE_DIR / "storage" / "sandbox" / "admin_state.db")
    admin_credentials_path: Path = Field(
        default=FULL_CODE_DIR / "storage" / "sandbox" / ".admin_credentials.json"
    )
    admin_username: str = "admin"
    admin_password_hash: str | None = None
    admin_password: str | None = None
    admin_session_secret: str | None = None
    admin_session_ttl_hours: int = Field(default=8, ge=1, le=72)
    models_dir: Path = Field(default=FULL_CODE_DIR / "models")
    reports_dir: Path = Field(default=FULL_CODE_DIR / "evaluation" / "reports")
    embedding_model_name: str = "all-MiniLM-L6-v2"
    enable_optional_llm: bool = False

    api_prefix: str = "/api/v1"
    default_page_size: int = Field(default=20, ge=1, le=100)
    max_page_size: int = Field(default=100, ge=1, le=500)
    cors_allowed_origins: list[str] = Field(
        default_factory=lambda: [
            "http://127.0.0.1:8000",
            "http://localhost:8000",
            "http://127.0.0.1:5173",
            "http://localhost:5173",
        ]
    )

    @field_validator(
        "data_dir",
        "db_path",
        "persistent_dir",
        "conversations_db_path",
        "feedback_db_path",
        "indexes_dir",
        "sandbox_dir",
        "sandbox_db_path",
        "sandbox_conversations_db_path",
        "sandbox_indexes_dir",
        "sandbox_admin_db_path",
        "admin_credentials_path",
        "models_dir",
        "reports_dir",
        mode="before",
    )
    @classmethod
    def _normalize_paths(cls, value: str | Path | None) -> Path | None:
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        return resolve_safe_path(value, base_dir=FULL_CODE_DIR)

    @model_validator(mode="after")
    def _apply_persistent_and_railway_defaults(self) -> Settings:
        if self.persistent_dir is not None:
            pdir = self.persistent_dir
            if "conversations_db_path" not in self.model_fields_set:
                self.conversations_db_path = pdir / "conversations.db"
            if "feedback_db_path" not in self.model_fields_set:
                self.feedback_db_path = pdir / "feedback.db"
            if "sandbox_dir" not in self.model_fields_set:
                self.sandbox_dir = pdir / "sandbox"
            sdir = self.sandbox_dir
            if "sandbox_db_path" not in self.model_fields_set:
                self.sandbox_db_path = sdir / "sandbox_catalogue.db"
            if "sandbox_conversations_db_path" not in self.model_fields_set:
                self.sandbox_conversations_db_path = sdir / "conversations.db"
            if "sandbox_indexes_dir" not in self.model_fields_set:
                self.sandbox_indexes_dir = sdir / "indexes"
            if "sandbox_admin_db_path" not in self.model_fields_set:
                self.sandbox_admin_db_path = sdir / "admin_state.db"
            if "admin_credentials_path" not in self.model_fields_set:
                self.admin_credentials_path = sdir / ".admin_credentials.json"

        for env_key in ("RAILWAY_PUBLIC_DOMAIN", "PUBLIC_ORIGIN", "RAILWAY_STATIC_URL"):
            raw = (os.environ.get(env_key) or "").strip().rstrip("/")
            if not raw:
                continue
            origin = raw if raw.startswith(("http://", "https://")) else f"https://{raw}"
            if origin not in self.cors_allowed_origins:
                self.cors_allowed_origins.append(origin)
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
