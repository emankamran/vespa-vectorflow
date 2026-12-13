"""Pydantic models for system status and health responses."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field

SubsystemState = Literal["up", "down"]


def utc_now() -> datetime:
    return datetime.now(tz=timezone.utc)


class BackendStatus(BaseModel):
    status: SubsystemState
    app_name: str
    app_version: str


class VespaStatus(BaseModel):
    status: SubsystemState
    query_url: str
    document_count: int | None = Field(
        default=None, description="None when unknown/unreported by Vespa"
    )
    detail: str | None = None


class EmbeddingModelStatus(BaseModel):
    status: SubsystemState
    model_name: str
    library_available: bool = Field(
        description="False when sentence-transformers is not installed in this "
        "environment (it is loaded lazily from Phase 2 onward)"
    )
    detail: str | None = None


class SystemStatusResponse(BaseModel):
    backend: BackendStatus
    vespa: VespaStatus
    embedding_model: EmbeddingModelStatus
    queries_executed: int = Field(
        description="Searches executed through this backend (query log)"
    )
    timestamp: datetime
