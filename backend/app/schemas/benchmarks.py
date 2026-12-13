"""Pydantic models for latency benchmarks (SRS FR-08)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.evaluations import DATASET_VERSION
from app.schemas.search import RankingParameters, RankingProfileName, Strategy


class BenchmarkRunRequest(BaseModel):
    """One latency benchmark: N dataset queries at a fixed concurrency.

    `warmup_count` queries run first (unmeasured) so model/engine cold
    start is reported separately, never mixed into the distribution
    (SRS: never fabricate or contaminate measurements).
    """

    model_config = ConfigDict(extra="forbid")

    strategy: Strategy
    ranking_profile: RankingProfileName | None = None
    parameters: RankingParameters = RankingParameters()
    query_count: int = Field(default=20, ge=1, le=200)
    concurrency: int = Field(default=1, ge=1, le=16)
    warmup_count: int = Field(default=5, ge=0, le=50)
    limit: int = Field(default=10, ge=1, le=100)
    dataset_version: str = Field(default=DATASET_VERSION, max_length=100)


class BenchmarkSummary(BaseModel):
    id: str
    strategy: str
    ranking_profile: str
    parameters: dict[str, float] = Field(default_factory=dict)
    result_limit: int
    query_count: int
    concurrency: int
    warmup_count: int
    stats: dict[str, Any] = Field(default_factory=dict)
    environment: dict[str, Any] = Field(default_factory=dict)
    status: Literal["running", "completed", "failed"]
    error: str | None = None
    created_at: str
    completed_at: str | None = None


class BenchmarkListResponse(BaseModel):
    benchmarks: list[BenchmarkSummary]


class BenchmarkRunAccepted(BaseModel):
    model_config = ConfigDict(extra="forbid")

    benchmark_id: str
    status: Literal["running"]
    detail: str
