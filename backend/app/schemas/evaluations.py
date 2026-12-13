"""Pydantic models for the relevance-evaluation endpoints (SRS FR-07)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.search import (
    RankingParameters,
    RankingProfileName,
    Strategy,
)

DATASET_VERSION = "techdocs-v1"


class EvaluationRunRequest(BaseModel):
    """Configuration for one evaluation run.

    The run evaluates `strategy` (with `ranking_profile`/`parameters`) over
    every query of `dataset_version`, computes metrics@k and persists
    per-query results. `k` must not exceed `limit` (P@K divides by K).
    """

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, max_length=200)
    strategy: Strategy
    ranking_profile: RankingProfileName | None = None
    parameters: RankingParameters = RankingParameters()
    limit: int = Field(default=10, ge=1, le=100)
    k: int = Field(default=10, ge=1, le=100)
    dataset_version: str = Field(default=DATASET_VERSION, max_length=100)
    # Internal: set when a run is started on behalf of an experiment
    # (SRS FR-06 — experiments link to their evaluation runs).
    experiment_id: str | None = Field(default=None, max_length=64)


class EvaluationSummary(BaseModel):
    id: str
    name: str | None
    dataset_version: str
    embedding_model: str
    retrieval_strategy: str
    ranking_profile: str
    parameters: dict[str, float] = Field(default_factory=dict)
    result_limit: int
    k: int
    metrics: dict[str, float] = Field(default_factory=dict)
    status: Literal["running", "completed", "failed"]
    error: str | None = None
    query_count: int = 0
    created_at: str
    completed_at: str | None = None


class EvaluationListResponse(BaseModel):
    evaluations: list[EvaluationSummary]


class EvaluationQueryResult(BaseModel):
    """Per-query metrics of a completed evaluation run."""

    query_id: str
    query_text: str
    retrieved_ids: list[str]
    ranking_scores: list[float]
    precision_at_k: float
    recall_at_k: float
    reciprocal_rank: float
    ndcg_at_k: float
    map_at_k: float
    hit_rate_at_k: float
    judged_coverage: float
    latency_ms: float


class EvaluationDetail(EvaluationSummary):
    results: list[EvaluationQueryResult] = Field(default_factory=list)


class EvaluationRunAccepted(BaseModel):
    """Returned when an evaluation run is scheduled (202)."""

    model_config = ConfigDict(extra="forbid")

    evaluation_id: str
    status: Literal["running"]
    detail: str


class JudgmentInfo(BaseModel):
    """Judgment-set status (queries judged / coverage of the pool)."""

    queries: int
    judgments: int
    judgment_source: str | None
    dataset_version: str


class SeedStatusResponse(BaseModel):
    """Result of seeding the evaluation dataset into the stores."""

    documents_indexed: int
    documents_skipped: int
    queries_seeded: int
    judgments_seeded: int
    dataset_version: str
    embedding_model: str
