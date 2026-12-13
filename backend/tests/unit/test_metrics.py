"""Hand-computed unit tests for the pure IR metrics (SRS FR-07).

Every expected value below was derived manually on paper, not by running
the implementation. NDCG uses DCG = (2^grade - 1) / log2(rank + 1).

Case A: judgments {d1:3, d2:1, d3:0}, ranked [d1, x1, d2, x2, d3], k=5
  P@5      = 2/5                    (d1, d2 relevant; x* unjudged)
  R@5      = 2/2 = 1.0              (pool = {d1, d2}, both retrieved)
  MRR      = 1/1 = 1.0
  DCG      = 7/log2(2) + 1/log2(4) + 0/log2(6) = 7 + 0.5 = 7.5
  IDCG     = 7/log2(2) + 1/log2(3) + 0        = 7.6309298...
  NDCG@5   = 7.5 / 7.6309298 = 0.9828481...
  AP@5     = (1/1 + 2/3) / 2 = 0.8333...
  coverage = 3/5 = 0.6

Case B: judgments {a:3, b:2, c:0}, ranked [c, a, b, x], k=4
  P@4      = 2/4 = 0.5
  R@4      = 2/2 = 1.0
  MRR      = 1/2 = 0.5
  DCG      = 0 + 7/log2(3) + 3/log2(4) + 0 = 4.4165084 + 1.5 = 5.9165084
  IDCG     = 7 + 3/log2(3) + 0             = 8.8927893
  NDCG@4   = 5.9165084 / 8.8927893 = 0.6652967...
  AP@4     = (1/2 + 2/3) / 2 = 0.5833...
  coverage = 3/4 = 0.75

Case C: judgments {a:2}, ranked [x, x, x, a], k=10 (k > result count)
  P@10     = 1/10 (divided by K; unfilled slots are misses)
  R@10     = 1/1 = 1.0
  MRR      = 1/4 = 0.25
  DCG      = 3/log2(5) = 1.2920297, IDCG = 3/1 = 3 -> NDCG = 0.4306766
  AP@10    = (1/4) / 1 = 0.25
  coverage = 1/4 = 0.25
"""

from __future__ import annotations

import pytest

from app.services.metrics import (
    aggregate_metrics,
    average_precision_at_k,
    compute_query_metrics,
    hit_rate_at_k,
    judged_coverage_at_k,
    ndcg_at_k,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
)

A_JUDGMENTS = {"d1": 3, "d2": 1, "d3": 0}
A_RANKED = ["d1", "x1", "d2", "x2", "d3"]

B_JUDGMENTS = {"a": 3, "b": 2, "c": 0}
B_RANKED = ["c", "a", "b", "x"]


class TestPrecisionAtK:
    def test_case_a(self) -> None:
        assert precision_at_k(A_RANKED, A_JUDGMENTS, 5) == pytest.approx(0.4)

    def test_case_b(self) -> None:
        assert precision_at_k(B_RANKED, B_JUDGMENTS, 4) == pytest.approx(0.5)

    def test_divides_by_k_not_result_count(self) -> None:
        # 1 relevant of 4 results, k=10 -> 1/10, not 1/4
        assert precision_at_k(["x", "x", "x", "a"], {"a": 2}, 10) == (
            pytest.approx(0.1)
        )

    def test_grade_zero_is_not_relevant(self) -> None:
        ranked = ["d3"]
        assert precision_at_k(ranked, A_JUDGMENTS, 1) == 0.0

    def test_threshold_two(self) -> None:
        judgments = {"a": 1, "b": 2}
        assert precision_at_k(["a", "b"], judgments, 2, threshold=2) == (
            pytest.approx(0.5)
        )

    def test_k_zero_and_empty(self) -> None:
        assert precision_at_k([], {}, 5) == 0.0
        assert precision_at_k(["a"], {"a": 3}, 0) == 0.0


class TestRecallAtK:
    def test_case_a_full_recall(self) -> None:
        assert recall_at_k(A_RANKED, A_JUDGMENTS, 5) == pytest.approx(1.0)

    def test_partial_recall(self) -> None:
        # pool = {d1, d2}; only d1 in top-1
        assert recall_at_k(A_RANKED, A_JUDGMENTS, 1) == pytest.approx(0.5)

    def test_no_relevant_in_pool_is_zero(self) -> None:
        assert recall_at_k(["a", "b"], {"a": 0, "b": 0}, 2) == 0.0

    def test_case_c_k_beyond_results(self) -> None:
        assert recall_at_k(["x", "x", "x", "a"], {"a": 2}, 10) == (
            pytest.approx(1.0)
        )


class TestReciprocalRank:
    def test_case_a(self) -> None:
        assert reciprocal_rank(A_RANKED, A_JUDGMENTS) == pytest.approx(1.0)

    def test_case_b(self) -> None:
        assert reciprocal_rank(B_RANKED, B_JUDGMENTS) == pytest.approx(0.5)

    def test_case_c(self) -> None:
        assert reciprocal_rank(["x", "x", "x", "a"], {"a": 2}) == (
            pytest.approx(0.25)
        )

    def test_no_relevant_found(self) -> None:
        assert reciprocal_rank(["x", "y"], {"a": 3}) == 0.0

    def test_threshold_ignores_slightly_relevant(self) -> None:
        judgments = {"a": 1, "b": 2}
        assert reciprocal_rank(["a", "b"], judgments, threshold=2) == (
            pytest.approx(0.5)
        )
        assert reciprocal_rank(["a", "b"], judgments) == pytest.approx(1.0)


