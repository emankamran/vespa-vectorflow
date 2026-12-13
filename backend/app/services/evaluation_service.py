"""Relevance-evaluation runner (SRS FR-07).

Executes every dataset query through the real search path (embedding +
Vespa, no simulation), scores the ranking against the seeded graded
judgments with the pure metrics module, and persists the run. Documents
without a judgment row are UNJUDGED — never implicitly irrelevant — and
the judged-coverage metric makes that pool sparsity visible in every
result.

Runs are long (each query is a full embed + Vespa roundtrip), so the API
layer creates the run row, returns 202 and executes this service in a
background task; the run row carries status running/completed/failed.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from app.core.errors import NotFoundError, ValidationError
from app.db.repositories.evaluations import (
    DatasetQueryRepository,
    EvaluationRepository,
    EvaluationResultRepository,
    JudgmentRepository,
)
from app.schemas.evaluations import (
    EvaluationDetail,
    EvaluationQueryResult,
    EvaluationRunRequest,
    EvaluationSummary,
)
from app.schemas.search import RankingParameters, SearchRequest
from app.services.metrics import aggregate_metrics, compute_query_metrics
from app.services.search_service import SearchService

logger = logging.getLogger(__name__)


class EvaluationService:
    def __init__(
        self,
        search_service: SearchService,
        queries_repo: DatasetQueryRepository,
        judgments_repo: JudgmentRepository,
        evaluations_repo: EvaluationRepository,
        results_repo: EvaluationResultRepository,
        embedding_model: str,
    ) -> None:
        self._search = search_service
        self._queries_repo = queries_repo
        self._judgments_repo = judgments_repo
        self._evaluations_repo = evaluations_repo
        self._results_repo = results_repo
        self._embedding_model = embedding_model

    # ------------------------------------------------------------- running

    def start(self, request: EvaluationRunRequest) -> str:
        """Validate and persist the run configuration; returns the run id
        (status 'running'). Actual execution happens in `execute`."""
        if request.k > request.limit:
            raise ValidationError(
                f"k ({request.k}) must not exceed the result limit "
                f"({request.limit})",
                detail="Precision@K divides by K; unfilled slots below K "
                "count as misses, so k > limit would be meaningless.",
            )
        profile, parameters = self._search.resolve_configuration(
            request.strategy, request.ranking_profile, request.parameters
        )
        queries = self._queries_repo.list_by_version(request.dataset_version)
        if not queries:
            raise ValidationError(
                f"No evaluation queries seeded for dataset version "
                f"'{request.dataset_version}'",
                detail="Seed the dataset first (python -m app.cli "
                "seed-dataset).",
            )
        return self._evaluations_repo.create(
            name=request.name,
            dataset_version=request.dataset_version,
            embedding_model=self._embedding_model,
            retrieval_strategy=request.strategy,
            ranking_profile=profile,
            parameters=parameters,
            result_limit=request.limit,
            k=request.k,
            experiment_id=request.experiment_id,
        )

    async def execute(self, evaluation_id: str) -> None:
        """Run every dataset query through the real search path and score it.
        Marks the run failed (with the message) on any error."""
        row = self._evaluations_repo.get(evaluation_id)
        if row is None:
            raise NotFoundError(f"Evaluation '{evaluation_id}' not found")
        try:
            await self._run_queries(evaluation_id, row)
        except Exception as exc:  # noqa: BLE001 — the run row must record it
            logger.exception("evaluation %s failed", evaluation_id)
            self._evaluations_repo.fail(evaluation_id, str(exc))

    async def _run_queries(self, evaluation_id: str, row: Any) -> None:
        queries = self._queries_repo.list_by_version(row["dataset_version"])
        grade_maps = self._judgments_repo.grade_map_for_queries(
            [q["id"] for q in queries]
        )
        stored_parameters = json.loads(row["parameters"] or "{}")
        rows: list[dict[str, Any]] = []
        for query in queries:
            request = SearchRequest(
                query=query["query_text"],
                strategy=row["retrieval_strategy"],
                ranking_profile=row["ranking_profile"],
                parameters=RankingParameters(**stored_parameters),
                limit=row["result_limit"],
            )
            response = await self._search.search(request)
            ranked_ids = [item.id for item in response.results]
            metrics = compute_query_metrics(
                ranked_ids, grade_maps.get(query["id"], {}), row["k"]
            )
            rows.append(
                {
                    "query_id": query["id"],
                    "retrieved_ids": ranked_ids,
                    "ranking_scores": [
                        round(item.score, 6) for item in response.results
                    ],
                    "metrics": metrics,
                    "latency_ms": response.latency_ms,
                }
            )
        self._results_repo.add_batch(evaluation_id, rows)
        self._evaluations_repo.complete(
            evaluation_id, aggregate_metrics([r["metrics"] for r in rows])
        )

    # ------------------------------------------------------------ reading

    def _summary_from_row(self, row: Any, query_count: int) -> EvaluationSummary:
        return EvaluationSummary(
            id=row["id"],
            name=row["name"],
            dataset_version=row["dataset_version"],
            embedding_model=row["embedding_model"],
            retrieval_strategy=row["retrieval_strategy"],
            ranking_profile=row["ranking_profile"],
            parameters=json.loads(row["parameters"] or "{}"),
            result_limit=row["result_limit"],
            k=row["k"],
            metrics=json.loads(row["metrics"] or "{}"),
            status=row["status"],
            error=row["error"],
            query_count=query_count,
            created_at=row["created_at"],
            completed_at=row["completed_at"],
        )

    def list_runs(self, limit: int = 50) -> list[EvaluationSummary]:
        runs = self._evaluations_repo.list(limit)
        summaries: list[EvaluationSummary] = []
        for row in runs:
            query_rows = self._results_repo.list_for_evaluation(row["id"])
            summaries.append(
                self._summary_from_row(row, query_count=len(query_rows))
            )
        return summaries

    def summaries_for_experiment(
        self, experiment_id: str
    ) -> list[EvaluationSummary]:
        """All evaluation runs linked to one experiment, with query counts."""
        summaries: list[EvaluationSummary] = []
        for row in self._evaluations_repo.list_by_experiment(experiment_id):
            query_rows = self._results_repo.list_for_evaluation(row["id"])
            summaries.append(
                self._summary_from_row(row, query_count=len(query_rows))
            )
        return summaries

    def get_run(self, evaluation_id: str) -> EvaluationDetail:
        row = self._evaluations_repo.get(evaluation_id)
        if row is None:
            raise NotFoundError(f"Evaluation '{evaluation_id}' not found")
        result_rows = self._results_repo.list_for_evaluation(evaluation_id)
        detail = EvaluationDetail(
            **self._summary_from_row(row, len(result_rows)).model_dump(),
            results=[
                EvaluationQueryResult(
                    query_id=r["query_id"],
                    query_text=r["query_text"],
                    retrieved_ids=json.loads(r["retrieved_ids"]),
                    ranking_scores=json.loads(r["ranking_scores"]),
                    precision_at_k=r["precision_at_k"],
                    recall_at_k=r["recall_at_k"],
                    reciprocal_rank=r["reciprocal_rank"],
                    ndcg_at_k=r["ndcg_at_k"],
                    map_at_k=r["map_at_k"],
                    hit_rate_at_k=r["hit_rate_at_k"],
                    judged_coverage=r["judged_coverage"],
                    latency_ms=r["latency_ms"],
                )
                for r in result_rows
            ],
        )
        return detail
