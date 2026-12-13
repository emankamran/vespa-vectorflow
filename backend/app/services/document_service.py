"""Document ingestion orchestration (FR-01).

Flow per upload: validate -> extract text -> hash (dedupe) -> embed ->
feed to Vespa -> update job status. Job state machine:
pending -> processing -> indexed | duplicate | failed.
"""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from typing import Any

import anyio

from app.core.config import Settings
from app.core.errors import AppError, NotFoundError
from app.db.repositories.jobs import JobRecord, JobRepository
from app.services.embeddings import EmbeddingService
from app.services.extraction import extract_text, file_extension, validate_upload
from app.services.vespa_client import VespaClient

DOC_TYPE_BY_EXTENSION = {
    ".pdf": "pdf",
    ".txt": "txt",
    ".md": "markdown",
    ".csv": "csv",
}


class DocumentService:
    def __init__(
        self,
        vespa: VespaClient,
        embedder: EmbeddingService,
        jobs: JobRepository,
        settings: Settings,
    ) -> None:
        self._vespa = vespa
        self._embedder = embedder
        self._jobs = jobs
        self._settings = settings

    # ------------------------------------------------------------ upload

    def create_job(self, filename: str, data: bytes) -> JobRecord:
        """Create a pending job, or a failed one for invalid input (FR-01.4)."""
        job_id = uuid.uuid4().hex
        max_bytes = self._settings.max_upload_mb * 1024 * 1024
        try:
            sanitized = validate_upload(filename, data, max_bytes)
        except AppError as exc:
            return self._jobs.create(
                job_id,
                filename=filename,
                status="failed",
                error=exc.message,
            )
        return self._jobs.create(job_id, filename=sanitized)

    async def process_job(self, job_id: str, data: bytes) -> JobRecord | None:
        """Run ingestion for a pending job and record the outcome."""
        job = self._jobs.get(job_id)
        if job is None or job.status != "pending":
            return job
        self._jobs.update(job_id, "processing")
        try:
            record = await self._ingest(job, data)
        except AppError as exc:
            return self._jobs.update(job_id, "failed", error=exc.message)
        except Exception as exc:  # noqa: BLE001 — job errors must be recorded
            return self._jobs.update(
                job_id, "failed", error=f"Unexpected error: {exc}"
            )
        return record

    async def _ingest(self, job: JobRecord, data: bytes) -> JobRecord:
        max_bytes = self._settings.max_upload_mb * 1024 * 1024
        sanitized, text = extract_text(job.filename, data, max_bytes)
        content_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()

        # Dedupe: content hash of the *extracted text* (FR-01.9) — identical
        # content is never embedded or re-indexed.
        existing_id = await self._vespa.find_by_content_hash(content_hash)
        if existing_id is not None:
            duplicate = self._jobs.update(
                job.id,
                "duplicate",
                content_hash=content_hash,
                document_id=existing_id,
                error=f"Duplicate of existing document {existing_id}",
            )
            if duplicate is None:  # job row vanished mid-run
                raise AppError(f"Ingestion job {job.id} state lost")
            return duplicate

        # Embedding is CPU-bound — run off the event loop.
        title = sanitized.rsplit(".", 1)[0] if "." in sanitized else sanitized
        embedding = await anyio.to_thread.run_sync(
            self._embedder.embed_document, title, text
        )

        now_ms = int(time.time() * 1000)
        fields: dict[str, Any] = {
            "title": title,
            "content": text,
            "category": "uncategorized",
            "tags": [],
            "doc_type": DOC_TYPE_BY_EXTENSION.get(
                file_extension(sanitized), "txt"
            ),
            "source_filename": sanitized,
            "content_hash": content_hash,
            "author": "",
            "url": "",
            "created_at": now_ms,
            "indexed_at": now_ms,
            "embedding_model": self._embedder.model_name,
            "metadata_json": json.dumps({"original_filename": job.filename}),
            "embedding": {
                "type": "tensor<float>(x[384])",
                "values": embedding,
            },
        }
        doc_id = uuid.uuid4().hex
        await self._vespa.put_document(doc_id, fields)
        indexed = self._jobs.update(
            job.id, "indexed", content_hash=content_hash, document_id=doc_id
        )
        if indexed is None:  # job row vanished mid-run
            raise AppError(f"Ingestion job {job.id} state lost")
        return indexed

    # ------------------------------------------------------------ queries

    async def list_documents(
        self,
        limit: int,
        offset: int,
        category: str | None = None,
    ) -> dict[str, Any]:
        """List documents from Vespa using the `short` summary (no embedding)."""
        import json as _json

        # String-attribute equality uses `matches` (verified on 8.797.12).
        condition = (
            f'category matches {_json.dumps(category)}' if category else "true"
        )
        data = await self._vespa.query(
            {
                "yql": f"select * from {self._vespa.doc_type} where {condition}",
                "summary": "short",
                "hits": limit,
                "offset": offset,
            }
        )
        root = data.get("root", {})
        children = root.get("children") or []
        documents = []
        for child in children:
            fields = child.get("fields", {})
            # With an explicit summary, hit "id" is an internal index id
            # ("index:..."); the real document id comes from the built-in
            # `documentid` summary field (verified live).
            documentid = fields.get("documentid", "")
            doc_id = documentid.split("::", 1)[-1] if documentid else ""
            documents.append(
                {
                    "id": doc_id,
                    "title": fields.get("title", ""),
                    "category": fields.get("category", ""),
                    "doc_type": fields.get("doc_type", ""),
                    "tags": fields.get("tags", []),
                    "source_filename": fields.get("source_filename", ""),
                    "content_hash": fields.get("content_hash", ""),
                    "created_at": fields.get("created_at"),
                    "indexed_at": fields.get("indexed_at"),
                    "embedding_model": fields.get("embedding_model", ""),
                }
            )
        total = root.get("fields", {}).get("totalCount")
        return {
            "total": total if isinstance(total, int) else len(documents),
            "documents": documents,
        }

    async def get_document(self, doc_id: str) -> dict[str, Any]:
        """Fetch one document via the `detail` summary (content, no embedding)."""
        fields = await self._vespa.get_document(doc_id)
        if fields is None:
            raise NotFoundError(f"Document {doc_id} not found")
        return {"id": doc_id, **fields}

    async def delete_document(self, doc_id: str) -> None:
        """Delete from Vespa; 404 when absent.

        Vespa's DELETE is idempotent (200 even for missing ids — verified
        live), so existence is checked explicitly for correct 404 semantics.
        """
        existing = await self._vespa.get_document(doc_id)
        if existing is None:
            raise NotFoundError(f"Document {doc_id} not found")
        await self._vespa.delete_document(doc_id)

    async def stats(self) -> dict[str, Any]:
        """Total, per-category counts (Vespa grouping), and job stats.

        Response shape verified live on 8.797.12:
        root.children[0] ("group:root") -> children[0] ("grouplist:category")
        -> children[] = {value: "<category>", fields: {"count()": n}}.
        """
        total = await self._vespa.doc_count()
        data = await self._vespa.query(
            {
                "yql": (
                    f"select * from {self._vespa.doc_type} where true "
                    "| all(group(category) each(max(50) output(count())))"
                ),
                "hits": 0,
            }
        )
        categories: list[dict[str, Any]] = []
        root = data.get("root", {})
        top = (root.get("children") or [None])[0]
        if top:
            for grouplist in top.get("children") or []:
                for group in grouplist.get("children") or []:
                    value = group.get("value", "")
                    count = group.get("fields", {}).get("count()", 0)
                    categories.append(
                        {"category": value, "count": int(count or 0)}
                    )
        return {
            "total_documents": total,
            "categories": categories,
            "jobs": self._jobs.stats(),
        }

    # ------------------------------------------------------------ helpers

    def list_jobs(self, limit: int) -> list[JobRecord]:
        return self._jobs.list_recent(limit=limit)

    def get_job(self, job_id: str) -> JobRecord:
        job = self._jobs.get(job_id)
        if job is None:
            raise NotFoundError(f"Job {job_id} not found")
        return job
