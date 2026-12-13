"""Pydantic models for search endpoints (SRS §7.2)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Strategy = Literal["lexical", "vector", "hybrid"]
RankingProfileName = Literal[
    "bm25_only", "vector_only", "hybrid_weighted", "hybrid_reranked"
]


class SearchFilters(BaseModel):
    category: str | None = None
    doc_type: str | None = None
    tags: list[str] = Field(default_factory=list)


class RankingParameters(BaseModel):
    """Playground-tunable ranking inputs (verified live: passed to Vespa via
    ranking.features.query(<name>))."""

    model_config = ConfigDict(extra="forbid")

    w_bm25: float | None = Field(default=None, ge=0.0, le=2.0)
    w_vec: float | None = Field(default=None, ge=0.0, le=2.0)
    tau: float | None = Field(default=None, ge=0.1, le=100.0)
    w_title_match: float | None = Field(default=None, ge=0.0, le=1.0)


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=1000)
    strategy: Strategy
    ranking_profile: RankingProfileName | None = None
    limit: int = Field(default=10, ge=1, le=100)
    filters: SearchFilters = Field(default_factory=SearchFilters)
    parameters: RankingParameters = RankingParameters()


class SearchResultItem(BaseModel):
    id: str
    title: str
    snippet: str = ""
    category: str = ""
    doc_type: str = ""
    source_filename: str | None = None
    score: float
    signals: dict[str, float] = Field(default_factory=dict)


class SearchResponse(BaseModel):
    query: str
    strategy: Strategy
    ranking_profile: str
    parameters_used: dict[str, float] = Field(default_factory=dict)
    results: list[SearchResultItem]
    total_results: int
    latency_ms: float
    embedding_latency_ms: float
    vespa_query_latency_ms: float


class CompareRequest(BaseModel):
    """One query against all three strategies with identical limits (FR-05.7)."""

    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=1000)
    limit: int = Field(default=10, ge=1, le=100)
    filters: SearchFilters = Field(default_factory=SearchFilters)
    parameters: RankingParameters = RankingParameters()


class StrategyResults(BaseModel):
    strategy: Strategy
    ranking_profile: str
    results: list[SearchResultItem]
    total_results: int
    latency_ms: float
    vespa_query_latency_ms: float


class OverlapEntry(BaseModel):
    document_id: str
    title: str
    strategies: list[str]
    positions: dict[str, int]
    unique_to: str | None = None


class CompareResponse(BaseModel):
    query: str
    limit: int
    embedding_latency_ms: float
    total_latency_ms: float
    strategies: dict[str, StrategyResults]
    overlap: list[OverlapEntry]


class ProfileParameter(BaseModel):
    name: str
    default: float
    minimum: float
    maximum: float
    description: str


class ProfileInfo(BaseModel):
    name: RankingProfileName
    strategies: list[Strategy]
    parameters: list[ProfileParameter]
    description: str


class ProfilesResponse(BaseModel):
    profiles: list[ProfileInfo]
