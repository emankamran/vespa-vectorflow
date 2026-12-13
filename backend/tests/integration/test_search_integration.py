"""Search integration tests against live Vespa with the real embedding model.

Seeds two contrasting documents, cleans up afterwards, and verifies all three
retrieval strategies, ranking parameters, filters and the compare endpoint.
"""

from __future__ import annotations

import time
import uuid

import pytest

from app.db.repositories.query_log import QueryLogRepository
from app.schemas.search import (
    CompareRequest,
    RankingParameters,
    SearchFilters,
    SearchRequest,
)
from app.services.embeddings import EmbeddingService
from app.services.search_service import SearchService
from app.services.vespa_client import VespaClient

pytestmark = pytest.mark.integration

VESPA_URL = "http://localhost:8080"

PENGUIN_ID = uuid.uuid4().hex
KUBERNETES_ID = uuid.uuid4().hex

PENGUIN_CONTENT = (
    "Emperor penguins huddle together for warmth in the harsh "
    "Antarctic winter while incubating their eggs."
)
KUBERNETES_CONTENT = (
    "Kubernetes node components include the kubelet, kube-proxy and "
    "the container runtime k8s-node-42."
)


@pytest.fixture()
async def seeded_search(tmp_path):
    vespa = VespaClient(base_url=VESPA_URL, timeout_s=30.0)
    embedder = EmbeddingService("sentence-transformers/all-MiniLM-L6-v2")
    now_ms = int(time.time() * 1000)

    for doc_id, title, content, category, tags in (
        (PENGUIN_ID, "penguin-facts", PENGUIN_CONTENT, "nature", ["penguin"]),
        (
            KUBERNETES_ID,
            "kubernetes-nodes",
            KUBERNETES_CONTENT,
            "cloud",
            ["kubernetes"],
        ),
    ):
        embedding = embedder.embed_document(title, content)
        await vespa.put_document(
            doc_id,
            {
                "title": title,
                "content": content,
                "category": category,
                "tags": tags,
                "doc_type": "txt",
                "source_filename": f"{title}.txt",
                "content_hash": uuid.uuid4().hex,
                "author": "",
                "url": "",
                "created_at": now_ms,
                "indexed_at": now_ms,
                "embedding_model": embedder.model_name,
                "metadata_json": "{}",
                "embedding": {
                    "type": "tensor<float>(x[384])",
                    "values": embedding,
                },
            },
        )

    from app.core.config import Settings
    from app.db.database import init_db

    db_path = str(tmp_path / "search.db")
    init_db(db_path)
    service = SearchService(
        vespa=vespa,
        embedder=embedder,
        query_log=QueryLogRepository(db_path),
        settings=Settings(sqlite_path=db_path),
    )
    # Allow the engine a moment to make the new docs searchable
    import asyncio

    for _ in range(20):
        response = await service.search(
            SearchRequest(query="penguins huddle", strategy="lexical", limit=5)
        )
        if any(r.id == PENGUIN_ID for r in response.results):
            break
        await asyncio.sleep(0.5)

    yield service

    for doc_id in (PENGUIN_ID, KUBERNETES_ID):
        try:
            await vespa.delete_document(doc_id)
        except Exception:
            pass
    await vespa.aclose()


async def test_lexical_finds_exact_terms_with_signals(seeded_search) -> None:
    # The query includes the seeded doc's unique token ("k8s-node-42") so the
    # tiny test document is retrievable even with the full techdocs-v1
    # corpus indexed: generic terms like "kubelet" are dominated by the
    # real corpus docs' BM25 (found live when Phase 5 seeded 559 docs).
    response = await seeded_search.search(
        SearchRequest(query="kubelet k8s-node-42", strategy="lexical")
    )
    ids = [r.id for r in response.results]
    assert KUBERNETES_ID in ids, f"lexical did not retrieve k8s doc: {ids}"
    hit = next(r for r in response.results if r.id == KUBERNETES_ID)
    assert "bm25(title)" in hit.signals and "bm25(content)" in hit.signals
    assert response.embedding_latency_ms == 0.0


