"""Experiment service tests: real repositories on a temp database, fake
search/evaluation layers (the 202 flow: create -> evaluate -> link)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from app.core.errors import NotFoundError, ValidationError
from app.db.database import init_db
from app.db.repositories.evaluations import (
    DatasetQueryRepository,
    EvaluationRepository,
    EvaluationResultRepository,
    ExperimentRepository,
    JudgmentRepository,
)
from app.schemas.evaluations import EvaluationRunRequest
from app.schemas.experiments import ExperimentCreateRequest
from app.schemas.search import RankingParameters
from app.services.evaluation_service import EvaluationService
from app.services.experiment_service import ExperimentService
from app.services.search_service import (
    DEFAULT_PROFILE,
    PROFILE_ALLOWED_STRATEGIES,
)

DATASET_VERSION = "test-v1"


class FakeSearchService:
    def resolve_configuration(
        self, strategy: str, profile: object, parameters: object
    ) -> tuple[str, dict[str, float]]:
        resolved = profile or DEFAULT_PROFILE[strategy]
        if strategy not in PROFILE_ALLOWED_STRATEGIES.get(resolved, []):
            raise ValidationError(
                f"Ranking profile '{resolved}' is not compatible with "
                f"strategy '{strategy}'"
            )
        # Echo the supplied parameters like the real SearchService does.
        supplied = {
            name: value
            for name, value in (
                ("w_bm25", getattr(parameters, "w_bm25", None)),
                ("w_vec", getattr(parameters, "w_vec", None)),
                ("tau", getattr(parameters, "tau", None)),
                ("w_title_match", getattr(parameters, "w_title_match", None)),
            )
            if value is not None
        }
        return resolved, supplied


class FakeEvaluationService:
    """Records start() calls; returns ids that encode the request."""

    def __init__(self) -> None:
        self.started: list[EvaluationRunRequest] = []

    def start(self, request: EvaluationRunRequest) -> str:
        self.started.append(request)
        return f"eval-{len(self.started)}"

    def summaries_for_experiment(self, experiment_id: str) -> list:
        return []


@pytest.fixture()
def service(tmp_path: Path) -> Iterator[ExperimentService]:
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    queries_repo = DatasetQueryRepository(db_path)
    queries_repo.seed_batch([("q1", "alpha")], DATASET_VERSION)
    JudgmentRepository(db_path).add_batch(
        [("q1", "docA", 3)], judgment_source="manual-pooled"
    )
    evaluation_service = FakeEvaluationService()
    yield ExperimentService(
        experiments_repo=ExperimentRepository(db_path),
        evaluation_service=evaluation_service,  # type: ignore[arg-type]
        search_service=FakeSearchService(),  # type: ignore[arg-type]
        embedding_model="all-MiniLM-L6-v2",
    )


def test_create_resolves_and_persists_configuration(
    service: ExperimentService,
) -> None:
    experiment = service.create(
        ExperimentCreateRequest(
            name="heavy-lexical",
            description="Favor BM25 in fusion",
            strategy="hybrid",
            parameters=RankingParameters(w_bm25=0.8, w_vec=0.2),
            limit=10,
            k=10,
            dataset_version=DATASET_VERSION,
        )
    )
    assert experiment.ranking_profile == "hybrid_weighted"
    assert experiment.parameters == {"w_bm25": 0.8, "w_vec": 0.2}
    assert experiment.status == "created"
    assert experiment.evaluations == []


def test_create_rejects_incompatible_profile(service: ExperimentService) -> None:
    with pytest.raises(ValidationError):
        service.create(
            ExperimentCreateRequest(
                name="bad",
                strategy="vector",
                ranking_profile="bm25_only",
                dataset_version=DATASET_VERSION,
            )
        )


def test_create_rejects_k_above_limit(service: ExperimentService) -> None:
    with pytest.raises(ValidationError):
        service.create(
            ExperimentCreateRequest(
                name="bad",
                strategy="lexical",
                limit=5,
                k=10,
                dataset_version=DATASET_VERSION,
            )
        )


def test_evaluate_starts_linked_evaluation_run(
    service: ExperimentService,
) -> None:
    experiment = service.create(
        ExperimentCreateRequest(
            name="hybrid-tune",
            strategy="hybrid",
            parameters=RankingParameters(w_bm25=0.7, w_vec=0.3),
            dataset_version=DATASET_VERSION,
        )
    )
    evaluation_id = service.evaluate(experiment.id)

    assert evaluation_id == "eval-1"
    started = service._evaluation_service.started[0]
    assert started.experiment_id == experiment.id
    assert started.strategy == "hybrid"
    assert started.ranking_profile == "hybrid_weighted"
    assert started.parameters.w_bm25 == 0.7
    assert started.dataset_version == DATASET_VERSION


def test_get_unknown_experiment_raises(service: ExperimentService) -> None:
    with pytest.raises(NotFoundError):
        service.get("no-such-id")


def test_list_experiments(service: ExperimentService) -> None:
    assert service.list() == []
    service.create(
        ExperimentCreateRequest(name="one", strategy="lexical",
                                dataset_version=DATASET_VERSION)
    )
    service.create(
        ExperimentCreateRequest(name="two", strategy="vector",
                                dataset_version=DATASET_VERSION)
    )
    names = [e.name for e in service.list()]
    assert names == ["two", "one"]
