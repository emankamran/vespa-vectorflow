"""Integration tests against a LIVE Vespa instance.

Prerequisites (from the repo root):
    docker compose up -d vespa
    python scripts/deploy_vespa.py

Run:
    cd backend
    .venv/Scripts/python -m pytest -m integration
    (SEARCHLAB_VESPA_QUERY_URL defaults to http://localhost:8080)

No mocking here (SRS §10.2) — every test exercises the real engine.
"""

from __future__ import annotations

import uuid

import httpx
import pytest

from app.services.vespa_client import VespaClient

pytestmark = pytest.mark.integration

VESPA_URL = "http://localhost:8080"


@pytest.fixture()
def vespa() -> VespaClient:
    return VespaClient(base_url=VESPA_URL, timeout_s=15.0)


@pytest.fixture()
async def cleanup(vespa: VespaClient):
    """Async fixture so teardown can await deletes inside the running loop."""
    created: list[str] = []

    async def track(doc_id: str) -> None:
        created.append(doc_id)

    yield track
    for doc_id in created:
        try:
            await vespa.delete_document(doc_id)
        except Exception:
            pass


def _base_fields(content: str, **overrides: object) -> dict:
    fields: dict = {
        "title": "integration test doc",
        "content": content,
        "category": "testing",
        "tags": ["integration"],
        "doc_type": "txt",
        "source_filename": "integration.txt",
        "content_hash": uuid.uuid4().hex,
        "author": "",
        "url": "",
        "created_at": 1796566000000,
        "indexed_at": 1796566000000,
        "embedding_model": "test",
        "metadata_json": "{}",
    }
    fields.update(overrides)
    return fields


async def test_vespa_is_reachable(vespa: VespaClient) -> None:
    assert await vespa.is_reachable() is True


async def test_feed_get_delete_lifecycle(vespa: VespaClient, cleanup) -> None:
    doc_id = uuid.uuid4().hex
    await cleanup(doc_id)
    fields = _base_fields("lifecycle test content")
    await vespa.put_document(doc_id, fields)

    fetched = await vespa.get_document(doc_id)
    assert fetched is not None
    assert fetched["title"] == "integration test doc"
    assert fetched["content"] == "lifecycle test content"

    # Visibility in queries (eventual consistency is near-instant locally,
    # but give the engine a bounded moment).
    import asyncio

    for _ in range(20):
        found = await vespa.find_by_content_hash(fields["content_hash"])
        if found == doc_id:
            break
        await asyncio.sleep(0.5)
    assert found == doc_id

    assert await vespa.delete_document(doc_id) is True
    assert await vespa.get_document(doc_id) is None
    # Vespa's Document V3 DELETE is idempotent (200 for missing ids too —
    # verified live); the service layer adds explicit existence checks for
    # correct 404 API semantics.
    assert await vespa.delete_document(doc_id) is True


async def test_tensor_field_roundtrip(vespa: VespaClient, cleanup) -> None:
    """The embedding tensor must be accepted in the explicit typed form."""
    doc_id = uuid.uuid4().hex
    await cleanup(doc_id)
    fields = _base_fields(
        "tensor roundtrip",
        embedding={
            "type": "tensor<float>(x[384])",
            "values": [0.01] * 384,
        },
    )
    await vespa.put_document(doc_id, fields)
    fetched = await vespa.get_document(doc_id)
    assert fetched is not None
    embedding = fetched["embedding"]
    assert embedding["type"] == "tensor<float>(x[384])"
    assert len(embedding["values"]) == 384


async def test_category_filter_query(vespa: VespaClient, cleanup) -> None:
    doc_ml = uuid.uuid4().hex
    doc_net = uuid.uuid4().hex
    await cleanup(doc_ml)
    await cleanup(doc_net)
    await vespa.put_document(
        doc_ml, _base_fields("machine learning doc", category="ml")
    )
    await vespa.put_document(
        doc_net, _base_fields("networking doc", category="networking")
    )
    import asyncio

    for _ in range(20):
        data = await vespa.query(
            {
                "yql": 'select * from doc where category matches "ml"',
                "summary": "short",
                "hits": 10,
            }
        )
        ids = [
            child.get("fields", {}).get("documentid", "").split("::", 1)[-1]
            for child in data.get("root", {}).get("children") or []
        ]
        if doc_ml in ids:
            break
        await asyncio.sleep(0.5)
    assert doc_ml in ids
    assert doc_net not in ids


async def test_stats_via_service(vespa: VespaClient, cleanup, tmp_path) -> None:
    """DocumentService.stats against live Vespa (grouping + job stats)."""
    from app.core.config import Settings
    from app.db.database import init_db
    from app.db.repositories.jobs import JobRepository
    from app.services.document_service import DocumentService

    doc = uuid.uuid4().hex
    await cleanup(doc)
    await vespa.put_document(
        doc, _base_fields("grouping test doc", category="stats-test-cat")
    )
    db_path = str(tmp_path / "stats.db")
    init_db(db_path)
    service = DocumentService(
        vespa=vespa,
        # Embedder unused for stats; placeholder instance is fine.
        embedder=None,  # type: ignore[arg-type]
        jobs=JobRepository(db_path),
        settings=Settings(sqlite_path=db_path),
    )
    stats = await service.stats()
    assert stats["total_documents"] is not None and stats["total_documents"] >= 1
    entry = next(
        (c for c in stats["categories"] if c["category"] == "stats-test-cat"),
        None,
    )
    assert entry is not None, f"stats-test-cat missing from: {stats['categories']}"
    assert entry["count"] >= 1
    assert stats["jobs"]["indexed"] == 0