class TestNdcgAtK:
    def test_case_a(self) -> None:
        assert ndcg_at_k(A_RANKED, A_JUDGMENTS, 5) == pytest.approx(
            7.5 / 7.6309298, rel=1e-6
        )

    def test_case_b(self) -> None:
        assert ndcg_at_k(B_RANKED, B_JUDGMENTS, 4) == pytest.approx(
            5.9165084 / 8.8927893, rel=1e-6
        )

    def test_case_c(self) -> None:
        assert ndcg_at_k(["x", "x", "x", "a"], {"a": 2}, 10) == (
            pytest.approx(1.2920297 / 3.0, rel=1e-6)
        )

    def test_perfect_ordering_is_one(self) -> None:
        judgments = {"a": 3, "b": 2, "c": 1}
        assert ndcg_at_k(["a", "b", "c"], judgments, 3) == pytest.approx(1.0)

    def test_unjudged_keeps_rank_position(self) -> None:
        # A grade-3 doc at rank 3 (behind two unjudged docs) must NOT score
        # as if it were at rank 1: DCG uses log2(4), not log2(2).
        ranked = ["x", "y", "a"]
        got = ndcg_at_k(ranked, {"a": 3}, 3)
        assert got == pytest.approx(3.5 / 7.0, rel=1e-6)  # not 1.0

    def test_zero_when_pool_all_irrelevant(self) -> None:
        assert ndcg_at_k(["a", "b"], {"a": 0, "b": 0}, 2) == 0.0


class TestAveragePrecision:
    def test_case_a(self) -> None:
        assert average_precision_at_k(A_RANKED, A_JUDGMENTS, 5) == (
            pytest.approx((1.0 + 2.0 / 3.0) / 2.0)
        )

    def test_case_b(self) -> None:
        assert average_precision_at_k(B_RANKED, B_JUDGMENTS, 4) == (
            pytest.approx((0.5 + 2.0 / 3.0) / 2.0)
        )

    def test_case_c(self) -> None:
        assert average_precision_at_k(["x", "x", "x", "a"], {"a": 2}, 10) == (
            pytest.approx(0.25)
        )

    def test_relevant_beyond_k_ignored(self) -> None:
        # d2 at rank 3 is outside k=2 -> AP uses only rank-1 hit
        assert average_precision_at_k(A_RANKED, A_JUDGMENTS, 2) == (
            pytest.approx(1.0)
        )


class TestHitRateAndCoverage:
    def test_hit_case_a(self) -> None:
        assert hit_rate_at_k(A_RANKED, A_JUDGMENTS, 5) == 1.0

    def test_hit_zero_when_none_in_top_k(self) -> None:
        # first relevant doc (d1) sits at rank 3; the k=2 window misses it
        assert hit_rate_at_k(["x1", "x2", "d1"], A_JUDGMENTS, 2) == 0.0

    def test_coverage_case_a(self) -> None:
        # 3 of top-5 judged (d1, d2, d3); x1, x2 unjudged
        assert judged_coverage_at_k(A_RANKED, A_JUDGMENTS, 5) == (
            pytest.approx(0.6)
        )

    def test_coverage_case_b(self) -> None:
        assert judged_coverage_at_k(B_RANKED, B_JUDGMENTS, 4) == (
            pytest.approx(0.75)
        )

    def test_coverage_distinguishes_unjudged_from_grade_zero(self) -> None:
        # c has an explicit grade-0 judgment -> it IS covered even though
        # irrelevant; only x is uncovered (SRS FR-07 core requirement).
        assert judged_coverage_at_k(B_RANKED, B_JUDGMENTS, 4) != (
            pytest.approx(0.5)
        )


class TestComputeAndAggregate:
    def test_compute_returns_all_metrics(self) -> None:
        metrics = compute_query_metrics(B_RANKED, B_JUDGMENTS, 4)
        assert set(metrics) == {
            "precision_at_k",
            "recall_at_k",
            "reciprocal_rank",
            "ndcg_at_k",
            "map_at_k",
            "hit_rate_at_k",
            "judged_coverage_at_k",
        }
        assert metrics["precision_at_k"] == pytest.approx(0.5)
        assert metrics["reciprocal_rank"] == pytest.approx(0.5)

    def test_aggregate_macro_average(self) -> None:
        per_query = [
            {"m": 0.4, "n": 1.0},
            {"m": 0.6, "n": 0.0},
            {"m": 0.5, "n": 0.5},
        ]
        agg = aggregate_metrics(per_query)
        assert agg["m"] == pytest.approx(0.5)
        assert agg["n"] == pytest.approx(0.5)

    def test_aggregate_empty(self) -> None:
        assert aggregate_metrics([]) == {}
