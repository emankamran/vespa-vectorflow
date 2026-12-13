"""HTTP client for Vespa — the single gateway to the search engine.

Two Vespa HTTP APIs on the container endpoint (plain HTTP in the local
compose network):
  - Query API:   POST /search/
  - Document V3: /document/v1/{namespace}/{doc_type}/docid/{id}

Document V3 operations (put/get/delete) are used by ingestion (Phase 2).
"""

from __future__ import annotations

import json
from typing import Any

import httpx

from app.core.errors import VespaUnavailableError


def document_id_from_vespa_id(vespa_id: str) -> str | None:
    """'id:namespace:doc::docid' -> 'docid' (None if malformed)."""
    try:
        return vespa_id.split("::", 1)[1]
    except IndexError:
        return None


class VespaClient:
    """Thin async wrapper over the Vespa Query and Document APIs."""

    def __init__(
        self,
        base_url: str,
        namespace: str = "searchlab",
        doc_type: str = "doc",
        timeout_s: float = 5.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        # `transport` allows unit tests to fake the Vespa HTTP endpoint.
        self._base_url = base_url.rstrip("/")
        self._namespace = namespace
        self._doc_type = doc_type
        self._client = httpx.AsyncClient(timeout=timeout_s, transport=transport)

    @property
    def doc_type(self) -> str:
        return self._doc_type

    async def aclose(self) -> None:
        await self._client.aclose()

    def _document_url(self, doc_id: str) -> str:
        return (
            f"{self._base_url}/document/v1/{self._namespace}/"
            f"{self._doc_type}/docid/{doc_id}"
        )

    async def query(self, body: dict[str, Any]) -> dict[str, Any]:
        """Execute a Vespa query. Raises VespaUnavailableError on transport errors.

        Note: Vespa 4xx responses (e.g. invalid YQL) are currently surfaced as
        VespaUnavailableError; Phase 2 splits transport failures from query
        errors so bad requests map to 4xx, not 503.
        """
        try:
            response = await self._client.post(f"{self._base_url}/search/", json=body)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise VespaUnavailableError(
                "Vespa query failed", detail=str(exc)
            ) from exc
        data: dict[str, Any] = response.json()
        return data

    async def is_reachable(self) -> bool:
        """True if the Vespa Query API answers a schema-independent query."""
        try:
            # `sources *` avoids depending on the doc schema being deployed,
            # so this doubles as a connectivity check before first deploy.
            await self.query({"yql": "select * from sources * where true", "hits": 0})
        except VespaUnavailableError:
            return False
        return True

    async def doc_count(self) -> int | None:
        """Number of indexed documents, or None if Vespa doesn't report it.

        Verified against Vespa 8.797.12: `hits: 0` reports the count at
        `root.fields.totalCount`.
        """
        data = await self.query(
            {"yql": f"select * from {self._doc_type} where true", "hits": 0}
        )
        root = data.get("root", {})
        fields = root.get("fields")
        if isinstance(fields, dict):
            count = fields.get("totalCount")
            if isinstance(count, int):
                return count
        return None

    # ------------------------------------------------------- Document V3

    async def put_document(self, doc_id: str, fields: dict[str, Any]) -> None:
        """Create or replace a document by id.

        Uses POST: verified live on 8.797.12 — PUT parses the body as
        update-style per-field operations ("Expected start of JSON object"),
        while POST creates/upserts with the {"fields": {...}} body.
        """
        try:
            response = await self._client.post(
                self._document_url(doc_id), json={"fields": fields}
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise VespaUnavailableError(
                "Vespa document put failed", detail=str(exc)
            ) from exc

    async def get_document(self, doc_id: str) -> dict[str, Any] | None:
        """Fetch document fields, or None when the document does not exist."""
        try:
            response = await self._client.get(self._document_url(doc_id))
        except httpx.HTTPError as exc:
            raise VespaUnavailableError(
                "Vespa document get failed", detail=str(exc)
            ) from exc
        if response.status_code == 404:
            return None
        response.raise_for_status()
        data: dict[str, Any] = response.json()
        return data.get("fields")

    async def delete_document(self, doc_id: str) -> bool:
        """Delete a document; returns False when it did not exist."""
        try:
            response = await self._client.delete(self._document_url(doc_id))
        except httpx.HTTPError as exc:
            raise VespaUnavailableError(
                "Vespa document delete failed", detail=str(exc)
            ) from exc
        if response.status_code == 404:
            return False
        response.raise_for_status()
        return True

    async def find_by_content_hash(self, content_hash: str) -> str | None:
        """Doc id of the first document with this content hash, or None.

        Note: string-attribute equality in current YQL is `matches`, not `=`
        (verified live on 8.797.12 — `=` is reserved for numeric items).
        """
        yql = (
            f"select * from {self._doc_type} where "
            f"content_hash matches {json.dumps(content_hash)}"
        )
        data = await self.query({"yql": yql, "hits": 1})
        root = data.get("root", {})
        children = root.get("children") or []
        if not children:
            return None
        return document_id_from_vespa_id(children[0].get("id", ""))
