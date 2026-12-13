"""SearchLab backend — FastAPI application factory.

All routers are mounted under /api/v1. The app-scoped Vespa client and the
SQLite metadata store are initialized in the lifespan handler.
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

import anyio
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import deps
from app.api.v1 import (
    benchmarks,
    documents,
    evaluations,
    experiments,
    health,
    search,
    system,
)
from app.core.config import Settings, get_settings
from app.core.errors import register_error_handlers
from app.db.database import init_db
from app.db.repositories.benchmarks import BenchmarkRepository
from app.db.repositories.evaluations import (
    DatasetQueryRepository,
    EvaluationRepository,
    EvaluationResultRepository,
    ExperimentRepository,
    JudgmentRepository,
)
from app.db.repositories.jobs import JobRepository
from app.db.repositories.query_log import QueryLogRepository
from app.services.benchmark_service import BenchmarkService
from app.services.document_service import DocumentService
from app.services.embeddings import EmbeddingService
from app.services.evaluation_service import EvaluationService
from app.services.experiment_service import ExperimentService
from app.services.search_service import SearchService
from app.services.vespa_client import VespaClient

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = get_settings()
    init_db(settings.sqlite_path)
    logger.info("SQLite metadata store ready at %s", settings.sqlite_path)
    app.state.vespa = VespaClient(
        base_url=settings.vespa_query_url,
        namespace=settings.vespa_namespace,
        doc_type=settings.vespa_doc_type,
        timeout_s=settings.vespa_timeout_s,
    )
    embedder = EmbeddingService(settings.embedding_model_name)
    jobs = JobRepository(settings.sqlite_path)
    query_log = QueryLogRepository(settings.sqlite_path)
    app.state.query_log = query_log
    app.state.document_service = DocumentService(
        vespa=app.state.vespa,
        embedder=embedder,
        jobs=jobs,
        settings=settings,
    )
    app.state.search_service = SearchService(
        vespa=app.state.vespa,
        embedder=embedder,
        query_log=query_log,
        settings=settings,
    )
    dataset_queries_repo = DatasetQueryRepository(settings.sqlite_path)
    judgments_repo = JudgmentRepository(settings.sqlite_path)
    evaluations_repo = EvaluationRepository(settings.sqlite_path)
    evaluation_results_repo = EvaluationResultRepository(settings.sqlite_path)
    app.state.dataset_queries_repo = dataset_queries_repo
    app.state.judgments_repo = judgments_repo
    app.state.evaluation_service = EvaluationService(
        search_service=app.state.search_service,
        queries_repo=dataset_queries_repo,
        judgments_repo=judgments_repo,
        evaluations_repo=evaluations_repo,
        results_repo=evaluation_results_repo,
        embedding_model=settings.embedding_model_name,
    )
    app.state.experiment_service = ExperimentService(
        experiments_repo=ExperimentRepository(settings.sqlite_path),
        evaluation_service=app.state.evaluation_service,
        search_service=app.state.search_service,
        embedding_model=settings.embedding_model_name,
    )
    app.state.benchmark_service = BenchmarkService(
        search_service=app.state.search_service,
        queries_repo=dataset_queries_repo,
        benchmarks_repo=BenchmarkRepository(settings.sqlite_path),
        settings=settings,
    )

    # Warm the embedding model at startup so the first real query does not
    # pay the (measured ~150s on this VM) model-load latency.
    async def _warm_embeddings() -> None:
        try:
            await anyio.to_thread.run_sync(embedder.embed_query, "warmup")
            logger.info("embedding model loaded (warm)")
        except Exception as exc:  # noqa: BLE001 — warmup must never block startup
            logger.warning("embedding model warmup failed: %s", exc)

    asyncio.create_task(_warm_embeddings())
    logger.info("Vespa client initialised for %s", settings.vespa_query_url)
    yield
    await app.state.vespa.aclose()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=f"{settings.app_name} Backend",
        version=settings.app_version,
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register_error_handlers(app)

    app.include_router(health.router, prefix="/api/v1")
    app.include_router(system.router, prefix="/api/v1")
    app.include_router(documents.router, prefix="/api/v1")
    app.include_router(search.router, prefix="/api/v1")
    app.include_router(evaluations.router, prefix="/api/v1")
    app.include_router(experiments.router, prefix="/api/v1")
    app.include_router(benchmarks.router, prefix="/api/v1")
    return app


app = create_app()

# Re-exported for tests/convenience imports.
__all__ = ["app", "create_app", "deps"]
