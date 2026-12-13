"""Evaluation endpoints (SRS FR-07): run evaluations, read results.

POST /evaluations/run schedules a run (202 — 50 queries take minutes,
each is a full embed + Vespa roundtrip); poll GET /evaluations/{id} until
status is completed/failed, then GET /evaluations/{id}/queries for the
per-query breakdown.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, status

from app.api.deps import (
    get_dataset_queries_repo,
    get_evaluation_service,
    get_judgments_repo,
)
from app.db.repositories.evaluations import (
    DatasetQueryRepository,
    JudgmentRepository,
)
from app.schemas.evaluations import (
    DATASET_VERSION,
    EvaluationDetail,
    EvaluationListResponse,
    EvaluationRunAccepted,
    EvaluationRunRequest,
    JudgmentInfo,
)
from app.services.evaluation_service import EvaluationService

router = APIRouter(tags=["evaluations"])


@router.post(
    "/evaluations/run",
    response_model=EvaluationRunAccepted,
    status_code=status.HTTP_202_ACCEPTED,
)
async def run_evaluation(
    request: EvaluationRunRequest,
    background: BackgroundTasks,
    service: Annotated[EvaluationService, Depends(get_evaluation_service)],
) -> EvaluationRunAccepted:
    """Validate, persist and schedule an evaluation run over the dataset."""
    evaluation_id = service.start(request)
    background.add_task(service.execute, evaluation_id)
    return EvaluationRunAccepted(
        evaluation_id=evaluation_id,
        status="running",
        detail="Evaluation scheduled; poll GET /evaluations/{id} for status.",
    )


@router.get("/evaluations", response_model=EvaluationListResponse)
async def list_evaluations(
    service: Annotated[EvaluationService, Depends(get_evaluation_service)],
    limit: int = 50,
) -> EvaluationListResponse:
    """Most recent evaluation runs (running first would be misleading —
    strictly newest-first by creation time)."""
    runs = service.list_runs(limit=limit)
    return EvaluationListResponse(evaluations=runs)


@router.get("/evaluations/{evaluation_id}", response_model=EvaluationDetail)
async def get_evaluation(
    evaluation_id: str,
    service: Annotated[EvaluationService, Depends(get_evaluation_service)],
) -> EvaluationDetail:
    """One run with aggregate metrics and per-query results."""
    return service.get_run(evaluation_id)


@router.get("/evaluations/{evaluation_id}/queries", response_model=EvaluationDetail)
async def get_evaluation_queries(
    evaluation_id: str,
    service: Annotated[EvaluationService, Depends(get_evaluation_service)],
) -> EvaluationDetail:
    """Per-query breakdown (same payload as the detail endpoint; kept as an
    explicit path so clients can fetch only the breakdown)."""
    return service.get_run(evaluation_id)


@router.get("/evaluations/judgments/info", response_model=JudgmentInfo)
async def judgments_info(
    queries_repo: Annotated[DatasetQueryRepository, Depends(get_dataset_queries_repo)],
    judgments_repo: Annotated[JudgmentRepository, Depends(get_judgments_repo)],
    dataset_version: str = DATASET_VERSION,
) -> JudgmentInfo:
    """Judgment-set status for the UI: how many queries/judgments are seeded."""
    return JudgmentInfo(
        queries=queries_repo.count(dataset_version),
        judgments=judgments_repo.count(),
        judgment_source="manual-pooled",
        dataset_version=dataset_version,
    )
