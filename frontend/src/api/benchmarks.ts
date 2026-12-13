/** Benchmark API types + TanStack Query hooks (SRS FR-08). */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiGet, apiPost } from "./client";
import type { RankingParameters, RankingProfile, Strategy } from "./search";

export interface BenchmarkRunRequest {
  strategy: Strategy;
  ranking_profile?: RankingProfile | null;
  parameters?: RankingParameters;
  query_count?: number;
  concurrency?: number;
  warmup_count?: number;
  limit?: number;
  dataset_version?: string;
}

export interface BenchmarkStats {
  count?: number;
  concurrency?: number;
  mean_ms?: number;
  p50_ms?: number;
  p90_ms?: number;
  p95_ms?: number;
  p99_ms?: number;
  min_ms?: number;
  max_ms?: number;
  wall_seconds?: number;
  throughput_qps?: number;
}

export interface BenchmarkSummary {
  id: string;
  strategy: string;
  ranking_profile: string;
  parameters: Record<string, number>;
  result_limit: number;
  query_count: number;
  concurrency: number;
  warmup_count: number;
  stats: BenchmarkStats;
  environment: Record<string, unknown>;
  status: "running" | "completed" | "failed";
  error: string | null;
  created_at: string;
  completed_at: string | null;
}

export function runBenchmark(
  request: BenchmarkRunRequest,
): Promise<{ benchmark_id: string; status: string; detail: string }> {
  return apiPost("/benchmarks/run", request);
}

export function fetchBenchmarks(): Promise<{
  benchmarks: BenchmarkSummary[];
}> {
  return apiGet("/benchmarks");
}

export function fetchBenchmark(id: string): Promise<BenchmarkSummary> {
  return apiGet(`/benchmarks/${id}`);
}

export function useBenchmarks(pollWhileRunning: boolean) {
  return useQuery({
    queryKey: ["benchmarks"],
    queryFn: fetchBenchmarks,
    refetchInterval: pollWhileRunning ? 5000 : false,
  });
}

export function useRunBenchmark() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: runBenchmark,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["benchmarks"] });
    },
  });
}
