"""Settings loading tests."""

from __future__ import annotations

from app.core.config import Settings, get_settings


def test_default_settings() -> None:
    settings = Settings()
    assert settings.app_name == "SearchLab"
    assert settings.vespa_doc_type == "doc"
    assert settings.vespa_query_url == "http://localhost:8080"
    assert settings.embedding_model_name == "sentence-transformers/all-MiniLM-L6-v2"
    assert settings.default_search_limit > 0


def test_env_prefix_override(monkeypatch) -> None:
    monkeypatch.setenv("SEARCHLAB_VESPA_QUERY_URL", "http://vespa:8080")
    monkeypatch.setenv("SEARCHLAB_SQLITE_PATH", "custom/db.sqlite")
    monkeypatch.setenv("SEARCHLAB_DEFAULT_SEARCH_LIMIT", "25")
    settings = Settings()
    assert settings.vespa_query_url == "http://vespa:8080"
    assert settings.sqlite_path == "custom/db.sqlite"
    assert settings.default_search_limit == 25


def test_get_settings_is_cached() -> None:
    get_settings.cache_clear()
    first = get_settings()
    second = get_settings()
    assert first is second
    get_settings.cache_clear()
