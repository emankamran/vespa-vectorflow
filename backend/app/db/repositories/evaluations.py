"""Repositories for evaluation data: dataset queries, judgments, runs, results.

Vespa remains the source of truth for documents; these tables hold the
evaluation metadata (SRS §6.7). Absence of a judgment row is NOT an
implicit grade-0 (SRS FR-07) — consumers must treat missing rows as
UNJUDGED, which is exactly what the mapping API below preserves.
"""

from __future__ import annotations

import json
import sqlite3
import typing
import uuid
from collections.abc import Iterable, Sequence
from datetime import datetime, timezone
from typing import Any

from app.db.database import connect


def _now() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


def _uuid() -> str:
    return uuid.uuid4().hex


class DatasetQueryRepository:
    """Evaluation queries (id, dataset_version, text)."""

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path

    def seed_batch(
        self, queries: Iterable[tuple[str, str]], dataset_version: str
    ) -> int:
        """Insert (query_id, text) pairs idempotently; returns rows added."""
        conn = connect(self._db_path)
        try:
            before = self._count(conn)
            conn.executemany(
                "INSERT OR IGNORE INTO queries "
                "(id, dataset_version, query_text, created_at) "
                "VALUES (?, ?, ?, ?)",
                [(qid, dataset_version, text, _now()) for qid, text in queries],
            )
            conn.commit()
            return self._count(conn) - before
        finally:
            conn.close()

    def list_by_version(self, dataset_version: str) -> list[sqlite3.Row]:
        conn = connect(self._db_path)
        try:
            return conn.execute(
                "SELECT * FROM queries WHERE dataset_version = ? "
                "ORDER BY id",
                (dataset_version,),
            ).fetchall()
        finally:
            conn.close()

    def count(self, dataset_version: str | None = None) -> int:
        conn = connect(self._db_path)
        try:
            return self._count(conn, dataset_version)
        finally:
            conn.close()

    def _count(
        self, conn: sqlite3.Connection, dataset_version: str | None = None
    ) -> int:
        if dataset_version is None:
            row = conn.execute("SELECT COUNT(*) AS n FROM queries").fetchone()
        else:
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM queries WHERE dataset_version = ?",
                (dataset_version,),
            ).fetchone()
        return int(row["n"]) if row is not None else 0


class JudgmentRepository:
    """Graded relevance judgments (0-3) with explicit judgment_source."""

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path

    def add_batch(
        self,
        judgments: Iterable[tuple[str, str, int]],
        judgment_source: str,
    ) -> int:
        """Insert (query_id, document_id, grade) rows; existing pairs are
        updated (latest grading wins), others ignored. Returns rows touched."""
        conn = connect(self._db_path)
        try:
            before = conn.total_changes
            conn.executemany(
                "INSERT INTO judgments "
                "(id, query_id, document_id, relevance_grade, judgment_source) "
                "VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT (query_id, document_id) DO UPDATE SET "
                "relevance_grade = excluded.relevance_grade, "
                "judgment_source = excluded.judgment_source",
                [
                    (_uuid(), query_id, doc_id, grade, judgment_source)
                    for query_id, doc_id, grade in judgments
                ],
            )
            conn.commit()
            return conn.total_changes - before
        finally:
            conn.close()

    def grade_map_for_queries(
        self, query_ids: Sequence[str]
    ) -> dict[str, dict[str, int]]:
        """{query_id: {document_id: grade}} — documents absent from an inner
        dict are UNJUDGED for that query (never grade-0 by omission)."""
        if not query_ids:
            return {}
        placeholders = ", ".join("?" for _ in query_ids)
        conn = connect(self._db_path)
        try:
            rows = conn.execute(
                f"SELECT query_id, document_id, relevance_grade "
                f"FROM judgments WHERE query_id IN ({placeholders})",
                query_ids,
            ).fetchall()
        finally:
            conn.close()
        result: dict[str, dict[str, int]] = {qid: {} for qid in query_ids}
        for row in rows:
            result[row["query_id"]][row["document_id"]] = int(
                row["relevance_grade"]
            )
        return result

    def count(self) -> int:
        conn = connect(self._db_path)
        try:
            row = conn.execute("SELECT COUNT(*) AS n FROM judgments").fetchone()
        finally:
            conn.close()
        return int(row["n"]) if row is not None else 0


