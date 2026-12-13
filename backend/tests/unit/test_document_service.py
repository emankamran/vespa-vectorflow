"""DocumentService unit tests with faked Vespa client and embedder."""

from __future__ import annotations

import pytest

from app.core.config import Settings
from app.core.errors import AppError, VespaUnavailableError
from app.db.database import init_db
from app.db.repositories.jobs import JobRepository
from app.services.document_service import DocumentService
from app.services.embeddings import EmbeddingService
from app.services.vespa_client import VespaClient


class FakeVespa:
    def __init__(self) -> None:
        self.documents: dict[str, dict] = {}
        self.fail_put = False

    async def find_by_content_hash(self, content_hash: str) -> str | None:
        for doc_id, fields in self.documents.items():
            if fields.get("content_hash") == content_hash:
                return doc_id
        return None

    async def put_document(self, doc_id: str, fields: dict) -> None:
        if self.fail_put:
            raise VespaUnavailableError("Vespa document put failed")
        self.documents[doc_id] = fields


class FakeEmbedder(EmbeddingService):
    """Real class interface, deterministic vectors, no model."""

    def __init__(self, fail: bool = False) -> None:
        super().__init__("fake-model")
        self.calls: list[str] = []
        self.fail = fail

    def embed_document(self, title: str, content: str) -> list[float]:
        if self.fail:
            raise AppError("embedding failed")
        self.calls.append(title)
        return [0.01] * 384


@pytest.fixture()
def service(tmp_path) -> DocumentService:
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    settings = Settings(sqlite_path=db_path, max_upload_mb=1)
    return DocumentService(
        vespa=FakeVespa(),
        embedder=FakeEmbedder(),
        jobs=JobRepository(db_path),
        settings=settings,
    )


def _upload_bytes(content: str) -> bytes:
    return content.encode()


async def test_happy_path_indexes_document(service: DocumentService) -> None:
    job = service.create_job("notes.txt", _upload_bytes("hello search world"))
    assert job.status == "pending"
    result = await service.process_job(job.id, _upload_bytes("hello search world"))
    assert result is not None
    assert result.status == "indexed"
    assert result.document_id is not None
    fake: FakeVespa = service._vespa  # type: ignore[assignment]
    fields = fake.documents[result.document_id]
    assert fields["title"] == "notes"
    assert fields["content"] == "hello search world"
    assert fields["embedding"]["type"] == "tensor<float>(x[384])"
    assert len(fields["embedding"]["values"]) == 384
    assert fields["doc_type"] == "txt"


async def test_duplicate_detected_without_embedding(service: DocumentService) -> None:
    data = _upload_bytes("same content")
    job1 = await service.process_job(
        service.create_job("a.txt", data).id, data
    )
    assert job1 is not None and job1.status == "indexed"
    job2 = await service.process_job(
        service.create_job("b.txt", data).id, data
    )
    assert job2 is not None
    assert job2.status == "duplicate"
    assert job2.document_id == job1.document_id
    embedder: FakeEmbedder = service._embedder  # type: ignore[assignment]
    assert len(embedder.calls) == 1  # duplicate skipped embedding (FR-02)


async def test_invalid_extension_creates_failed_job(
    service: DocumentService,
) -> None:
    job = service.create_job("virus.exe", b"MZ")
    assert job.status == "failed"
    assert "Unsupported file type" in (job.error or "")
    # process_job on a failed job must not touch it
    unchanged = await service.process_job(job.id, b"MZ")
    assert unchanged is not None and unchanged.status == "failed"


async def test_embedding_failure_marks_job_failed(service: DocumentService) -> None:
    service._embedder = FakeEmbedder(fail=True)  # type: ignore[assignment]
    job = service.create_job("x.txt", b"content here")
    result = await service.process_job(job.id, b"content here")
    assert result is not None
    assert result.status == "failed"
    assert "embedding failed" in (result.error or "")


async def test_vespa_failure_marks_job_failed(service: DocumentService) -> None:
    fake: FakeVespa = service._vespa  # type: ignore[assignment]
    fake.fail_put = True
    job = service.create_job("x.txt", b"content here")
    result = await service.process_job(job.id, b"content here")
    assert result is not None
    assert result.status == "failed"
    assert "put failed" in (result.error or "")


def test_job_stats_counts_statuses(service: DocumentService) -> None:
    stats = service._jobs.stats()  # type: ignore[attr-defined]
    assert stats == {
        "pending": 0,
        "processing": 0,
        "indexed": 0,
        "failed": 0,
        "duplicate": 0,
    }
