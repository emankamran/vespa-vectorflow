"""SQLite bootstrap for application metadata.

Vespa is the source of truth for documents and embeddings; this database only
holds experiment metadata, judgments, benchmarks and job state (SRS §6.7).
DDL is plain SQL so a later PostgreSQL migration is straightforward.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS ingestion_jobs (
    id           TEXT PRIMARY KEY,
    filename     TEXT NOT NULL,
    status       TEXT NOT NULL CHECK (status IN ('pending', 'processing', 'indexed', 'failed', 'duplicate')),
    error        TEXT,
    content_hash TEXT,
    document_id  TEXT,
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS queries (
    id              TEXT PRIMARY KEY,
    dataset_version TEXT NOT NULL,
    query_text      TEXT NOT NULL,
    created_at      TEXT NOT NULL
);

-- Relevance judgments: grade 0-3; only rows that exist are "judged" —
-- absence of a row is NOT an implicit grade-0 (SRS FR-07).
CREATE TABLE IF NOT EXISTS judgments (
    id               TEXT PRIMARY KEY,
    query_id         TEXT NOT NULL,
    document_id      TEXT NOT NULL,
    relevance_grade  INTEGER NOT NULL CHECK (relevance_grade BETWEEN 0 AND 3),
    judgment_source  TEXT NOT NULL,
    UNIQUE (query_id, document_id)
);

CREATE TABLE IF NOT EXISTS experiments (
    id                 TEXT PRIMARY KEY,
    name               TEXT NOT NULL,
    description        TEXT,
    dataset_version    TEXT NOT NULL,
    embedding_model    TEXT NOT NULL,
    retrieval_strategy TEXT NOT NULL,
    ranking_profile    TEXT NOT NULL,
    configuration      TEXT NOT NULL,
    status             TEXT NOT NULL,
    created_at         TEXT NOT NULL,
    completed_at       TEXT
);

CREATE TABLE IF NOT EXISTS evaluations (
    id              TEXT PRIMARY KEY,
    experiment_id   TEXT,
    name            TEXT,
    dataset_version TEXT NOT NULL,
    embedding_model TEXT NOT NULL,
    retrieval_strategy TEXT NOT NULL,
    ranking_profile TEXT NOT NULL,
    parameters      TEXT NOT NULL DEFAULT '{}',
    result_limit    INTEGER NOT NULL,
    k               INTEGER NOT NULL,
    metrics         TEXT NOT NULL,
    status          TEXT NOT NULL,
    error           TEXT,
    created_at      TEXT NOT NULL,
    completed_at    TEXT
);

CREATE TABLE IF NOT EXISTS evaluation_results (
    id                 TEXT PRIMARY KEY,
    evaluation_id      TEXT NOT NULL,
    query_id           TEXT NOT NULL,
    retrieved_ids      TEXT NOT NULL,
    ranking_scores     TEXT NOT NULL,
    precision_at_k     REAL NOT NULL,
    recall_at_k        REAL NOT NULL,
    reciprocal_rank    REAL NOT NULL,
    ndcg_at_k          REAL NOT NULL,
    map_at_k           REAL NOT NULL,
    hit_rate_at_k      REAL NOT NULL,
    judged_coverage    REAL NOT NULL,
    latency_ms         REAL NOT NULL,
    UNIQUE (evaluation_id, query_id)
);

CREATE TABLE IF NOT EXISTS benchmarks (
    id                 TEXT PRIMARY KEY,
    strategy           TEXT NOT NULL,
    ranking_profile    TEXT NOT NULL,
    dataset_version    TEXT NOT NULL DEFAULT 'techdocs-v1',
    parameters         TEXT NOT NULL DEFAULT '{}',
    result_limit       INTEGER NOT NULL DEFAULT 10,
    query_count        INTEGER NOT NULL,
    concurrency        INTEGER NOT NULL,
    warmup_count       INTEGER NOT NULL,
    stats              TEXT NOT NULL,
    environment        TEXT NOT NULL,
    status             TEXT NOT NULL,
    error              TEXT,
    created_at         TEXT NOT NULL,
    completed_at       TEXT
);

CREATE TABLE IF NOT EXISTS query_log (
    id          TEXT PRIMARY KEY,
    query_text  TEXT NOT NULL,
    strategy    TEXT NOT NULL,
    profile     TEXT,
    latency_ms  REAL NOT NULL,
    created_at  TEXT NOT NULL
);
"""

