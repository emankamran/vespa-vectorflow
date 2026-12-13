/** Experiment API types + TanStack Query hooks (SRS FR-06). */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiGet, apiPost } from "./client";
import type { EvaluationSummary } from "./evaluations";
import type { RankingParameters, RankingProfile, Strategy } from "./search";

export interface ExperimentCreateRequest {
  name: string;
  description?: string | null;
  strategy: Strategy;
  ranking_profile?: RankingProfile | null;
  parameters?: RankingParameters;
  limit?: number;
  k?: number;
  dataset_version?: string;
}

export interface ExperimentSummary {
  id: string;
  name: string;
  description: string | null;
  dataset_version: string;
  embedding_model: string;
  retrieval_strategy: string;
  ranking_profile: string;
  parameters: Record<string, number>;
  result_limit: number;
  k: number;
  status: string;
  created_at: string;
  completed_at: string | null;
  evaluations: EvaluationSummary[];
}

export function createExperiment(
  request: ExperimentCreateRequest,
): Promise<ExperimentSummary> {
  return apiPost("/experiments", request);
}

export function fetchExperiments(): Promise<{
  experiments: ExperimentSummary[];
}> {
  return apiGet("/experiments");
}

export function fetchExperiment(id: string): Promise<ExperimentSummary> {
  return apiGet(`/experiments/${id}`);
}

export function evaluateExperiment(id: string): Promise<{
  experiment_id: string;
  evaluation_id: string;
  status: string;
  detail: string;
}> {
  return apiPost(`/experiments/${id}/evaluate`, {});
}

export function useExperiments(pollWhileRunning: boolean) {
  return useQuery({
    queryKey: ["experiments"],
    queryFn: fetchExperiments,
    refetchInterval: pollWhileRunning ? 5000 : false,
  });
}

export function useExperiment(id: string | null) {
  return useQuery({
    queryKey: ["experiment", id],
    queryFn: () => fetchExperiment(id as string),
    enabled: id !== null,
  });
}

export function useCreateExperiment() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: createExperiment,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["experiments"] });
    },
  });
}

export function useEvaluateExperiment() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: evaluateExperiment,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["experiments"] });
      queryClient.invalidateQueries({ queryKey: ["experiment"] });
      queryClient.invalidateQueries({ queryKey: ["evaluations"] });
    },
  });
}
