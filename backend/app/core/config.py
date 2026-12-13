"""Application configuration via environment variables (SEARCHLAB_ prefix)."""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All runtime configuration; overridable through SEARCHLAB_* env vars."""

    model_config = SettingsConfigDict(env_prefix="SEARCHLAB_", extra="ignore")

    app_name: str = "SearchLab"
    app_version: str = "0.1.0"

    # Vespa endpoints. Inside docker-compose the backend reaches Vespa on the
    # shared network (http://vespa:8080); for bare-metal dev, localhost.
    vespa_query_url: str = "http://localhost:8080"
    vespa_config_url: str = "http://localhost:19071"
    vespa_namespace: str = "searchlab"
    vespa_doc_type: str = "doc"
    vespa_timeout_s: float = 5.0

    # Query behaviour
    query_timeout_ms: int = 1500
    default_search_limit: int = 10

    # Ingestion limits (FR-01.4)
    max_upload_mb: int = 10
    documents_page_size: int = 50

    # Embeddings (loaded lazily from Phase 2 onward)
    embedding_model_name: str = "sentence-transformers/all-MiniLM-L6-v2"

    # SQLite metadata store (jobs, queries, judgments, experiments, benchmarks)
    sqlite_path: str = "data/searchlab.db"

    cors_origins: list[str] = ["http://localhost:5173"]


@lru_cache
def get_settings() -> Settings:
    """Cached settings accessor (override in tests via env + cache_clear)."""
    return Settings()
