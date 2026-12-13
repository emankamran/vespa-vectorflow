"""Pydantic models for document endpoints."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field

JobStatus = Literal["pending", "processing", "indexed", "failed", "duplicate"]


class IngestJob(BaseModel):
    id: str
    filename: str
    status: JobStatus
    error: str | None = None
    content_hash: str | None = None
    document_id: str | None = None
    created_at: str
    updated_at: str


class UploadResponse(BaseModel):
    jobs: list[IngestJob]


class DocumentSummary(BaseModel):
    id: str
    title: str
    category: str
    doc_type: str
    tags: list[str] = []
    source_filename: str
    content_hash: str
    created_at: int | None = None
    indexed_at: int | None = None
    embedding_model: str


class DocumentListResponse(BaseModel):
    total: int
    limit: int
    offset: int
    documents: list[DocumentSummary]


class DocumentDetail(DocumentSummary):
    content: str
    author: str | None = None
    url: str | None = None
    metadata_json: str | None = None


class CategoryCount(BaseModel):
    category: str
    count: int


class DocumentStatsResponse(BaseModel):
    total_documents: int | None
    categories: list[CategoryCount]
    jobs: dict[str, int]


class DocumentDetailResponse(BaseModel):
    """Detail view with ISO timestamps for the UI."""

    id: str
    title: str
    content: str
    category: str
    doc_type: str
    tags: list[str] = []
    author: str | None = None
    url: str | None = None
    source_filename: str | None = None
    content_hash: str | None = None
    metadata_json: str | None = None
    created_at: datetime | None = None
    indexed_at: datetime | None = None
    embedding_model: str | None = None


def epoch_ms_to_iso(value: int | None) -> datetime | None:
    """Vespa epoch-milliseconds field -> ISO datetime for API responses."""
    if value is None:
        return None
    return datetime.fromtimestamp(value / 1000, tz=timezone.utc)
