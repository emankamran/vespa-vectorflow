"""FastAPI dependency providers (overridable in tests)."""

from __future__ import annotations

from fastapi import Request

from app.core.config import Settings, get_settings
from app.db.repositories.evaluations import (
    DatasetQueryRepository,
    EvaluationRepository,
    EvaluationResultRepository,
    JudgmentRepository,
)
from app.db.repositories.query_log import QueryLogRepository
from app.services.benchmark_service import BenchmarkService
from app.services.document_service import DocumentService
from app.services.evaluation_service import EvaluationService
from app.services.experiment_service import ExperimentService
from app.services.search_service import SearchService
from app.services.vespa_client import VespaClient


def get_app_settings() -> Settings:
    return get_settings()


def get_vespa(request: Request) -> VespaClient:
    """Return the app-scoped Vespa client created during startup."""
    vespa: VespaClient = request.app.state.vespa
    return vespa


def get_document_service(request: Request) -> DocumentService:
    """Return the app-scoped document service created during startup."""
    service: DocumentService = request.app.state.document_service
    return service


def get_search_service(request: Request) -> SearchService:
    """Return the app-scoped search service created during startup."""
    service: SearchService = request.app.state.search_service
    return service


def get_query_log(request: Request) -> QueryLogRepository:
    """Return the app-scoped query log repository created during startup."""
    query_log: QueryLogRepository = request.app.state.query_log
    return query_log


def get_evaluation_service(request: Request) -> EvaluationService:
    """Return the app-scoped evaluation service created during startup."""
    service: EvaluationService = request.app.state.evaluation_service
    return service


def get_dataset_queries_repo(request: Request) -> DatasetQueryRepository:
    repo: DatasetQueryRepository = request.app.state.dataset_queries_repo
    return repo


def get_judgments_repo(request: Request) -> JudgmentRepository:
    repo: JudgmentRepository = request.app.state.judgments_repo
    return repo


def get_experiment_service(request: Request) -> ExperimentService:
    """Return the app-scoped experiment service created during startup."""
    service: ExperimentService = request.app.state.experiment_service
    return service


def get_benchmark_service(request: Request) -> BenchmarkService:
    """Return the app-scoped benchmark service created during startup."""
    service: BenchmarkService = request.app.state.benchmark_service
    return service
