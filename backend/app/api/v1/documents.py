"""Document endpoints (SRS §7.1): upload, list, detail, delete, stats, jobs."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, File, Query, UploadFile

from app.api.deps import get_document_service
from app.core.errors import ValidationError
from app.db.repositories.jobs import JobRecord
from app.schemas.documents import (
    DocumentDetailResponse,
    DocumentListResponse,
    DocumentStatsResponse,
    DocumentSummary,
    IngestJob,
    UploadResponse,
    epoch_ms_to_iso,
)
from app.services.document_service import DocumentService

router = APIRouter(tags=["documents"])

DEFAULT_LIST_LIMIT = 50


def _job_response(job: JobRecord) -> IngestJob:
    return IngestJob(
        id=job.id,
        filename=job.filename,
        status=job.status,
        error=job.error,
        content_hash=job.content_hash,
        document_id=job.document_id,
        created_at=job.created_at,
        updated_at=job.updated_at,
    )


@router.post("/documents/upload", status_code=202, response_model=UploadResponse)
async def upload_documents(
    background: BackgroundTasks,
    files: Annotated[list[UploadFile], File(description="One or more documents")],
    service: Annotated[DocumentService, Depends(get_document_service)],
) -> UploadResponse:
    """Validate and queue uploads; ingestion runs as background tasks.

    Returns one job per file immediately (FR-01.1, FR-01.11).
    """
    if not files:
        raise ValidationError("No files provided")
    jobs = []
    for upload_file in files:
        data = await upload_file.read()
        job = service.create_job(upload_file.filename or "unnamed", data)
        if job.status == "pending":
            background.add_task(service.process_job, job.id, data)
        jobs.append(_job_response(job))
    return UploadResponse(jobs=jobs)


@router.get("/documents", response_model=DocumentListResponse)
async def list_documents(
    service: Annotated[DocumentService, Depends(get_document_service)],
    limit: Annotated[int, Query(ge=1, le=200)] = DEFAULT_LIST_LIMIT,
    offset: Annotated[int, Query(ge=0)] = 0,
    category: str | None = None,
) -> DocumentListResponse:
    """List indexed documents (from Vespa, `short` summary — no embeddings)."""
    result = await service.list_documents(limit=limit, offset=offset, category=category)
    return DocumentListResponse(
        total=result["total"],
        limit=limit,
        offset=offset,
        documents=[DocumentSummary(**doc) for doc in result["documents"]],
    )


@router.get("/documents/stats", response_model=DocumentStatsResponse)
async def document_stats(
    service: Annotated[DocumentService, Depends(get_document_service)],
) -> DocumentStatsResponse:
    """Document counts by category plus ingestion job stats."""
    return DocumentStatsResponse(**await service.stats())


@router.get("/documents/jobs", response_model=list[IngestJob])
async def list_jobs(
    service: Annotated[DocumentService, Depends(get_document_service)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[IngestJob]:
    """Recent ingestion jobs with statuses and errors (FR-01.11)."""
    return [_job_response(job) for job in service.list_jobs(limit=limit)]


@router.get("/documents/{document_id}", response_model=DocumentDetailResponse)
async def get_document(
    document_id: str,
    service: Annotated[DocumentService, Depends(get_document_service)],
) -> DocumentDetailResponse:
    """Fetch one document (content included, embedding excluded)."""
    fields = await service.get_document(document_id)
    return DocumentDetailResponse(
        id=fields["id"],
        title=fields.get("title", ""),
        content=fields.get("content", ""),
        category=fields.get("category", ""),
        doc_type=fields.get("doc_type", ""),
        tags=fields.get("tags", []),
        author=fields.get("author") or None,
        url=fields.get("url") or None,
        source_filename=fields.get("source_filename") or None,
        content_hash=fields.get("content_hash") or None,
        metadata_json=fields.get("metadata_json") or None,
        created_at=epoch_ms_to_iso(fields.get("created_at")),
        indexed_at=epoch_ms_to_iso(fields.get("indexed_at")),
        embedding_model=fields.get("embedding_model") or None,
    )


@router.delete("/documents/{document_id}", status_code=200)
async def delete_document(
    document_id: str,
    service: Annotated[DocumentService, Depends(get_document_service)],
) -> dict[str, str]:
    """Delete a document from Vespa; 404 when it does not exist."""
    await service.delete_document(document_id)
    return {"status": "deleted", "document_id": document_id}
