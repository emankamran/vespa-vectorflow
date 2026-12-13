"""SearchService unit tests with faked Vespa client and embedder."""

from __future__ import annotations

import pytest

from app.core.config import Settings
from app.core.errors import AppError
from app.db.database import init_db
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


class FakeVespa:
    """Returns a canned Vespa response and records request bodies."""

    def __init__(self) -> None:
        self.bodies: list[dict] = []

    @property
    def doc_type(self) -> str:
        return "doc"

    async def query(self, body: dict) -> dict:
        self.bodies.append(body)
        return {
            "root": {
                "fields": {"totalCount": 1},
                "children": [
                    {
                        "id": "id:searchlab:doc::doc1",
                        "relevance": 1.234,
                        "fields": {
                            "documentid": "id:searchlab:doc::doc1",
                            "title": "Result doc",
                            "snippet": "a <hi>match</hi> snippet",
                            "category": "ml",
                            "doc_type": "txt",
                            "source_filename": "r.txt",
                            "matchfeatures": {
                                "bm25(title)": 0.5,
                                "bm25(content)": 0.25,
                                "weird_tensor_feature": {"not": "a float"},
                            },
                        },
                    }
                ],
            }
        }


class FakeEmbedder(EmbeddingService):
    def __init__(self) -> None:
        super().__init__("fake-model")
        self.queries: list[str] = []

    def embed_query(self, text: str) -> list[float]:
        self.queries.append(text)
        return [0.02] * 384


@pytest.fixture()
def service(tmp_path) -> SearchService:
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    return SearchService(
        vespa=FakeVespa(),
        embedder=FakeEmbedder(),
        query_log=QueryLogRepository(db_path),
        settings=Settings(sqlite_path=db_path),
    )


def test_build_yql_lexical(service: SearchService) -> None:
    yql = service._build_yql("lexical", SearchFilters())
    assert yql == "select * from doc where userQuery()"


def test_build_yql_hybrid_with_filters(service: SearchService) -> None:
    yql = service._build_yql(
        "hybrid",
        SearchFilters(category="ml", doc_type="txt", tags=["a", "b"]),
    )
    assert yql.startswith(
        "select * from doc where ({totalTargetHits: 200}"
        "nearestNeighbor(embedding, q) or userQuery())"
    )
    assert 'category matches "ml"' in yql
    assert 'doc_type matches "txt"' in yql
    assert 'tags contains "a"' in yql
    assert 'tags contains "b"' in yql
    assert yql.count(" and ") == 4


def test_profile_strategy_compatibility(service: SearchService) -> None:
    with pytest.raises(AppError) as exc:
        service._resolve_profile("lexical", "vector_only")
    assert exc.value.status_code == 422
    assert service._resolve_profile("hybrid", None) == "hybrid_weighted"
    assert service._resolve_profile("lexical", "bm25_only") == "bm25_only"


def test_parameter_validation(service: SearchService) -> None:
    # parameters supported by the profile
    used = service._resolve_parameters(
        "hybrid_weighted",
        RankingParameters(w_bm25=1.0, w_vec=0.0, tau=3.0),
    )
    assert used == {"w_bm25": 1.0, "w_vec": 0.0, "tau": 3.0}
    # defaults when nothing supplied
    used = service._resolve_parameters("hybrid_weighted", RankingParameters())
    # tau default 8.92: median measured BM25 sum on techdocs-v1.
    assert used == {"w_bm25": 0.5, "w_vec": 0.5, "tau": 8.92}
    # unsupported parameter for this profile → 422, never silently ignored
    with pytest.raises(AppError) as exc:
        service._resolve_parameters(
            "bm25_only", RankingParameters(w_bm25=0.9)
        )
    assert exc.value.status_code == 422


