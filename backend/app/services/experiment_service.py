"""Experiment orchestration (SRS FR-06): saved configurations + evaluations.

An experiment pins one retrieval configuration (strategy, profile, fusion
parameters, limit/k). Evaluating it runs the standard evaluation pipeline
with exactly that configuration and links the run to the experiment, so
config-vs-config comparisons use real measured metrics — never fabricated
numbers. Configurations are query-time only: the deployed Vespa rank
profiles are never modified (SRS FR-05).
"""

from __future__ import annotations

import json
import logging
from typing import Any

from app.core.errors import NotFoundError, ValidationError
from app.db.repositories.evaluations import ExperimentRepository
from app.schemas.evaluations import EvaluationRunRequest, EvaluationSummary
from app.schemas.experiments import (
    ExperimentCreateRequest,
    ExperimentSummary,
)
from app.services.evaluation_service import EvaluationService
from app.services.search_service import SearchService

logger = logging.getLogger(__name__)


class ExperimentService:
    def __init__(
        self,
        experiments_repo: ExperimentRepository,
        evaluation_service: EvaluationService,
        search_service: SearchService,
        embedding_model: str,
    ) -> None:
        self._experiments_repo = experiments_repo
        self._evaluation_service = evaluation_service
        self._search = search_service
        self._embedding_model = embedding_model

    # ------------------------------------------------------------ creation

    def create(self, request: ExperimentCreateRequest) -> ExperimentSummary:
        if request.k > request.limit:
            raise ValidationError(
                f"k ({request.k}) must not exceed the result limit "
                f"({request.limit})",
            )
        profile, parameters = self._search.resolve_configuration(
            request.strategy, request.ranking_profile, request.parameters
        )
        experiment_id = self._experiments_repo.create(
            name=request.name,
            description=request.description,
            dataset_version=request.dataset_version,
            embedding_model=self._embedding_model,
            retrieval_strategy=request.strategy,
            ranking_profile=profile,
            parameters=parameters,
            result_limit=request.limit,
            k=request.k,
        )
        return self.get(experiment_id)

    def evaluate(self, experiment_id: str) -> str:
        """Start an evaluation run with this experiment's configuration;
        returns the evaluation id (linked to the experiment)."""
        row = self._experiments_repo.get(experiment_id)
        if row is None:
            raise NotFoundError(f"Experiment '{experiment_id}' not found")
        configuration = json.loads(row["configuration"] or "{}")
        evaluation_id = self._evaluation_service.start(
            EvaluationRunRequest(
                name=f"experiment:{row['name']}",
                strategy=row["retrieval_strategy"],
                ranking_profile=row["ranking_profile"],
                parameters=self._parameters_from(configuration),
                limit=configuration.get("limit", 10),
                k=configuration.get("k", 10),
                dataset_version=row["dataset_version"],
                experiment_id=experiment_id,
            )
        )
        return evaluation_id

    @staticmethod
    def _parameters_from(configuration: dict[str, Any]) -> Any:
        from app.schemas.search import RankingParameters

        return RankingParameters(
            **(configuration.get("parameters") or {})
        )

    # ------------------------------------------------------------- reading

    def _summary_from_row(self, row: Any) -> ExperimentSummary:
        configuration = json.loads(row["configuration"] or "{}")
        return ExperimentSummary(
            id=row["id"],
            name=row["name"],
            description=row["description"],
            dataset_version=row["dataset_version"],
            embedding_model=row["embedding_model"],
            retrieval_strategy=row["retrieval_strategy"],
            ranking_profile=row["ranking_profile"],
            parameters=configuration.get("parameters") or {},
            result_limit=configuration.get("limit", 10),
            k=configuration.get("k", 10),
            status=row["status"],
            created_at=row["created_at"],
            completed_at=row["completed_at"],
            evaluations=self._evaluation_service.summaries_for_experiment(
                row["id"]
            ),
        )

    def get(self, experiment_id: str) -> ExperimentSummary:
        row = self._experiments_repo.get(experiment_id)
        if row is None:
            raise NotFoundError(f"Experiment '{experiment_id}' not found")
        return self._summary_from_row(row)

    def list(self, limit: int = 50) -> list[ExperimentSummary]:
        return [
            self._summary_from_row(row)
            for row in self._experiments_repo.list(limit)
        ]
