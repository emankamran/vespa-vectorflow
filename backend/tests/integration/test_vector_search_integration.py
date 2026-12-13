"""End-to-end vector search integration test (live Vespa + real model).

Embed with all-MiniLM-L6-v2, feed with the tensor, retrieve with the
nearestNeighbor operator and vector_only profile (FR-02, FR-04).

Skips when sentence-transformers is not installed in the current environment
(the Docker backend image always has it).
"""

from __future__ import annotations

import asyncio
import time
import uuid

import pytest

from app.services.embeddings import EmbeddingService
from app.services.vespa_client import VespaClient

pytestmark = pytest.mark.integration


def _st_available() -> bool:
    try:
        import sentence_transformers  # noqa: F401
    except ImportError:
        return False
    return True


@pytest.mark.skipif(not _st_available(), reason="sentence-transformers not installed")
async def test_vector_search_roundtrip() -> None:
    vespa = VespaClient(base_url="http://localhost:8080", timeout_s=30.0)
    embedder = EmbeddingService("sentence-transformers/all-MiniLM-L6-v2")
    doc_id = uuid.uuid4().hex
    title = "Vector search overview"
    content = (
        "Dense vector retrieval uses embedding models to find documents by "
        "semantic similarity, complementing lexical BM25 keyword matching."
    )
    embedding = embedder.embed_document(title, content)
    assert len(embedding) == 384

    try:
        await vespa.put_document(
            doc_id,
            {
                "title": title,
                "content": content,
                "category": "testing",
                "tags": [],
                "doc_type": "txt",
                "source_filename": "vector_test.txt",
                "content_hash": uuid.uuid4().hex,
                "author": "",
                "url": "",
                "created_at": int(time.time() * 1000),
                "indexed_at": int(time.time() * 1000),
                "embedding_model": embedder.model_name,
                "metadata_json": "{}",
                "embedding": {
                    "type": "tensor<float>(x[384])",
                    "values": embedding,
                },
            },
        )

        query_vector = embedder.embed_query(
            "how does semantic similarity search work?"
        )
        data = await vespa.query(
            {
                "yql": (
                    "select * from doc where "
                    "{totalTargetHits: 10}nearestNeighbor(embedding, q)"
                ),
                "ranking.profile": "vector_only",
                "input.query(q)": query_vector,
                "hits": 10,
                "ranking.listFeatures": True,
            }
        )
        hits = data.get("root", {}).get("children") or []
        ids = [hit["id"].split("::", 1)[1] for hit in hits]
        assert doc_id in ids, f"document not retrieved by vector search: {ids}"
        # closeness in [0,1] present as a match feature / relevance
        hit = next(h for h in hits if h["id"].endswith(doc_id))
        assert 0.0 <= hit["relevance"] <= 1.0
    finally:
        await vespa.delete_document(doc_id)
        await vespa.aclose()
        await asyncio.sleep(0)  # keep lints happy about asyncio import usage
