/** Evaluation API types + TanStack Query hooks (SRS FR-07). */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiGet, apiPost } from "./client";
import type { RankingProfile, Strategy } from "./search";

export interface EvaluationRunRequest {
  name?: string | null;
  strategy: Strategy;
  ranking_profile?: RankingProfile | null;
  limit?: number;
  k?: number;
  dataset_version?: string;
}

export interface EvaluationSummary {
  id: string;
  name: string | null;
  dataset_version: string;
  embedding_model: string;
  retrieval_strategy: string;
  ranking_profile: string;
  parameters: Record<string, number>;
  result_limit: number;
  k: number;
  metrics: Record<string, number>;
  status: "running" | "completed" | "failed";
  error: string | null;
  query_count: number;
  created_at: string;
  completed_at: string | null;
}

export interface EvaluationQueryResult {
  query_id: string;
  query_text: string;
  retrieved_ids: string[];
  ranking_scores: number[];
  precision_at_k: number;
  recall_at_k: number;
  reciprocal_rank: number;
  ndcg_at_k: number;
  map_at_k: number;
  hit_rate_at_k: number;
  judged_coverage: number;
  latency_ms: number;
}

export interface EvaluationDetail extends EvaluationSummary {
  results: EvaluationQueryResult[];
}

export interface JudgmentInfo {
  queries: number;
  judgments: number;
  judgment_source: string | null;
  dataset_version: string;
}

export const METRIC_LABELS: Record<string, string> = {
  precision_at_k: "Precision@10",
  recall_at_k: "Recall@10",
  reciprocal_rank: "MRR",
  ndcg_at_k: "NDCG@10",
  map_at_k: "MAP@10",
  hit_rate_at_k: "HitRate@10",
  judged_coverage_at_k: "Judged coverage",
};

export function runEvaluation(
  request: EvaluationRunRequest,
): Promise<{ evaluation_id: string; status: string; detail: string }> {
  return apiPost("/evaluations/run", request);
}

export function fetchEvaluations(): Promise<{
  evaluations: EvaluationSummary[];
}> {
  return apiGet("/evaluations");
}

export function fetchEvaluation(id: string): Promise<EvaluationDetail> {
  return apiGet(`/evaluations/${id}`);
}

export function fetchJudgmentInfo(
  datasetVersion?: string,
): Promise<JudgmentInfo> {
  const suffix = datasetVersion
    ? `?dataset_version=${encodeURIComponent(datasetVersion)}`
    : "";
  return apiGet(`/evaluations/judgments/info${suffix}`);
}

export function useEvaluations(pollWhileRunning: boolean) {
  return useQuery({
    queryKey: ["evaluations"],
    queryFn: fetchEvaluations,
    // A run in flight flips status from running to completed/failed.
    refetchInterval: pollWhileRunning ? 5000 : false,
  });
}

export function useEvaluation(id: string | null) {
  return useQuery({
    queryKey: ["evaluation", id],
    queryFn: () => fetchEvaluation(id as string),
    enabled: id !== null,
  });
}

export function useJudgmentInfo(datasetVersion?: string) {
  return useQuery({
    queryKey: ["judgmentInfo", datasetVersion],
    queryFn: () => fetchJudgmentInfo(datasetVersion),
  });
}

export function useRunEvaluation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: runEvaluation,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["evaluations"] });
    },
  });
}
