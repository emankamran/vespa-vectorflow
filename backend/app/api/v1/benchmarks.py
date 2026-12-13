"""Benchmark endpoints (SRS FR-08): latency measurement runs."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, status

from app.api.deps import get_benchmark_service
from app.schemas.benchmarks import (
    BenchmarkListResponse,
    BenchmarkRunAccepted,
    BenchmarkRunRequest,
    BenchmarkSummary,
)
from app.services.benchmark_service import BenchmarkService

router = APIRouter(tags=["benchmarks"])


@router.post(
    "/benchmarks/run",
    response_model=BenchmarkRunAccepted,
    status_code=status.HTTP_202_ACCEPTED,
)
async def run_benchmark(
    request: BenchmarkRunRequest,
    background: BackgroundTasks,
    service: Annotated[BenchmarkService, Depends(get_benchmark_service)],
) -> BenchmarkRunAccepted:
    """Schedule a latency benchmark (202): warmup queries, then N measured
    queries at the chosen concurrency — real end-to-end timings."""
    benchmark_id = service.start(request)
    background.add_task(service.execute, benchmark_id)
    return BenchmarkRunAccepted(
        benchmark_id=benchmark_id,
        status="running",
        detail="Benchmark scheduled; poll GET /benchmarks/{id} for stats.",
    )


@router.get("/benchmarks", response_model=BenchmarkListResponse)
async def list_benchmarks(
    service: Annotated[BenchmarkService, Depends(get_benchmark_service)],
    limit: int = 50,
) -> BenchmarkListResponse:
    return BenchmarkListResponse(benchmarks=service.list(limit=limit))


@router.get("/benchmarks/{benchmark_id}", response_model=BenchmarkSummary)
async def get_benchmark(
    benchmark_id: str,
    service: Annotated[BenchmarkService, Depends(get_benchmark_service)],
) -> BenchmarkSummary:
    return service.get(benchmark_id)