class EvaluationRepository:
    """Evaluation runs (one per strategy/profile/parameter configuration)."""

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path

    def create(
        self,
        *,
        name: str | None,
        dataset_version: str,
        embedding_model: str,
        retrieval_strategy: str,
        ranking_profile: str,
        parameters: dict[str, Any],
        result_limit: int,
        k: int,
        experiment_id: str | None = None,
    ) -> str:
        evaluation_id = _uuid()
        conn = connect(self._db_path)
        try:
            conn.execute(
                "INSERT INTO evaluations "
                "(id, experiment_id, name, dataset_version, embedding_model, "
                "retrieval_strategy, ranking_profile, parameters, "
                "result_limit, k, metrics, status, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    evaluation_id,
                    experiment_id,
                    name,
                    dataset_version,
                    embedding_model,
                    retrieval_strategy,
                    ranking_profile,
                    json.dumps(parameters),
                    result_limit,
                    k,
                    "{}",
                    "running",
                    _now(),
                ),
            )
            conn.commit()
        finally:
            conn.close()
        return evaluation_id

    def complete(self, evaluation_id: str, metrics: dict[str, float]) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "UPDATE evaluations SET metrics = ?, status = 'completed', "
                "completed_at = ? WHERE id = ?",
                (json.dumps(metrics), _now(), evaluation_id),
            )
            conn.commit()
        finally:
            conn.close()

    def fail(self, evaluation_id: str, error: str) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "UPDATE evaluations SET status = 'failed', error = ?, "
                "completed_at = ? WHERE id = ?",
                (error, _now(), evaluation_id),
            )
            conn.commit()
        finally:
            conn.close()

    def get(self, evaluation_id: str) -> sqlite3.Row | None:
        conn = connect(self._db_path)
        try:
            return conn.execute(
                "SELECT * FROM evaluations WHERE id = ?", (evaluation_id,)
            ).fetchone()
        finally:
            conn.close()

    def list(self, limit: int = 50) -> list[sqlite3.Row]:
        conn = connect(self._db_path)
        try:
            return conn.execute(
                "SELECT * FROM evaluations ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        finally:
            conn.close()

    def list_by_experiment(
        self, experiment_id: str
    ) -> "typing.List[sqlite3.Row]":
        conn = connect(self._db_path)
        try:
            return conn.execute(
                "SELECT * FROM evaluations WHERE experiment_id = ? "
                "ORDER BY created_at DESC",
                (experiment_id,),
            ).fetchall()
        finally:
            conn.close()


class ExperimentRepository:
    """Saved retrieval configurations (SRS FR-06)."""

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path

    def create(
        self,
        *,
        name: str,
        description: str | None,
        dataset_version: str,
        embedding_model: str,
        retrieval_strategy: str,
        ranking_profile: str,
        parameters: dict[str, Any],
        result_limit: int,
        k: int,
    ) -> str:
        experiment_id = _uuid()
        conn = connect(self._db_path)
        try:
            conn.execute(
                "INSERT INTO experiments "
                "(id, name, description, dataset_version, embedding_model, "
                "retrieval_strategy, ranking_profile, configuration, status, "
                "created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    experiment_id,
                    name,
                    description,
                    dataset_version,
                    embedding_model,
                    retrieval_strategy,
                    ranking_profile,
                    json.dumps(
                        {
                            "parameters": parameters,
                            "limit": result_limit,
                            "k": k,
                        }
                    ),
                    "created",
                    _now(),
                ),
            )
            conn.commit()
        finally:
            conn.close()
        return experiment_id

    def get(self, experiment_id: str) -> sqlite3.Row | None:
        conn = connect(self._db_path)
        try:
            return conn.execute(
                "SELECT * FROM experiments WHERE id = ?", (experiment_id,)
            ).fetchone()
        finally:
            conn.close()

    def list(self, limit: int = 50) -> list[sqlite3.Row]:
        conn = connect(self._db_path)
        try:
            return conn.execute(
                "SELECT * FROM experiments ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        finally:
            conn.close()


class EvaluationResultRepository:
    """Per-query metric rows of one evaluation run."""

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path

    def add_batch(
        self, evaluation_id: str, rows: Sequence[dict[str, Any]]
    ) -> None:
        conn = connect(self._db_path)
        try:
            conn.executemany(
                "INSERT INTO evaluation_results "
                "(id, evaluation_id, query_id, retrieved_ids, "
                "ranking_scores, precision_at_k, recall_at_k, "
                "reciprocal_rank, ndcg_at_k, map_at_k, hit_rate_at_k, "
                "judged_coverage, latency_ms) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        _uuid(),
                        evaluation_id,
                        row["query_id"],
                        json.dumps(row["retrieved_ids"]),
                        json.dumps(row["ranking_scores"]),
                        row["metrics"]["precision_at_k"],
                        row["metrics"]["recall_at_k"],
                        row["metrics"]["reciprocal_rank"],
                        row["metrics"]["ndcg_at_k"],
                        row["metrics"]["map_at_k"],
                        row["metrics"]["hit_rate_at_k"],
                        row["metrics"]["judged_coverage_at_k"],
                        row["latency_ms"],
                    )
                    for row in rows
                ],
            )
            conn.commit()
        finally:
            conn.close()

    def list_for_evaluation(self, evaluation_id: str) -> list[sqlite3.Row]:
        conn = connect(self._db_path)
        try:
            return conn.execute(
                "SELECT er.*, q.query_text FROM evaluation_results er "
                "JOIN queries q ON q.id = er.query_id "
                "WHERE er.evaluation_id = ? ORDER BY er.query_id",
                (evaluation_id,),
            ).fetchall()
        finally:
            conn.close()
