"""Calibrate the hybrid BM25 fusion scale (tau) from MEASURED BM25 scores.

The hybrid profiles squash unbounded BM25 into (0,1) via
    bm25cal = 1 / (1 + (bm25(title) + bm25(content)) / tau)
tau should sit near the middle of the observed top-hit BM25 distribution so
neither signal saturates. This script runs real BM25 searches against the
live index, collects per-hit bm25 sums from match-features, and reports the
distribution plus a recommended tau.

Usage:
    python scripts/calibrate_tau.py [--url http://localhost:8080] [--hits 10]
        [--queries queries.json]   # JSON array of query strings; built-in
                                   # sample set used otherwise

Note: BM25 IDF terms depend on corpus size/composition — re-run this on the
full evaluation corpus (Phase 5) before treating the value as final.
"""

from __future__ import annotations

import argparse
import json
import statistics
import urllib.request

DEFAULT_QUERIES = [
    "distributed system consistency",
    "vector search embeddings",
    "kubernetes node components",
    "network latency optimization",
    "machine learning ranking models",
    "document indexing pipeline",
    "authentication and authorization",
    "caching strategies",
    "query performance benchmark",
    "information retrieval metrics",
]


def run_query(url: str, query: str, hits: int) -> list[float]:
    body = {
        "yql": "select * from doc where userQuery()",
        "query": query,
        "type": "weakAnd",
        "ranking.profile": "bm25_only",
        "ranking.listFeatures": "true",
        "summary": "short",
        "hits": hits,
    }
    req = urllib.request.Request(
        f"{url.rstrip('/')}/search/",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req) as r:
        data = json.loads(r.read())
    scores: list[float] = []
    for child in data.get("root", {}).get("children") or []:
        features = child.get("fields", {}).get("matchfeatures", {})
        title = features.get("bm25(title)")
        content = features.get("bm25(content)")
        if isinstance(title, (int, float)) or isinstance(content, (int, float)):
            scores.append(float(title or 0.0) + float(content or 0.0))
    return scores


def percentile(values: list[float], pct: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    idx = min(len(ordered) - 1, int(round((pct / 100) * (len(ordered) - 1))))
    return ordered[idx]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://localhost:8080")
    parser.add_argument("--hits", type=int, default=10)
    parser.add_argument("--queries", help="JSON file with a list of queries")
    args = parser.parse_args()

    if args.queries:
        with open(args.queries, encoding="utf-8") as f:
            queries = json.load(f)
    else:
        queries = DEFAULT_QUERIES

    all_scores: list[float] = []
    for query in queries:
        scores = run_query(args.url, query, args.hits)
        all_scores.extend(scores)
        top = scores[0] if scores else float("nan")
        print(f"  {query:40} hits_with_bm25={len(scores):3} top_sum={top:.3f}")

    if not all_scores:
        print("\nNo BM25 scores measured (empty index or no matches).")
        return 1

    median = statistics.median(all_scores)
    mean = statistics.fmean(all_scores)
    print("\nMeasured BM25(title)+bm25(content) distribution over top hits:")
    print(f"  n      : {len(all_scores)}")
    print(f"  median : {median:.4f}")
    print(f"  mean   : {mean:.4f}")
    print(f"  p90    : {percentile(all_scores, 90):.4f}")
    print(f"  max    : {max(all_scores):.4f}")
    print(
        f"\nRecommended tau = {median:.2f} "
        "(median: a typical top hit calibrates to bm25cal ~= 0.5)"
    )
    print(
        "Apply via the ranking playground parameter `tau` (query-time), or as "
        "the default in vespa/schemas/doc.sd."
    )
    print(
        "Caveat: BM25 IDF depends on corpus composition - re-run on the full "
        "evaluation corpus (Phase 5) before treating this value as final."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
