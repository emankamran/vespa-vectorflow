"""System status endpoint tests (Vespa faked via dependency override)."""

from __future__ import annotations

import httpx
from fastapi.testclient import TestClient

from app.api.deps import get_vespa
from app.services.vespa_client import VespaClient


class FakeVespaUp:
    async def is_reachable(self) -> bool:
        return True

    async def doc_count(self) -> int | None:
        return 123


class FakeVespaDown:
    async def is_reachable(self) -> bool:
        return False


def test_status_with_vespa_up(client: TestClient) -> None:
    client.app.dependency_overrides[get_vespa] = lambda: FakeVespaUp()
    response = client.get("/api/v1/system/status")
    assert response.status_code == 200
    body = response.json()
    assert body["backend"]["status"] == "up"
    assert body["vespa"]["status"] == "up"
    assert body["vespa"]["document_count"] == 123
    assert body["embedding_model"]["library_available"] in (True, False)
    assert body["timestamp"]


def test_status_with_vespa_down(client: TestClient) -> None:
    client.app.dependency_overrides[get_vespa] = lambda: FakeVespaDown()
    response = client.get("/api/v1/system/status")
    assert response.status_code == 200
    body = response.json()
    assert body["backend"]["status"] == "up"
    assert body["vespa"]["status"] == "down"
    assert body["vespa"]["document_count"] is None
    assert body["vespa"]["detail"]


async def test_vespa_client_doc_count_with_mock_transport() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"root": {"id": "toplevel", "fields": {"totalCount": 42}}}
        )

    vespa = VespaClient(
        base_url="http://fake", transport=httpx.MockTransport(handler)
    )
    try:
        assert await vespa.is_reachable() is True
        assert await vespa.doc_count() == 42
    finally:
        await vespa.aclose()


async def test_vespa_client_unreachable_raises() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    vespa = VespaClient(
        base_url="http://fake", transport=httpx.MockTransport(handler)
    )
    try:
        assert await vespa.is_reachable() is False
    finally:
        await vespa.aclose()
