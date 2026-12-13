"""Search query log repository (SQLite) — powers dashboard counters."""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone

from app.db.database import connect


def _now() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


class QueryLogRepository:
    def __init__(self, db_path: str) -> None:
        self._db_path = db_path

    def add(
        self,
        query_text: str,
        strategy: str,
        profile: str | None,
        latency_ms: float,
    ) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "INSERT INTO query_log (id, query_text, strategy, profile, "
                "latency_ms, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (uuid.uuid4().hex, query_text, strategy, profile,
                 latency_ms, _now()),
            )
            conn.commit()
        finally:
            conn.close()

    def count(self) -> int:
        conn = connect(self._db_path)
        try:
            row = conn.execute("SELECT COUNT(*) AS n FROM query_log").fetchone()
        finally:
            conn.close()
        return int(row["n"]) if row is not None else 0

    def recent(self, limit: int = 20) -> list[sqlite3.Row]:
        conn = connect(self._db_path)
        try:
            return conn.execute(
                "SELECT * FROM query_log ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        finally:
            conn.close()
