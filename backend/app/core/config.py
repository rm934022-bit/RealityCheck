from functools import lru_cache
import os
from pathlib import Path
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parents[3]


def is_vercel_runtime() -> bool:
    return bool(os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV"))


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env file."""

    app_env: str = "development"
    log_level: str = "INFO"

    data_dir: str = "data/dev"
    schema_mapping_path: str = "data/schema_mapping.json"
    sqlite_db_path: str = "data/realitycheck.db"
    faiss_index_path: str = "data/products.faiss"
    faiss_id_map_path: str = "data/products_faiss_ids.json"
    policy_faiss_index_path: str = "data/policies.faiss"
    policy_faiss_id_map_path: str = "data/policies_faiss_ids.json"

    embedding_backend: str = "auto"
    embedding_model_name: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_model_path: str = ""
    embedding_dimension: int = 384

    llm_adapter: str = "deterministic"
    llm_model_name: str = ""
    llm_model_path: str = ""
    llm_api_base_url: str = "http://localhost:11434/v1"
    llm_api_key: str = ""
    llm_max_new_tokens: int = 512
    llm_temperature: float = 0.0
    llm_input_cost_per_1k_usd: float = 0.0
    llm_output_cost_per_1k_usd: float = 0.0

    api_host: str = "127.0.0.1"
    api_port: int = 8000
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    def resolve_path(self, relative_or_abs: str) -> Path:
        p = Path(relative_or_abs)
        if p.is_absolute():
            return p
        if is_vercel_runtime() and relative_or_abs in {
            self.sqlite_db_path,
            self.faiss_index_path,
            self.faiss_id_map_path,
            self.policy_faiss_index_path,
            self.policy_faiss_id_map_path,
        }:
            return Path("/tmp/realitycheck") / p.name
        return ROOT_DIR / p

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
