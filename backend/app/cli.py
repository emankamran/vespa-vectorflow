"""SearchLab dataset CLI.

Seeds the evaluation dataset (dataset/DATASET.md) into the live stores:

  python -m app.cli seed-dataset \\
      --corpus /dataset/corpus/documents.jsonl \\
      --queries /dataset/queries/eval_queries.jsonl \\
      [--judgments /dataset/judgments/judgments.jsonl]

- Corpus -> Vespa (real embeddings, real Document V3 feed). Ids are
  deterministic ("corpus-<corpus id>"), and already-present documents are
  skipped, so re-running is idempotent.
- Queries -> SQLite `queries` (INSERT OR IGNORE on the stable query id).
- Judgments (optional — may not exist yet) -> SQLite `judgments`.

Run inside the backend container, where the embedding model is installed:
  docker compose exec backend python -m app.cli seed-dataset
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.db.database import init_db
from app.db.repositories.evaluations import (
    DatasetQueryRepository,
    JudgmentRepository,
)
from app.schemas.evaluations import DATASET_VERSION
from app.services.embeddings import EmbeddingService
from app.services.vespa_client import VespaClient

# Embedding batch size — sentence-transformers encodes these efficiently in
# one forward pass; 32 keeps memory flat on the 5 GB dev VM.
EMBED_BATCH_SIZE = 32

# "corpus-kubernetes-0000" etc. — stable across runs, so seeding is
# resumable and judgment document ids never go stale.
CORPUS_ID_PREFIX = "corpus-"


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


async def seed_corpus(
    vespa: VespaClient, embedder: EmbeddingService, corpus_path: Path
) -> tuple[int, int]:
    """Feed corpus docs into Vespa; returns (indexed, skipped)."""
    documents = _read_jsonl(corpus_path)
    indexed = 0
    skipped = 0

    # Pre-check existence so a re-run skips without re-embedding.
    pending: list[tuple[str, dict[str, Any]]] = []
    for doc in documents:
        doc_id = f"{CORPUS_ID_PREFIX}{doc['id']}"
        if await vespa.get_document(doc_id) is not None:
            skipped += 1
            continue
        pending.append((doc_id, doc))

    total = len(pending)
    print(f"corpus: {len(documents)} docs, {skipped} already indexed, "
          f"{total} to embed+feed")

    started = time.perf_counter()
    for offset in range(0, total, EMBED_BATCH_SIZE):
        batch = pending[offset:offset + EMBED_BATCH_SIZE]
        vectors = embedder.embed_texts(
            [f"{doc['title']}\n\n{doc['content']}" for _, doc in batch]
        )
        now_ms = int(time.time() * 1000)
        for (doc_id, doc), embedding in zip(batch, vectors, strict=True):
            content_hash = hashlib.sha256(
                doc["content"].encode("utf-8")
            ).hexdigest()
            fields: dict[str, Any] = {
                "title": doc["title"],
                "content": doc["content"],
                "category": doc["category"],
                "tags": doc["tags"],
                "doc_type": "markdown",
                "source_filename": doc["source"],
                "content_hash": content_hash,
                "author": doc["source"].split(":", 1)[0],
                "url": doc["url"],
                "created_at": now_ms,
                "indexed_at": now_ms,
                "embedding_model": embedder.model_name,
                "metadata_json": json.dumps(
                    {"license": doc["license"], "url": doc["url"]}
                ),
                "embedding": {
                    "type": "tensor<float>(x[384])",
                    "values": embedding,
                },
            }
            await vespa.put_document(doc_id, fields)
            indexed += 1
        done = min(offset + EMBED_BATCH_SIZE, total)
        elapsed = time.perf_counter() - started
        print(f"  fed {done}/{total} ({elapsed:.0f}s)")
    return indexed, skipped


def seed_queries(
    queries_repo: DatasetQueryRepository, queries_path: Path, version: str
) -> int:
    rows = _read_jsonl(queries_path)
    added = queries_repo.seed_batch(
        [(row["id"], row["text"]) for row in rows], version
    )
    print(f"queries: {len(rows)} in file, {added} newly seeded "
          f"(dataset version {version})")
    return added


def seed_judgments(
    judgments_repo: JudgmentRepository, judgments_path: Path
) -> int:
    rows = _read_jsonl(judgments_path)
    source = rows[0].get("judgment_source", "manual-pooled") if rows else (
        "manual-pooled"
    )
    added = judgments_repo.add_batch(
        [(row["query_id"], row["document_id"], int(row["grade"])) for row in rows],
        judgment_source=source,
    )
    print(f"judgments: {len(rows)} in file, {added} rows upserted "
          f"(source {source})")
    return added


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="app.cli", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    seed = sub.add_parser("seed-dataset", help="Seed corpus+queries (+judgments)")
    seed.add_argument("--corpus", default="/dataset/corpus/documents.jsonl")
    seed.add_argument("--queries", default="/dataset/queries/eval_queries.jsonl")
    seed.add_argument("--judgments", default="/dataset/judgments/judgments.jsonl")
    seed.add_argument("--dataset-version", default=DATASET_VERSION)
    seed.add_argument(
        "--skip-corpus", action="store_true",
        help="Only seed queries/judgments (e.g. after pooling)",
    )

    args = parser.parse_args(argv)
    settings = get_settings()
    init_db(settings.sqlite_path)

    if args.command == "seed-dataset":
        corpus_path = Path(args.corpus)
        queries_path = Path(args.queries)
        judgments_path = Path(args.judgments)
        if not queries_path.is_file():
            print(f"error: queries file not found: {queries_path}",
                  file=sys.stderr)
            return 1

        queries_repo = DatasetQueryRepository(settings.sqlite_path)
        judgments_repo = JudgmentRepository(settings.sqlite_path)
        seed_queries(queries_repo, queries_path, args.dataset_version)
        if judgments_path.is_file():
            seed_judgments(judgments_repo, judgments_path)
        else:
            print(f"judgments: {judgments_path} not present yet — skipping "
                  "(seed again after pooling)")

        if args.skip_corpus:
            return 0
        if not corpus_path.is_file():
            print(f"error: corpus file not found: {corpus_path}",
                  file=sys.stderr)
            return 1

        vespa = VespaClient(
            base_url=settings.vespa_query_url,
            namespace=settings.vespa_namespace,
            doc_type=settings.vespa_doc_type,
            timeout_s=30.0,
        )

        async def _seed() -> tuple[int, int]:
            try:
                return await seed_corpus(
                    vespa,
                    EmbeddingService(settings.embedding_model_name),
                    corpus_path,
                )
            finally:
                await vespa.aclose()

        indexed, skipped = asyncio.run(_seed())
        print(f"corpus seeding done: {indexed} indexed, {skipped} skipped")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
