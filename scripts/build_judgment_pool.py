"""Build the TREC-style judgment pool (dataset/DATASET.md).

For every evaluation query, runs all three retrieval strategies (lexical,
vector, hybrid) with the production default configuration through the live
backend, unions each strategy's top-10 into a candidate pool, and writes a
pool file for MANUAL grading:

    dataset/judgments/pool.jsonl

Each pool entry: {query_id, query_text, intent, candidates: [
    {document_id, title, strategies, positions, excerpt}]}
ordered by best position across strategies.

Grading (grades 0-3, see DATASET.md) is done by hand from this file; the
result goes to dataset/judgments/judgments.jsonl. Documents that never enter
any pool stay UNJUDGED - by design (SRS FR-07).

Usage:
    python scripts/build_judgment_pool.py [--url http://localhost:8000]
        [--queries dataset/queries/eval_queries.jsonl]
        [--limit 10] [--out dataset/judgments/pool.jsonl]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


def post_json(url: str, payload: dict[str, Any]) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as response:
        return json.load(response)  # type: ignore[no-any-return]


def get_json(url: str) -> dict[str, Any]:
    with urllib.request.urlopen(url, timeout=30) as response:
        return json.load(response)  # type: ignore[no-any-return]


def fetch_excerpt(base: str, document_id: str, length: int) -> str:
    try:
        doc = get_json(f"{base}/api/v1/documents/{document_id}")
    except urllib.error.HTTPError:
        return "<unavailable>"
    content = doc.get("content", "")[:length]
    return content.replace("\n", " ")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument(
        "--queries", default="dataset/queries/eval_queries.jsonl"
    )
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--out", default="dataset/judgments/pool.jsonl")
    parser.add_argument("--excerpt-chars", type=int, default=350)
    args = parser.parse_args()

    queries = [
        json.loads(line)
        for line in Path(args.queries).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    started = time.perf_counter()
    pool_size = 0
    with open(out_path, "w", encoding="utf-8") as out:
        for index, query in enumerate(queries, start=1):
            body = post_json(
                f"{args.url}/api/v1/search/compare",
                {"query": query["text"], "limit": args.limit},
            )
            positions: dict[str, dict[str, int]] = {}
            titles: dict[str, str] = {}
            for strategy, payload in body["strategies"].items():
                for position, item in enumerate(payload["results"], start=1):
                    doc_id = item["id"]
                    positions.setdefault(doc_id, {})[strategy] = position
                    titles[doc_id] = item["title"]

            candidates = []
            for doc_id, pos_map in positions.items():
                candidates.append(
                    {
                        "document_id": doc_id,
                        "title": titles[doc_id],
                        "strategies": sorted(pos_map),
                        "positions": pos_map,
                        "excerpt": fetch_excerpt(
                            args.url, doc_id, args.excerpt_chars
                        ),
                    }
                )
            # Best rank across strategies first.
            candidates.sort(key=lambda c: min(c["positions"].values()))
            pool_size += len(candidates)
            out.write(
                json.dumps(
                    {
                        "query_id": query["id"],
                        "query_text": query["text"],
                        "intent": query.get("intent", ""),
                        "candidates": candidates,
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
            elapsed = time.perf_counter() - started
            print(
                f"[{index}/{len(queries)}] {query['id']} "
                f"pool={len(candidates)} ({elapsed:.0f}s)",
                flush=True,
            )

    print(
        f"wrote {len(queries)} pools ({pool_size} candidate docs) "
        f"to {out_path}"
    )
    print("next: grade each candidate 0-3 into judgments.jsonl by hand")
    return 0


if __name__ == "__main__":
    sys.exit(main())
