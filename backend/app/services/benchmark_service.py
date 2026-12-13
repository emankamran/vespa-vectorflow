"""Latency benchmark runner (SRS FR-08).

Measures REAL end-to-end search latency: each sample is a full
embed-where-needed + Vespa query round trip through the same search path
the API uses. Warmup queries run first and are excluded from the
distribution (cold start is a separate, honestly-reported number). All
samples are measured client-side with time.perf_counter — no number in the
stats is estimated or fabricated.
"""

from __future__ import annotations

import asyncio
import json
import logging
import platform
import sys
import time
from typing import Any

from app.core.errors import NotFoundError, ValidationError
from app.db.repositories.benchmarks import BenchmarkRepository
from app.db.repositories.evaluations import DatasetQueryRepository
from app.schemas.benchmarks import BenchmarkRunRequest
from app.services.search_service import SearchService
from app.schemas.search import RankingParameters, SearchRequest

logger = logging.getLogger(__name__)


def _percentile(sorted_values: list[float], fraction: float) -> float:
    """Nearest-rank percentile on an already-sorted list."""
    if not sorted_values:
        return 0.0
    rank = max(1, min(len(sorted_values), int(fraction * len(sorted_values))))
    return sorted_values[rank - 1]


class BenchmarkService:
    def __init__(
        self,
        search_service: SearchService,
        queries_repo: DatasetQueryRepository,
        benchmarks_repo: BenchmarkRepository,
        settings: Any,
    ) -> None:
        self._search = search_service
        self._queries_repo = queries_repo
        self._benchmarks_repo = benchmarks_repo
        self._settings = settings

    # ------------------------------------------------------------- running

    def start(self, request: BenchmarkRunRequest) -> str:
        """Validate and persist the benchmark configuration; returns the id
        (status 'running'). Execution happens in `execute`."""
        profile, parameters = self._search.resolve_configuration(
            request.strategy, request.ranking_profile, request.parameters
        )
        queries = self._queries_repo.list_by_version(request.dataset_version)
        if not queries:
            raise ValidationError(
                f"No evaluation queries seeded for dataset version "
                f"'{request.dataset_version}'",
                detail="Seed the dataset first (python -m app.cli "
                "seed-dataset).",
            )
        if request.query_count + request.warmup_count > len(queries):
            # Repeating queries is fine for latency measurement; note it.
            logger.info(
                "benchmark repeats queries: %d available, %d requested",
                len(queries),
                request.query_count + request.warmup_count,
            )
        environment = {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "embedding_model": self._settings.embedding_model_name,
            "vespa_query_url": self._settings.vespa_query_url,
            "dataset_version": request.dataset_version,
        }
        return self._benchmarks_repo.create(
            strategy=request.strategy,
            ranking_profile=profile,
            dataset_version=request.dataset_version,
            parameters=parameters,
            result_limit=request.limit,
            query_count=request.query_count,
            concurrency=request.concurrency,
            warmup_count=request.warmup_count,
            environment=environment,
        )

    async def execute(self, benchmark_id: str) -> None:
        row = self._benchmarks_repo.get(benchmark_id)
        if row is None:
            raise NotFoundError(f"Benchmark '{benchmark_id}' not found")
        try:
            await self._run(benchmark_id, row)
        except Exception as exc:  # noqa: BLE001 — record, never crash the app
            logger.exception("benchmark %s failed", benchmark_id)
            self._benchmarks_repo.fail(benchmark_id, str(exc))

    async def _run(self, benchmark_id: str, row: Any) -> None:
        queries = self._queries_repo.list_by_version(row["dataset_version"])
        texts = [q["query_text"] for q in queries]
        parameters = RankingParameters(
            **(json.loads(row["parameters"] or "{}"))
        )
        request_base = {
            "strategy": row["strategy"],
            "ranking_profile": row["ranking_profile"],
            "parameters": parameters,
            "limit": row["result_limit"],
        }

        async def one_query(text: str) -> float:
            request = SearchRequest(query=text, **request_base)
            started = time.perf_counter()
            await self._search.search(request)
            return (time.perf_counter() - started) * 1000.0

        # Warmup (unmeasured): pay model load + engine caches upfront.
        warmup_count = int(row["warmup_count"])
        for index in range(warmup_count):
            await one_query(texts[index % len(texts)])

        query_count = int(row["query_count"])
        concurrency = int(row["concurrency"])
        semaphore = asyncio.Semaphore(concurrency)

        async def measured(index: int) -> float:
            async with semaphore:
                return await one_query(texts[index % len(texts)])

        wall_started = time.perf_counter()
        latencies = await asyncio.gather(
            *[measured(index) for index in range(query_count)]
        )
        wall_seconds = time.perf_counter() - wall_started

        sorted_latencies = sorted(latencies)
        count = len(sorted_latencies)
        stats = {
            "count": count,
            "concurrency": concurrency,
            "mean_ms": round(sum(sorted_latencies) / count, 1),
            "p50_ms": round(_percentile(sorted_latencies, 0.50), 1),
            "p90_ms": round(_percentile(sorted_latencies, 0.90), 1),
            "p95_ms": round(_percentile(sorted_latencies, 0.95), 1),
            "p99_ms": round(_percentile(sorted_latencies, 0.99), 1),
            "min_ms": round(sorted_latencies[0], 1),
            "max_ms": round(sorted_latencies[-1], 1),
            "wall_seconds": round(wall_seconds, 2),
            "throughput_qps": round(count / wall_seconds, 2),
        }
        self._benchmarks_repo.complete(benchmark_id, stats)

    # ------------------------------------------------------------- reading

    def get(self, benchmark_id: str) -> Any:
        row = self._benchmarks_repo.get(benchmark_id)
        if row is None:
            raise NotFoundError(f"Benchmark '{benchmark_id}' not found")
        return self._summary_from_row(row)

    def list(self, limit: int = 50) -> list[Any]:
        return [
            self._summary_from_row(row)
            for row in self._benchmarks_repo.list(limit)
        ]

    @staticmethod
    def _summary_from_row(row: Any) -> Any:
        from app.schemas.benchmarks import BenchmarkSummary

        return BenchmarkSummary(
            id=row["id"],
            strategy=row["strategy"],
            ranking_profile=row["ranking_profile"],
            parameters=json.loads(row["parameters"] or "{}"),
            result_limit=row["result_limit"],
            query_count=row["query_count"],
            concurrency=row["concurrency"],
            warmup_count=row["warmup_count"],
            stats=json.loads(row["stats"] or "{}"),
            environment=json.loads(row["environment"] or "{}"),
            status=row["status"],
            error=row["error"],
            created_at=row["created_at"],
            completed_at=row["completed_at"],
        )
