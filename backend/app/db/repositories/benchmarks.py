"""Benchmark run repository (SRS FR-08: performance measurement)."""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any

from app.db.database import connect


def _now() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


def _uuid() -> str:
    return uuid.uuid4().hex


class BenchmarkRepository:
    def __init__(self, db_path: str) -> None:
        self._db_path = db_path

    def create(
        self,
        *,
        strategy: str,
        ranking_profile: str,
        dataset_version: str,
        parameters: dict[str, Any],
        result_limit: int,
        query_count: int,
        concurrency: int,
        warmup_count: int,
        environment: dict[str, Any],
    ) -> str:
        benchmark_id = _uuid()
        conn = connect(self._db_path)
        try:
            conn.execute(
                "INSERT INTO benchmarks "
                "(id, strategy, ranking_profile, dataset_version, "
                "parameters, result_limit, "
                "query_count, concurrency, warmup_count, stats, environment, "
                "status, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    benchmark_id,
                    strategy,
                    ranking_profile,
                    dataset_version,
                    json.dumps(parameters),
                    result_limit,
                    query_count,
                    concurrency,
                    warmup_count,
                    "{}",
                    json.dumps(environment),
                    "running",
                    _now(),
                ),
            )
            conn.commit()
        finally:
            conn.close()
        return benchmark_id

    def complete(self, benchmark_id: str, stats: dict[str, Any]) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "UPDATE benchmarks SET stats = ?, status = 'completed', "
                "completed_at = ? WHERE id = ?",
                (json.dumps(stats), _now(), benchmark_id),
            )
            conn.commit()
        finally:
            conn.close()

    def fail(self, benchmark_id: str, error: str) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "UPDATE benchmarks SET status = 'failed', error = ?, "
                "completed_at = ? WHERE id = ?",
                (error, _now(), benchmark_id),
            )
            conn.commit()
        finally:
            conn.close()

    def get(self, benchmark_id: str) -> sqlite3.Row | None:
        conn = connect(self._db_path)
        try:
            return conn.execute(
                "SELECT * FROM benchmarks WHERE id = ?", (benchmark_id,)
            ).fetchone()
        finally:
            conn.close()

    def list(self, limit: int = 50) -> list[sqlite3.Row]:
        conn = connect(self._db_path)
        try:
            return conn.execute(
                "SELECT * FROM benchmarks ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        finally:
            conn.close()
