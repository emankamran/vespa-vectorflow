"""Evaluation service tests: fake retrieval, real repositories, real metrics.

Scenario (hand-computed):
  queries:   q1 "alpha", q2 "beta" (dataset version test-v1)
  judgments: q1 {docA:3, docB:0, docC:2};  q2 {docD:1}
  fake retrieval (limit=3, k=3):
    q1 -> [docA, docB, docC]
    q2 -> [docD, docX]        (docX unjudged)

  q1: P@3=2/3, R@3=1.0, MRR=1.0,
      NDCG@3 = (7 + 0 + 1.5) / (7 + 3/log2(3)) = 8.5/8.8927893 = 0.9558...
      MAP@3 = (1 + 2/3)/2 = 0.8333..., Hit=1.0, coverage=1.0
  q2: P@3=1/3, R@3=1.0, MRR=1.0, NDCG@3=1.0, MAP@3=1.0, Hit=1.0,
      coverage=1/2 (docX unjudged — counted as uncovered, not irrelevant)
  aggregate: P=0.5, R=1.0, MRR=1.0, NDCG=0.9779..., MAP=0.9166...,
             Hit=1.0, coverage=0.75
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app.core.errors import NotFoundError, ValidationError
from app.db.database import init_db
from app.db.repositories.evaluations import (
    DatasetQueryRepository,
    EvaluationRepository,
    EvaluationResultRepository,
    JudgmentRepository,
)
from app.schemas.evaluations import EvaluationRunRequest
from app.schemas.search import (
    SearchRequest,
    SearchResponse,
    SearchResultItem,
)
from app.services.evaluation_service import EvaluationService

DATASET_VERSION = "test-v1"

# query text -> ranked ids returned by the fake retrieval layer
RANKED: dict[str, list[str]] = {
    "alpha": ["docA", "docB", "docC"],
    "beta": ["docD", "docX"],
}


def _items(doc_ids: list[str]) -> list[SearchResultItem]:
    return [
        SearchResultItem(
            id=doc_id, title=f"Doc {doc_id}", snippet="", category="ml",
            doc_type="txt", score=1.0 - 0.1 * rank, signals={},
        )
        for rank, doc_id in enumerate(doc_ids)
    ]


class FakeSearchService:
    """Returns a fixed ranking per query; records every request.

    resolve_configuration mirrors the real SearchService compatibility rule
    so the service-level rejection tests exercise genuine validation.
    """

    def __init__(self) -> None:
        self.requests: list[SearchRequest] = []

    def resolve_configuration(
        self, strategy: str, profile: Any, parameters: Any
    ) -> tuple[str, dict[str, float]]:
        from app.services.search_service import (
            DEFAULT_PROFILE,
            PROFILE_ALLOWED_STRATEGIES,
        )

        resolved = profile or DEFAULT_PROFILE[strategy]
        if strategy not in PROFILE_ALLOWED_STRATEGIES.get(resolved, []):
            raise ValidationError(
                f"Ranking profile '{resolved}' is not compatible with "
                f"strategy '{strategy}'"
            )
        return resolved, {}

    async def search(self, request: SearchRequest) -> SearchResponse:
        self.requests.append(request)
        ranked = RANKED[request.query]
        return SearchResponse(
            query=request.query,
            strategy=request.strategy,
            ranking_profile="bm25_only",
            parameters_used={},
            results=_items(ranked),
            total_results=len(ranked),
            latency_ms=10.0,
            embedding_latency_ms=0.0,
            vespa_query_latency_ms=8.0,
        )


@pytest.fixture()
def service(tmp_path: Path) -> Iterator[EvaluationService]:
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    queries_repo = DatasetQueryRepository(db_path)
    judgments_repo = JudgmentRepository(db_path)
    evaluations_repo = EvaluationRepository(db_path)
    results_repo = EvaluationResultRepository(db_path)

    queries_repo.seed_batch(
        [("q1", "alpha"), ("q2", "beta")], DATASET_VERSION
    )
    judgments_repo.add_batch(
        [("q1", "docA", 3), ("q1", "docB", 0), ("q1", "docC", 2),
         ("q2", "docD", 1)],
        judgment_source="manual-pooled",
    )
    yield EvaluationService(
        search_service=FakeSearchService(),  # type: ignore[arg-type]
        queries_repo=queries_repo,
        judgments_repo=judgments_repo,
        evaluations_repo=evaluations_repo,
        results_repo=results_repo,
        embedding_model="all-MiniLM-L6-v2",
    )


async def test_run_computes_and_persists_metrics(service: EvaluationService) -> None:
    evaluation_id = service.start(
        EvaluationRunRequest(
            strategy="lexical", limit=3, k=3, dataset_version=DATASET_VERSION
        )
    )
    await service.execute(evaluation_id)

    detail = service.get_run(evaluation_id)
    assert detail.status == "completed"
    assert detail.query_count == 2
    assert detail.ranking_profile == "bm25_only"
    assert detail.embedding_model == "all-MiniLM-L6-v2"

    results = {r.query_id: r for r in detail.results}
    q1, q2 = results["q1"], results["q2"]

    assert q1.precision_at_k == pytest.approx(2 / 3)
    assert q1.recall_at_k == pytest.approx(1.0)
    assert q1.reciprocal_rank == pytest.approx(1.0)
    assert q1.ndcg_at_k == pytest.approx(8.5 / 8.8927893, rel=1e-6)
    assert q1.map_at_k == pytest.approx((1 + 2 / 3) / 2)
    assert q1.hit_rate_at_k == 1.0
    assert q1.judged_coverage == pytest.approx(1.0)
    assert q1.retrieved_ids == ["docA", "docB", "docC"]

    assert q2.precision_at_k == pytest.approx(1 / 3)
    assert q2.ndcg_at_k == pytest.approx(1.0)
    assert q2.map_at_k == pytest.approx(1.0)
    # docX is unjudged -> coverage 1/2, NOT silently treated as grade-0
    assert q2.judged_coverage == pytest.approx(0.5)

    agg = detail.metrics
    assert agg["precision_at_k"] == pytest.approx(0.5)
    assert agg["recall_at_k"] == pytest.approx(1.0)
    assert agg["reciprocal_rank"] == pytest.approx(1.0)
    assert agg["ndcg_at_k"] == pytest.approx(
        (8.5 / 8.8927893 + 1.0) / 2, rel=1e-6
    )
    assert agg["map_at_k"] == pytest.approx((5 / 6 + 1.0) / 2)
    assert agg["hit_rate_at_k"] == pytest.approx(1.0)
    assert agg["judged_coverage_at_k"] == pytest.approx(0.75)


def test_start_rejects_k_above_limit(service: EvaluationService) -> None:
    with pytest.raises(ValidationError):
        service.start(
            EvaluationRunRequest(
                strategy="lexical", limit=5, k=10,
                dataset_version=DATASET_VERSION,
            )
        )


def test_start_rejects_unseeded_dataset(service: EvaluationService) -> None:
    with pytest.raises(ValidationError):
        service.start(
            EvaluationRunRequest(
                strategy="lexical", dataset_version="missing-v9"
            )
        )


def test_start_rejects_incompatible_profile(service: EvaluationService) -> None:
    with pytest.raises(ValidationError):
        service.start(
            EvaluationRunRequest(
                strategy="vector", ranking_profile="bm25_only",
                dataset_version=DATASET_VERSION,
            )
        )


async def test_execute_records_failure(service: EvaluationService) -> None:
    evaluation_id = service.start(
        EvaluationRunRequest(strategy="lexical", dataset_version=DATASET_VERSION)
    )
    # Break the search layer after the run was created.
    search = service._search
    search.requests.clear()

    async def boom(request: SearchRequest) -> SearchResponse:
        raise RuntimeError("vespa exploded")

    search.search = boom  # type: ignore[method-assign]
    await service.execute(evaluation_id)

    detail = service.get_run(evaluation_id)
    assert detail.status == "failed"
    assert "vespa exploded" in (detail.error or "")


def test_get_unknown_run_raises(service: EvaluationService) -> None:
    with pytest.raises(NotFoundError):
        service.get_run("no-such-id")


def test_list_runs_empty_then_one(service: EvaluationService) -> None:
    assert service.list_runs() == []
