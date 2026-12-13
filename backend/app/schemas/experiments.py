"""Pydantic models for ranking experiments (SRS FR-06).

An experiment is a SAVED retrieval configuration (strategy + ranking profile
+ fusion parameters + limit/k) plus every evaluation run executed with it.
Experiments never modify the deployed Vespa application package — parameters
are query-time inputs (SRS FR-05).
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.evaluations import DATASET_VERSION, EvaluationSummary
from app.schemas.search import RankingParameters, RankingProfileName, Strategy


class ExperimentCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    strategy: Strategy
    ranking_profile: RankingProfileName | None = None
    parameters: RankingParameters = RankingParameters()
    limit: int = Field(default=10, ge=1, le=100)
    k: int = Field(default=10, ge=1, le=100)
    dataset_version: str = Field(default=DATASET_VERSION, max_length=100)


class ExperimentSummary(BaseModel):
    id: str
    name: str
    description: str | None
    dataset_version: str
    embedding_model: str
    retrieval_strategy: str
    ranking_profile: str
    parameters: dict[str, float] = Field(default_factory=dict)
    result_limit: int
    k: int
    status: str
    created_at: str
    completed_at: str | None = None
    evaluations: list[EvaluationSummary] = Field(default_factory=list)


class ExperimentListResponse(BaseModel):
    experiments: list[ExperimentSummary]


class ExperimentEvaluateAccepted(BaseModel):
    model_config = ConfigDict(extra="forbid")

    experiment_id: str
    evaluation_id: str
    status: str
    detail: str
