"""Experiment endpoints (SRS FR-06): save configs, evaluate, compare.

Experiments pin a retrieval configuration; POST /experiments/{id}/evaluate
runs the standard evaluation pipeline with exactly that configuration
(202 — execution is backgrounded like all evaluation runs).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, status

from app.api.deps import get_evaluation_service, get_experiment_service
from app.schemas.experiments import (
    ExperimentCreateRequest,
    ExperimentEvaluateAccepted,
    ExperimentListResponse,
    ExperimentSummary,
)
from app.services.evaluation_service import EvaluationService
from app.services.experiment_service import ExperimentService

router = APIRouter(tags=["experiments"])


@router.post("/experiments", response_model=ExperimentSummary)
async def create_experiment(
    request: ExperimentCreateRequest,
    service: Annotated[ExperimentService, Depends(get_experiment_service)],
) -> ExperimentSummary:
    """Save a retrieval configuration as an experiment (query-time only —
    the deployed rank profiles are never modified, SRS FR-05)."""
    return service.create(request)


@router.get("/experiments", response_model=ExperimentListResponse)
async def list_experiments(
    service: Annotated[ExperimentService, Depends(get_experiment_service)],
    limit: int = 50,
) -> ExperimentListResponse:
    return ExperimentListResponse(experiments=service.list(limit=limit))


@router.get("/experiments/{experiment_id}", response_model=ExperimentSummary)
async def get_experiment(
    experiment_id: str,
    service: Annotated[ExperimentService, Depends(get_experiment_service)],
) -> ExperimentSummary:
    """Experiment detail including all linked evaluation runs (metrics)."""
    return service.get(experiment_id)


@router.post(
    "/experiments/{experiment_id}/evaluate",
    response_model=ExperimentEvaluateAccepted,
    status_code=status.HTTP_202_ACCEPTED,
)
async def evaluate_experiment(
    experiment_id: str,
    background: BackgroundTasks,
    service: Annotated[ExperimentService, Depends(get_experiment_service)],
    evaluation_service: Annotated[
        EvaluationService, Depends(get_evaluation_service)
    ],
) -> ExperimentEvaluateAccepted:
    """Run an evaluation with the experiment's exact configuration."""
    evaluation_id = service.evaluate(experiment_id)
    background.add_task(evaluation_service.execute, evaluation_id)
    return ExperimentEvaluateAccepted(
        experiment_id=experiment_id,
        evaluation_id=evaluation_id,
        status="running",
        detail="Evaluation scheduled; poll GET /evaluations/{id} or the "
        "experiment detail for status.",
    )
