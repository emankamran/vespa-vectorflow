"""Ingestion job repository (SQLite)."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal

from app.db.database import connect

JobStatus = Literal["pending", "processing", "indexed", "failed", "duplicate"]
VALID_STATUSES: tuple[JobStatus, ...] = (
    "pending",
    "processing",
    "indexed",
    "failed",
    "duplicate",
)


def _now() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


@dataclass
class JobRecord:
    id: str
    filename: str
    status: JobStatus
    error: str | None
    content_hash: str | None
    document_id: str | None
    created_at: str
    updated_at: str


def _record_from_row(row: sqlite3.Row) -> JobRecord:
    return JobRecord(
        id=row["id"],
        filename=row["filename"],
        status=row["status"],
        error=row["error"],
        content_hash=row["content_hash"],
        document_id=row["document_id"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


class JobRepository:
    """SQLite-backed job store; opens a connection per operation."""

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path

    def create(self, job_id: str, filename: str, status: JobStatus = "pending",
               error: str | None = None) -> JobRecord:
        now = _now()
        conn = connect(self._db_path)
        try:
            conn.execute(
                "INSERT INTO ingestion_jobs (id, filename, status, error, "
                "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (job_id, filename, status, error, now, now),
            )
            conn.commit()
        finally:
            conn.close()
        record = JobRecord(
            id=job_id, filename=filename, status=status, error=error,
            content_hash=None, document_id=None, created_at=now, updated_at=now,
        )
        return record

    def update(self, job_id: str, status: JobStatus, error: str | None = None,
               content_hash: str | None = None,
               document_id: str | None = None) -> JobRecord | None:
        """Update status and any provided fields; returns the updated record."""
        now = _now()
        conn = connect(self._db_path)
        try:
            existing = conn.execute(
                "SELECT * FROM ingestion_jobs WHERE id = ?", (job_id,)
            ).fetchone()
            if existing is None:
                return None
            conn.execute(
                "UPDATE ingestion_jobs SET status = ?, error = ?, "
                "content_hash = COALESCE(?, content_hash), "
                "document_id = COALESCE(?, document_id), updated_at = ? "
                "WHERE id = ?",
                (
                    status,
                    error,
                    content_hash,
                    document_id,
                    now,
                    job_id,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM ingestion_jobs WHERE id = ?", (job_id,)
            ).fetchone()
        finally:
            conn.close()
        return _record_from_row(row) if row is not None else None

    def get(self, job_id: str) -> JobRecord | None:
        conn = connect(self._db_path)
        try:
            row = conn.execute(
                "SELECT * FROM ingestion_jobs WHERE id = ?", (job_id,)
            ).fetchone()
        finally:
            conn.close()
        return _record_from_row(row) if row is not None else None

    def list_recent(self, limit: int = 50) -> list[JobRecord]:
        conn = connect(self._db_path)
        try:
            rows = conn.execute(
                "SELECT * FROM ingestion_jobs ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        finally:
            conn.close()
        return [_record_from_row(row) for row in rows]

    def stats(self) -> dict[str, int]:
        """Count of jobs per status (zeros included)."""
        conn = connect(self._db_path)
        try:
            rows = conn.execute(
                "SELECT status, COUNT(*) AS n FROM ingestion_jobs "
                "GROUP BY status"
            ).fetchall()
        finally:
            conn.close()
        counts: dict[str, int] = {status: 0 for status in VALID_STATUSES}
        for row in rows:
            counts[row["status"]] = row["n"]
        return counts
