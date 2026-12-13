"""Document API endpoint tests with a faked DocumentService."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

import app.main as main_module
from app.api.deps import get_document_service
from app.core.errors import NotFoundError


class FakeDocumentService:
    def __init__(self) -> None:
        self.processed: list[str] = []
        self.deleted: list[str] = []

    def create_job(self, filename: str, data: bytes):
        from app.db.repositories.jobs import JobRecord

        status = "failed" if filename.endswith(".exe") else "pending"
        return JobRecord(
            id=f"job-{len(filename)}",
            filename=filename,
            status=status,
            error="Unsupported file type" if status == "failed" else None,
            content_hash=None,
            document_id=None,
            created_at="2026-12-06T00:00:00+00:00",
            updated_at="2026-12-06T00:00:00+00:00",
        )

    async def process_job(self, job_id: str, data: bytes):
        self.processed.append(job_id)
        return None

    async def list_documents(self, limit: int, offset: int, category=None):
        return {
            "total": 1,
            "documents": [
                {
                    "id": "abc123",
                    "title": "notes",
                    "category": "uncategorized",
                    "doc_type": "txt",
                    "tags": [],
                    "source_filename": "notes.txt",
                    "content_hash": "hash",
                    "created_at": 1796500000000,
                    "indexed_at": 1796500000000,
                    "embedding_model": "fake-model",
                }
            ],
        }

    async def get_document(self, doc_id: str) -> dict:
        if doc_id == "missing":
            raise NotFoundError(f"Document {doc_id} not found")
        return {
            "id": doc_id,
            "title": "notes",
            "content": "hello",
            "category": "uncategorized",
            "doc_type": "txt",
            "tags": [],
            "created_at": 1796500000000,
            "indexed_at": 1796500000000,
            "embedding_model": "fake-model",
        }

    async def delete_document(self, doc_id: str) -> None:
        if doc_id == "missing":
            raise NotFoundError(f"Document {doc_id} not found")
        self.deleted.append(doc_id)

    async def stats(self) -> dict:
        return {
            "total_documents": 1,
            "categories": [{"category": "uncategorized", "count": 1}],
            "jobs": {"indexed": 1, "failed": 0, "duplicate": 0,
                     "pending": 0, "processing": 0},
        }

    def list_jobs(self, limit: int):
        return []

    def get_job(self, job_id: str):
        raise NotFoundError(f"Job {job_id} not found")


@pytest.fixture()
def api_client(tmp_path, monkeypatch) -> Iterator[TestClient]:
    monkeypatch.setenv("SEARCHLAB_SQLITE_PATH", str(tmp_path / "test.db"))
    from app.core.config import get_settings

    get_settings.cache_clear()
    main_module.app = main_module.create_app()
    fake = FakeDocumentService()
    main_module.app.dependency_overrides[get_document_service] = lambda: fake
    with TestClient(main_module.app) as client:
        yield client
    get_settings.cache_clear()


def test_upload_accepts_txt_and_returns_jobs(api_client: TestClient) -> None:
    response = api_client.post(
        "/api/v1/documents/upload",
        files=[("files", ("notes.txt", b"hello world", "text/plain"))],
    )
    assert response.status_code == 202
    body = response.json()
    assert len(body["jobs"]) == 1
    assert body["jobs"][0]["status"] == "pending"


def test_upload_rejects_unsupported_type_in_job(api_client: TestClient) -> None:
    response = api_client.post(
        "/api/v1/documents/upload",
        files=[("files", ("evil.exe", b"MZ", "application/octet-stream"))],
    )
    assert response.status_code == 202  # accepted; job recorded as failed
    job = response.json()["jobs"][0]
    assert job["status"] == "failed"
    assert "Unsupported file type" in job["error"]


def test_upload_without_files_is_rejected(api_client: TestClient) -> None:
    response = api_client.post("/api/v1/documents/upload", files=[])
    assert response.status_code == 422


def test_list_documents_shape(api_client: TestClient) -> None:
    response = api_client.get("/api/v1/documents")
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["documents"][0]["title"] == "notes"


def test_get_document_detail(api_client: TestClient) -> None:
    response = api_client.get("/api/v1/documents/abc123")
    assert response.status_code == 200
    assert response.json()["content"] == "hello"


def test_get_missing_document_404(api_client: TestClient) -> None:
    response = api_client.get("/api/v1/documents/missing")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_delete_document(api_client: TestClient) -> None:
    response = api_client.delete("/api/v1/documents/abc123")
    assert response.status_code == 200
    assert response.json()["status"] == "deleted"


def test_delete_missing_document_404(api_client: TestClient) -> None:
    response = api_client.delete("/api/v1/documents/missing")
    assert response.status_code == 404


def test_stats_endpoint(api_client: TestClient) -> None:
    response = api_client.get("/api/v1/documents/stats")
    assert response.status_code == 200
    body = response.json()
    assert body["total_documents"] == 1
    assert body["categories"][0]["count"] == 1
    assert body["jobs"]["indexed"] == 1
