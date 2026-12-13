"""System status: backend, Vespa connectivity, embedding model, doc count."""

from __future__ import annotations

import importlib.util

from fastapi import APIRouter, Depends

from app.api.deps import get_app_settings, get_query_log, get_vespa
from app.core.config import Settings
from app.db.repositories.query_log import QueryLogRepository
from app.schemas.system import (
    BackendStatus,
    EmbeddingModelStatus,
    SystemStatusResponse,
    VespaStatus,
    utc_now,
)
from app.services.vespa_client import VespaClient

router = APIRouter(tags=["system"])


def _embedding_library_available() -> bool:
    return importlib.util.find_spec("sentence_transformers") is not None


@router.get("/system/status", response_model=SystemStatusResponse)
async def system_status(
    vespa: VespaClient = Depends(get_vespa),
    settings: Settings = Depends(get_app_settings),
    query_log: QueryLogRepository = Depends(get_query_log),
) -> SystemStatusResponse:
    backend = BackendStatus(
        status="up",
        app_name=settings.app_name,
        app_version=settings.app_version,
    )

    # Real connectivity probe — no fabricated availability.
    reachable = await vespa.is_reachable()
    document_count: int | None = None
    detail: str | None = None
    if reachable:
        document_count = await vespa.doc_count()
        if document_count is None:
            detail = "Vespa did not report a document count for this query."
    else:
        detail = f"Vespa at {settings.vespa_query_url} did not answer a probe query."
    vespa_status = VespaStatus(
        status="up" if reachable else "down",
        query_url=settings.vespa_query_url,
        document_count=document_count,
        detail=detail,
    )

    library_available = _embedding_library_available()
    embedding_status = EmbeddingModelStatus(
        status="up" if library_available else "down",
        model_name=settings.embedding_model_name,
        library_available=library_available,
        detail=None if library_available else "sentence-transformers is not installed",
    )

    return SystemStatusResponse(
        backend=backend,
        vespa=vespa_status,
        embedding_model=embedding_status,
        queries_executed=query_log.count(),
        timestamp=utc_now(),
    )
