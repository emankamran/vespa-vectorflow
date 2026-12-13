"""Evaluation API endpoint tests with the real service on a temp database
and a faked search layer (the 202 flow: schedule, background-execute, poll)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app.main as main_module
from app.api.deps import get_evaluation_service
from app.core.config import get_settings
from app.db.database import init_db
from app.db.repositories.evaluations import (
    DatasetQueryRepository,
    EvaluationRepository,
    EvaluationResultRepository,
    JudgmentRepository,
)
from app.schemas.search import (
    SearchRequest,
    SearchResponse,
    SearchResultItem,
)
from app.services.evaluation_service import EvaluationService

DATASET_VERSION = "test-v1"


class FakeSearchService:
    def __init__(self) -> None:
        self.requests: list[SearchRequest] = []

    def resolve_configuration(
        self, strategy: str, profile: object, parameters: object
    ) -> tuple[str, dict[str, float]]:
        return "bm25_only", {}

    async def search(self, request: SearchRequest) -> SearchResponse:
        self.requests.append(request)
        items = [
            SearchResultItem(
                id="docA", title="Doc A", snippet="", category="ml",
                doc_type="txt", score=1.0, signals={},
            )
        ]
        return SearchResponse(
            query=request.query,
            strategy=request.strategy,
            ranking_profile="bm25_only",
            parameters_used={},
            results=items,
            total_results=1,
            latency_ms=5.0,
            embedding_latency_ms=0.0,
            vespa_query_latency_ms=4.0,
        )


@pytest.fixture()
def api_client(tmp_path: Path, monkeypatch) -> Iterator[TestClient]:
    db_path = str(tmp_path / "test.db")
    monkeypatch.setenv("SEARCHLAB_SQLITE_PATH", db_path)
    init_db(db_path)

    queries_repo = DatasetQueryRepository(db_path)
    judgments_repo = JudgmentRepository(db_path)
    queries_repo.seed_batch([("q1", "alpha")], DATASET_VERSION)
    judgments_repo.add_batch(
        [("q1", "docA", 3)], judgment_source="manual-pooled"
    )

    get_settings.cache_clear()
    main_module.app = main_module.create_app()
    fake_search = FakeSearchService()
    service = EvaluationService(
        search_service=fake_search,  # type: ignore[arg-type]
        queries_repo=queries_repo,
        judgments_repo=judgments_repo,
        evaluations_repo=EvaluationRepository(db_path),
        results_repo=EvaluationResultRepository(db_path),
        embedding_model="all-MiniLM-L6-v2",
    )
    main_module.app.dependency_overrides[get_evaluation_service] = (
        lambda: service
    )
    with TestClient(main_module.app) as client:
        yield client
    get_settings.cache_clear()


def test_run_is_accepted_then_completes(api_client: TestClient) -> None:
    response = api_client.post(
        "/api/v1/evaluations/run",
        json={"strategy": "lexical", "dataset_version": DATASET_VERSION},
    )
    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "running"
    evaluation_id = body["evaluation_id"]

    # The background task ran the single dataset query through the fake.
    detail = api_client.get(f"/api/v1/evaluations/{evaluation_id}").json()
    assert detail["status"] == "completed"
    assert detail["query_count"] == 1
    # k defaults to 10 and only one doc was retrieved -> P@10 = 1/10
    assert detail["metrics"]["precision_at_k"] == 0.1
    assert detail["metrics"]["ndcg_at_k"] == 1.0
    assert detail["results"][0]["query_text"] == "alpha"
    assert detail["results"][0]["retrieved_ids"] == ["docA"]


def test_run_rejects_k_above_limit(api_client: TestClient) -> None:
    response = api_client.post(
        "/api/v1/evaluations/run",
        json={
            "strategy": "lexical", "limit": 5, "k": 20,
            "dataset_version": DATASET_VERSION,
        },
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_list_and_unknown_id(api_client: TestClient) -> None:
    listing = api_client.get("/api/v1/evaluations").json()
    assert listing["evaluations"] == []

    missing = api_client.get("/api/v1/evaluations/nope")
    assert missing.status_code == 404


def test_judgments_info(api_client: TestClient) -> None:
    response = api_client.get(
        f"/api/v1/evaluations/judgments/info?dataset_version={DATASET_VERSION}"
    )
    assert response.status_code == 200
    body = response.json()
    assert body["queries"] == 1
    assert body["judgments"] == 1
    assert body["judgment_source"] == "manual-pooled"