async def test_vector_finds_semantic_match_where_lexical_fails(
    seeded_search,
) -> None:
    # A semantic query sharing NO tokens with the penguin content. (An earlier
    # version of this query used "flightless birds that live in cold places" —
    # the word "in" matched the content through weakAnd because Vespa does
    # not remove stopwords by default. A real lexical-vs-vector lesson.)
    query = "birds breeding colonies on ice"
    vector_response = await seeded_search.search(
        SearchRequest(query=query, strategy="vector", limit=5)
    )
    vector_ids = [r.id for r in vector_response.results]
    assert PENGUIN_ID in vector_ids, (
        f"vector search did not retrieve penguin doc: {vector_ids}"
    )
    # Vespa normalizes the feature name without the space (verified live).
    closeness = next(
        r.signals["closeness(field,embedding)"]
        for r in vector_response.results
        if r.id == PENGUIN_ID
    )
    assert 0.0 <= closeness <= 1.0

    # The same query with weakAnd lexical matching does not retrieve it.
    lexical_response = await seeded_search.search(
        SearchRequest(query=query, strategy="lexical", limit=5)
    )
    lexical_ids = [r.id for r in lexical_response.results]
    assert PENGUIN_ID not in lexical_ids


async def test_hybrid_parameter_weights_change_scores(seeded_search) -> None:
    request = SearchRequest(
        query="huddle warmth",
        strategy="hybrid",
        ranking_profile="hybrid_weighted",
        limit=5,
    )
    bm25_heavy = await seeded_search.search(
        request.model_copy(
            update={"parameters": RankingParameters(w_bm25=1.0, w_vec=0.0, tau=5.0)}
        )
    )
    vec_heavy = await seeded_search.search(
        request.model_copy(
            update={"parameters": RankingParameters(w_bm25=0.0, w_vec=1.0, tau=5.0)}
        )
    )
    assert bm25_heavy.results and vec_heavy.results
    penguin_bm25 = next(
        (r.score for r in bm25_heavy.results if r.id == PENGUIN_ID), None
    )
    penguin_vec = next(
        (r.score for r in vec_heavy.results if r.id == PENGUIN_ID), None
    )
    assert penguin_bm25 is not None and penguin_vec is not None
    # Same document, different fusion weights -> measurably different scores.
    assert abs(penguin_bm25 - penguin_vec) > 1e-6

    # Saturating calibration: a doc retrieved via the vector side with NO
    # query-term match (bm25 = 0) must contribute zero lexical signal —
    # 0 / (0 + tau) = 0 (regression test for the bm25cal bug found in live
    # smoke testing; the formula was replaced in Phase 5 after evaluation
    # exposed the decreasing form's noise-maximization failure).
    kubernetes_in_bm25_heavy = next(
        (r for r in bm25_heavy.results if r.id == KUBERNETES_ID), None
    )
    if kubernetes_in_bm25_heavy is not None:
        assert kubernetes_in_bm25_heavy.signals["bm25cal"] == 0.0
        assert kubernetes_in_bm25_heavy.score == 0.0


async def test_hybrid_reranked_profile_executes(seeded_search) -> None:
    response = await seeded_search.search(
        SearchRequest(
            query="penguins kubernetes",
            strategy="hybrid",
            ranking_profile="hybrid_reranked",
            limit=5,
            parameters=RankingParameters(tau=5.0, w_title_match=0.3),
        )
    )
    assert response.ranking_profile == "hybrid_reranked"
    assert response.results, "hybrid_reranked returned no results"
    first = response.results[0]
    assert "fieldMatch(title)" in first.signals


async def test_structured_filter_applies_to_all_strategies(
    seeded_search,
) -> None:
    filters = SearchFilters(category="cloud")
    for strategy in ("lexical", "vector", "hybrid"):
        response = await seeded_search.search(
            SearchRequest(
                query="kubernetes penguins",
                strategy=strategy,  # type: ignore[arg-type]
                limit=5,
                filters=filters,
            )
        )
        ids = [r.id for r in response.results]
        assert PENGUIN_ID not in ids, f"{strategy} ignored category filter"


async def test_compare_runs_all_strategies_with_overlap(seeded_search) -> None:
    response = await seeded_search.compare(
        CompareRequest(query="penguins", limit=10)
    )
    assert set(response.strategies) == {"lexical", "vector", "hybrid"}
    overlap = {o.document_id: o for o in response.overlap}
    assert PENGUIN_ID in overlap
    assert overlap[PENGUIN_ID].strategies == ["hybrid", "lexical", "vector"]
    assert overlap[PENGUIN_ID].positions["lexical"] == 1
