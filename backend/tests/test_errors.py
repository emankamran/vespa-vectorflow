"""API error envelope tests."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.errors import VespaUnavailableError


def test_app_error_envelope(client: TestClient) -> None:
    @client.app.get("/api/v1/_test-vespa-error")
    async def _raise_vespa_error() -> dict[str, str]:
        raise VespaUnavailableError("Vespa is down", detail="connection refused")

    response = client.get("/api/v1/_test-vespa-error")
    assert response.status_code == 503
    body = response.json()
    assert body["error"]["code"] == "vespa_unavailable"
    assert body["error"]["message"] == "Vespa is down"
    assert body["error"]["detail"] == "connection refused"


def test_unhandled_error_is_sanitized(client: TestClient) -> None:
    @client.app.get("/api/v1/_boom")
    async def _boom() -> dict[str, str]:
        raise RuntimeError("secret internal detail")

    # raise_server_exceptions=False lets the generic handler run.
    with TestClient(client.app, raise_server_exceptions=False) as raw_client:
        response = raw_client.get("/api/v1/_boom")
    assert response.status_code == 500
    body = response.json()
    assert body["error"]["code"] == "internal_error"
    assert "secret internal detail" not in response.text


def test_request_validation_error_envelope(client: TestClient) -> None:
    from pydantic import BaseModel

    class _EchoBody(BaseModel):
        text: str

    @client.app.post("/api/v1/_test-echo")
    async def _echo(body: _EchoBody) -> dict[str, str]:
        return {"text": body.text}

    # FastAPI turns malformed JSON into a RequestValidationError (422).
    response = client.post("/api/v1/_test-echo", data="not json")
    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "validation_error"
