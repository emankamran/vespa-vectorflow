"""Pure information-retrieval metrics (SRS FR-07).

All functions are side-effect free and take:
  - ranked_ids: retrieved document ids, best first (rank 1 = index 0)
  - judgments: {document_id: relevance_grade} for ONE query — documents
    absent from this dict are UNJUDGED, which is distinct from grade 0
    (SRS: "Do not treat unjudged documents as automatically irrelevant").

Standard TREC interpretation is applied for the rank-based metrics: an
unjudged document retrieved in the top-K contributes as non-relevant to
precision/recall/MRR/AP (there is no grade to credit), and NDCG gives it
zero gain. Because incomplete judgment pools can distort these metrics, the
evaluator also reports judged_coverage_at_k — the fraction of top-K results
that actually have judgments — so pool sparsity is always visible.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

# Minimum grade counted as "relevant" (grades: 0 irrelevant, 1 slightly,
# 2 relevant, 3 highly relevant).
RELEVANCE_THRESHOLD = 1


def _relevant(grade: int, threshold: int = RELEVANCE_THRESHOLD) -> bool:
    return grade >= threshold


def precision_at_k(
    ranked_ids: Sequence[str],
    judgments: dict[str, int],
    k: int,
    threshold: int = RELEVANCE_THRESHOLD,
) -> float:
    """Proportion of judged-relevant documents within the first K results.

    Divides by K (TREC convention): unfilled slots below K count as
    non-retrieved. The evaluator enforces k <= result_limit so a short
    result list is a genuine retrieval miss, not a denominator artifact.
    """
    if k <= 0:
        return 0.0
    top = ranked_ids[:k]
    relevant = sum(
        1 for doc_id in top if _relevant(judgments.get(doc_id, 0), threshold)
    )
    return relevant / k


def recall_at_k(
    ranked_ids: Sequence[str],
    judgments: dict[str, int],
    k: int,
    threshold: int = RELEVANCE_THRESHOLD,
) -> float:
    """Fraction of all judged-relevant documents retrieved in the top K.

    The denominator is the size of the judged relevant pool for this query;
    0.0 when the pool has no relevant documents (undefined case).
    """
    if k <= 0:
        return 0.0
    relevant_pool = [
        doc_id
        for doc_id, grade in judgments.items()
        if _relevant(grade, threshold)
    ]
    if not relevant_pool:
        return 0.0
    retrieved = set(ranked_ids[:k])
    hits = sum(1 for doc_id in relevant_pool if doc_id in retrieved)
    return hits / len(relevant_pool)


def reciprocal_rank(
    ranked_ids: Sequence[str],
    judgments: dict[str, int],
    threshold: int = RELEVANCE_THRESHOLD,
) -> float:
    """1 / rank of the first relevant result; 0.0 when there is none."""
    for rank, doc_id in enumerate(ranked_ids, start=1):
        if _relevant(judgments.get(doc_id, 0), threshold):
            return 1.0 / rank
    return 0.0


def ndcg_at_k(
    ranked_ids: Sequence[str],
    judgments: dict[str, int],
    k: int,
) -> float:
    """Normalized discounted cumulative gain with graded relevance.

    DCG  = sum over top-K of (2^grade - 1) / log2(rank + 1)
    IDCG = DCG of the ideal ordering of the judged pool (best grades first),
           truncated to K. With incomplete pools this understates true
           ranking quality — reported alongside judged coverage.
    """
    if k <= 0:
        return 0.0

    def dcg(grades: Sequence[int]) -> float:
        return sum(
            (2**grade - 1) / math.log2(rank + 1)
            for rank, grade in enumerate(grades, start=1)
        )

    # Unjudged docs keep their rank position with zero gain — filtering
    # them out would compress the list and promote lower-ranked docs.
    gained = [judgments.get(doc_id, 0) for doc_id in ranked_ids[:k]]
    ideal = sorted(judgments.values(), reverse=True)[:k]
    idcg = dcg(ideal)
    if idcg == 0.0:
        return 0.0
    return dcg(gained) / idcg


def average_precision_at_k(
    ranked_ids: Sequence[str],
    judgments: dict[str, int],
    k: int,
    threshold: int = RELEVANCE_THRESHOLD,
) -> float:
    """Average precision at K (per-query component of MAP)."""
    if k <= 0:
        return 0.0
    relevant_seen = 0
    precision_sum = 0.0
    for rank, doc_id in enumerate(ranked_ids[:k], start=1):
        if _relevant(judgments.get(doc_id, 0), threshold):
            relevant_seen += 1
            precision_sum += relevant_seen / rank
    if relevant_seen == 0:
        return 0.0
    return precision_sum / relevant_seen


def hit_rate_at_k(
    ranked_ids: Sequence[str],
    judgments: dict[str, int],
    k: int,
    threshold: int = RELEVANCE_THRESHOLD,
) -> float:
    """1.0 when at least one judged-relevant document is in the top K."""
    return float(
        any(
            _relevant(judgments.get(doc_id, 0), threshold)
            for doc_id in ranked_ids[:k]
        )
    )


def judged_coverage_at_k(
    ranked_ids: Sequence[str],
    judgments: dict[str, int],
    k: int,
) -> float:
    """Fraction of top-K retrieved documents that have a judgment at all."""
    if k <= 0:
        return 0.0
    top = ranked_ids[:k]
    if not top:
        return 0.0
    judged = sum(1 for doc_id in top if doc_id in judgments)
    return judged / len(top)


def compute_query_metrics(
    ranked_ids: Sequence[str],
    judgments: dict[str, int],
    k: int,
) -> dict[str, float]:
    """All per-query metrics at one K."""
    return {
        "precision_at_k": precision_at_k(ranked_ids, judgments, k),
        "recall_at_k": recall_at_k(ranked_ids, judgments, k),
        "reciprocal_rank": reciprocal_rank(ranked_ids, judgments),
        "ndcg_at_k": ndcg_at_k(ranked_ids, judgments, k),
        "map_at_k": average_precision_at_k(ranked_ids, judgments, k),
        "hit_rate_at_k": hit_rate_at_k(ranked_ids, judgments, k),
        "judged_coverage_at_k": judged_coverage_at_k(ranked_ids, judgments, k),
    }


def aggregate_metrics(per_query: Sequence[dict[str, float]]) -> dict[str, float]:
    """Macro-averages (mean over queries); empty input yields zeros."""
    if not per_query:
        return {}
    keys = per_query[0].keys()
    return {
        key: sum(m[key] for m in per_query) / len(per_query) for key in keys
    }
