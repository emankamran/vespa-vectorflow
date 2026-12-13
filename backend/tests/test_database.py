"""SQLite bootstrap tests."""

from __future__ import annotations

import sqlite3

import pytest

from app.db.database import EXPECTED_TABLES, connect, init_db


def test_init_db_creates_all_tables(tmp_path) -> None:
    db_path = str(tmp_path / "searchlab.db")
    init_db(db_path)
    conn = connect(db_path)
    try:
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
        names = {row["name"] for row in rows}
        for table in EXPECTED_TABLES:
            assert table in names, f"missing table: {table}"
    finally:
        conn.close()


def test_init_db_is_idempotent(tmp_path) -> None:
    db_path = str(tmp_path / "searchlab.db")
    init_db(db_path)
    init_db(db_path)  # must not raise


def test_judgments_grade_constraint(tmp_path) -> None:
    db_path = str(tmp_path / "searchlab.db")
    init_db(db_path)
    conn = connect(db_path)
    try:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO judgments (id, query_id, document_id, relevance_grade, "
                "judgment_source) VALUES ('j1', 'q1', 'd1', 4, 'test')"
            )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO judgments (id, query_id, document_id, relevance_grade, "
                "judgment_source) VALUES ('j1', 'q1', 'd1', -1, 'test')"
            )
    finally:
        conn.close()


def test_ingestion_status_constraint(tmp_path) -> None:
    db_path = str(tmp_path / "searchlab.db")
    init_db(db_path)
    conn = connect(db_path)
    try:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO ingestion_jobs (id, filename, status, created_at, "
                "updated_at) VALUES ('job1', 'a.pdf', 'bogus', 'now', 'now')"
            )
    finally:
        conn.close()


def test_migration_rebuilds_jobs_table_with_duplicate_status(tmp_path) -> None:
    """A pre-'duplicate' database must be migrated by init_db."""
    db_path = str(tmp_path / "searchlab.db")
    conn = connect(db_path)
    try:
        conn.execute(
            "CREATE TABLE ingestion_jobs ("
            " id TEXT PRIMARY KEY, filename TEXT NOT NULL,"
            " status TEXT NOT NULL"
            " CHECK (status IN ('pending','processing','indexed','failed')),"
            " error TEXT, content_hash TEXT, document_id TEXT,"
            " created_at TEXT NOT NULL, updated_at TEXT NOT NULL)"
        )
        conn.execute(
            "INSERT INTO ingestion_jobs (id, filename, status, created_at, "
            "updated_at) VALUES ('j0', 'old.txt', 'indexed', 't0', 't0')"
        )
        conn.commit()
    finally:
        conn.close()

    init_db(db_path)  # migration runs here

    conn = connect(db_path)
    try:
        # old data preserved
        row = conn.execute(
            "SELECT * FROM ingestion_jobs WHERE id = 'j0'"
        ).fetchone()
        assert row is not None and row["status"] == "indexed"
        # 'duplicate' status now accepted
        conn.execute(
            "INSERT INTO ingestion_jobs (id, filename, status, created_at, "
            "updated_at) VALUES ('j1', 'dup.txt', 'duplicate', 't1', 't1')"
        )
        conn.commit()
    finally:
        conn.close()