EXPECTED_TABLES = (
    "ingestion_jobs",
    "queries",
    "judgments",
    "experiments",
    "evaluations",
    "evaluation_results",
    "benchmarks",
    "query_log",
)


def connect(db_path: str) -> sqlite3.Connection:
    """Open a connection with WAL + foreign keys enabled."""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db(db_path: str) -> None:
    """Create the parent directory and all tables if missing (idempotent),
    then apply any light migrations (e.g. CHECK constraint updates)."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = connect(str(path))
    try:
        conn.executescript(SCHEMA_SQL)
        if _jobs_constraint_outdated(conn):
            _rebuild_ingestion_jobs(conn)
        _add_missing_columns(conn)
        conn.commit()
    finally:
        conn.close()


def _jobs_constraint_outdated(conn: sqlite3.Connection) -> bool:
    """True when ingestion_jobs predates the 'duplicate' status."""
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='ingestion_jobs'"
    ).fetchone()
    if row is None:
        return False  # table just created with the current schema
    return "'duplicate'" not in (row["sql"] or "")


def _rebuild_ingestion_jobs(conn: sqlite3.Connection) -> None:
    """SQLite cannot alter CHECK constraints — rebuild and copy the table."""
    conn.executescript(
        """
        ALTER TABLE ingestion_jobs RENAME TO ingestion_jobs_old;
        CREATE TABLE ingestion_jobs (
            id           TEXT PRIMARY KEY,
            filename     TEXT NOT NULL,
            status       TEXT NOT NULL CHECK (status IN ('pending', 'processing', 'indexed', 'failed', 'duplicate')),
            error        TEXT,
            content_hash TEXT,
            document_id  TEXT,
            created_at   TEXT NOT NULL,
            updated_at   TEXT NOT NULL
        );
        INSERT INTO ingestion_jobs
            SELECT id, filename, status, error, content_hash, document_id,
                   created_at, updated_at
            FROM ingestion_jobs_old;
        DROP TABLE ingestion_jobs_old;
        """
    )


# Columns added after the first release; existing databases gain them via
# ALTER TABLE (SQLite cannot add a column with a constraint rebuild here,
# so defaults mirror the fresh-install DDL).
_ADDED_COLUMNS = {
    "evaluations": {
        "name": "TEXT",
        "parameters": "TEXT NOT NULL DEFAULT '{}'",
        "k": "INTEGER NOT NULL DEFAULT 10",
        "error": "TEXT",
    },
    "evaluation_results": {
        "map_at_k": "REAL NOT NULL DEFAULT 0",
        "hit_rate_at_k": "REAL NOT NULL DEFAULT 0",
    },
    "benchmarks": {
        "dataset_version": "TEXT NOT NULL DEFAULT 'techdocs-v1'",
        "parameters": "TEXT NOT NULL DEFAULT '{}'",
        "result_limit": "INTEGER NOT NULL DEFAULT 10",
        "error": "TEXT",
        "completed_at": "TEXT",
    },
}


def _add_missing_columns(conn: sqlite3.Connection) -> None:
    for table, columns in _ADDED_COLUMNS.items():
        existing = {
            row["name"]
            for row in conn.execute(f"PRAGMA table_info({table})").fetchall()
        }
        for column, ddl_type in columns.items():
            if column not in existing:
                conn.execute(
                    f"ALTER TABLE {table} ADD COLUMN {column} {ddl_type}"
                )
