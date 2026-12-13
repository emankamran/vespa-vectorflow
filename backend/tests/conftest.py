"""Shared pytest fixtures."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path, monkeypatch) -> Iterator[TestClient]:
    """App + TestClient with the SQLite store redirected to a temp directory."""
    monkeypatch.setenv("SEARCHLAB_SQLITE_PATH", str(tmp_path / "test.db"))
    from app.core.config import get_settings

    get_settings.cache_clear()
    import app.main as main_module

    main_module.app = main_module.create_app()
    # raise_server_exceptions=False lets the generic 500 handler be exercised.
    with TestClient(
        main_module.app, raise_server_exceptions=False
    ) as test_client:
        yield test_client
    get_settings.cache_clear()