async def test_search_maps_hits_and_signals(service: SearchService) -> None:
    response = await service.search(
        SearchRequest(query="consensus protocol", strategy="lexical")
    )
    assert response.ranking_profile == "bm25_only"
    assert response.total_results == 1
    item = response.results[0]
    assert item.id == "doc1"
    assert item.title == "Result doc"
    assert item.score == 1.234
    assert item.signals["bm25(title)"] == 0.5
    assert "weird_tensor_feature" not in item.signals  # non-float dropped
    assert response.embedding_latency_ms == 0.0  # lexical: no embedding
    assert response.latency_ms >= response.vespa_query_latency_ms >= 0
    # request body shape sent to Vespa
    fake: FakeVespa = service._vespa  # type: ignore[assignment]
    body = fake.bodies[0]
    assert body["ranking.listFeatures"] == "true"
    assert body["type"] == "weakAnd"
    assert body["summary"] == "search"
    assert "input.query(q)" not in body


async def test_search_vector_embeds_query(service: SearchService) -> None:
    response = await service.search(
        SearchRequest(query="semantic search", strategy="vector")
    )
    embedder: FakeEmbedder = service._embedder  # type: ignore[assignment]
    assert embedder.queries == ["semantic search"]
    assert response.embedding_latency_ms >= 0
    fake: FakeVespa = service._vespa  # type: ignore[assignment]
    assert "input.query(q)" in fake.bodies[0]
    assert "type" not in fake.bodies[0]  # no userQuery() side


async def test_search_passes_parameters_to_vespa(
    service: SearchService,
) -> None:
    await service.search(
        SearchRequest(
            query="hybrid query",
            strategy="hybrid",
            ranking_profile="hybrid_weighted",
            parameters=RankingParameters(w_bm25=0.8, w_vec=0.2, tau=7.5),
        )
    )
    fake: FakeVespa = service._vespa  # type: ignore[assignment]
    body = fake.bodies[-1]
    assert body["ranking.features.query(w_bm25)"] == "0.8"
    assert body["ranking.features.query(w_vec)"] == "0.2"
    assert body["ranking.features.query(tau)"] == "7.5"


async def test_compare_overlap(service: SearchService) -> None:
    """Overlap logic: faked Vespa returns the same doc for all strategies
    (only the child id differs per call count)."""
    fake: FakeVespa = service._vespa  # type: ignore[assignment]

    # Custom fake: docA for lexical, docB for vector, docA for hybrid
    def _hit(doc_id: str, title: str, relevance: float) -> dict:
        return {
            "id": f"id:searchlab:doc::{doc_id}",
            "relevance": relevance,
            "fields": {
                "documentid": f"id:searchlab:doc::{doc_id}",
                "title": title,
                "matchfeatures": {},
            },
        }

    responses = [
        {"root": {"fields": {"totalCount": 1},
                  "children": [_hit("docA", "A", 1.0)]}},
        {"root": {"fields": {"totalCount": 1},
                  "children": [_hit("docB", "B", 0.9)]}},
        {"root": {"fields": {"totalCount": 1},
                  "children": [_hit("docA", "A", 1.1)]}},
    ]

    async def fake_query(body: dict) -> dict:
        fake.bodies.append(body)
        return responses[len(fake.bodies) - 1]

    fake.query = fake_query  # type: ignore[method-assign]

    response = await service.compare(
        CompareRequest(query="overlap test", limit=10)
    )
    assert set(response.strategies) == {"lexical", "vector", "hybrid"}
    overlap_ids = {o.document_id: o for o in response.overlap}
    assert overlap_ids["docA"].strategies == ["hybrid", "lexical"]
    assert overlap_ids["docA"].positions == {"lexical": 1, "hybrid": 1}
    assert overlap_ids["docA"].unique_to is None
    assert overlap_ids["docB"].unique_to == "vector"
    # multi-strategy entries sort first
    assert response.overlap[0].document_id == "docA"
    assert response.embedding_latency_ms >= 0


async def test_query_logged(service: SearchService) -> None:
    await service.search(SearchRequest(query="logged", strategy="lexical"))
    await service.compare(CompareRequest(query="logged compare", limit=5))
    # 1 (search) + 3 (compare strategies)
    assert service._query_log.count() == 4  # type: ignore[attr-defined]
