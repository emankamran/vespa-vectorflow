"""Benchmark service tests: real repositories, fake search latency.

The fake search sleeps a known duration per call so the percentile math
can be asserted against real measured behavior (of the service, not of
Vespa — the live numbers come from integration/manual runs).
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app.core.errors import ValidationError
from app.db.database import init_db
from app.db.repositories.benchmarks import BenchmarkRepository
from app.db.repositories.evaluations import DatasetQueryRepository
from app.schemas.benchmarks import BenchmarkRunRequest
from app.schemas.search import SearchRequest
from app.services.benchmark_service import BenchmarkService

DATASET_VERSION = "test-v1"


class FakeSearchService:
    def __init__(self, delay_s: float = 0.01) -> None:
        self._delay_s = delay_s
        self.calls = 0

    def resolve_configuration(
        self, strategy: str, profile: object, parameters: object
    ) -> tuple[str, dict[str, float]]:
        return "bm25_only", {}

    async def search(self, request: SearchRequest) -> Any:
        self.calls += 1
        await asyncio.sleep(self._delay_s)
        return request


@pytest.fixture()
def service(tmp_path: Path) -> Iterator[tuple[BenchmarkService, FakeSearchService]]:
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    queries_repo = DatasetQueryRepository(db_path)
    queries_repo.seed_batch(
        [(f"q{i:02d}", f"query {i}") for i in range(1, 11)], DATASET_VERSION
    )
    fake_search = FakeSearchService(delay_s=0.005)
    benchmark_service = BenchmarkService(
        search_service=fake_search,  # type: ignore[arg-type]
        queries_repo=queries_repo,
        benchmarks_repo=BenchmarkRepository(db_path),
        settings=type(
            "S",
            (),
            {"embedding_model_name": "all-MiniLM-L6-v2",
             "vespa_query_url": "http://fake:8080"},
        )(),
    )
    yield benchmark_service, fake_search


async def test_benchmark_runs_warmup_then_measured(
    service: tuple[BenchmarkService, FakeSearchService],
) -> None:
    benchmark_service, fake_search = service
    benchmark_id = benchmark_service.start(
        BenchmarkRunRequest(
            strategy="lexical",
            query_count=6,
            concurrency=2,
            warmup_count=2,
            dataset_version=DATASET_VERSION,
        )
    )
    await benchmark_service.execute(benchmark_id)

    detail = benchmark_service.get(benchmark_id)
    # warmup (2) + measured (6) queries all went through the search path
    assert fake_search.calls == 8
    assert detail.status == "completed"
    stats = detail.stats
    assert stats["count"] == 6
    assert stats["concurrency"] == 2
    # measured latencies are real timings of the fake's 5ms sleep
    assert stats["min_ms"] >= 5.0
    assert stats["p50_ms"] >= stats["min_ms"]
    assert stats["p99_ms"] >= stats["p95_ms"] >= stats["p90_ms"] >= stats["p50_ms"]
    assert stats["throughput_qps"] > 0
    # environment provenance is recorded
    assert detail.environment["embedding_model"] == "all-MiniLM-L6-v2"
    assert detail.environment["python"]


def test_start_rejects_unseeded_dataset(
    service: tuple[BenchmarkService, FakeSearchService],
) -> None:
    benchmark_service, _ = service
    with pytest.raises(ValidationError):
        benchmark_service.start(
            BenchmarkRunRequest(strategy="lexical", dataset_version="nope")
        )


async def test_benchmark_records_failure(
    service: tuple[BenchmarkService, FakeSearchService],
) -> None:
    benchmark_service, fake_search = service
    benchmark_id = benchmark_service.start(
        BenchmarkRunRequest(strategy="lexical", dataset_version=DATASET_VERSION)
    )

    async def boom(request: SearchRequest) -> Any:
        raise RuntimeError("vespa exploded")

    fake_search.search = boom  # type: ignore[method-assign]
    await benchmark_service.execute(benchmark_id)

    detail = benchmark_service.get(benchmark_id)
    assert detail.status == "failed"
    assert "vespa exploded" in (detail.error or "")


def test_list_benchmarks(service: tuple[BenchmarkService, FakeSearchService]) -> None:
    benchmark_service, _ = service
    assert benchmark_service.list() == []
    benchmark_service.start(
        BenchmarkRunRequest(strategy="lexical", dataset_version=DATASET_VERSION)
    )
    assert len(benchmark_service.list()) == 1
