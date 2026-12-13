/** Search API types + TanStack Query hooks. */

import { useQuery } from "@tanstack/react-query";
import { apiGet, apiPost } from "./client";

export type Strategy = "lexical" | "vector" | "hybrid";
export type RankingProfile =
  | "bm25_only"
  | "vector_only"
  | "hybrid_weighted"
  | "hybrid_reranked";

export interface SearchFilters {
  category?: string;
  doc_type?: string;
  tags?: string[];
}

export interface RankingParameters {
  w_bm25?: number;
  w_vec?: number;
  tau?: number;
  w_title_match?: number;
}

export interface SearchRequest {
  query: string;
  strategy: Strategy;
  ranking_profile?: RankingProfile | null;
  limit?: number;
  filters?: SearchFilters;
  parameters?: RankingParameters;
}

export interface CompareRequest {
  query: string;
  limit?: number;
  filters?: SearchFilters;
  parameters?: RankingParameters;
}

export interface SearchResultItem {
  id: string;
  title: string;
  snippet: string;
  category: string;
  doc_type: string;
  source_filename: string | null;
  score: number;
  signals: Record<string, number>;
}

export interface SearchResponse {
  query: string;
  strategy: Strategy;
  ranking_profile: string;
  parameters_used: Record<string, number>;
  results: SearchResultItem[];
  total_results: number;
  latency_ms: number;
  embedding_latency_ms: number;
  vespa_query_latency_ms: number;
}

export interface StrategyResults {
  strategy: Strategy;
  ranking_profile: string;
  results: SearchResultItem[];
  total_results: number;
  latency_ms: number;
  vespa_query_latency_ms: number;
}

export interface OverlapEntry {
  document_id: string;
  title: string;
  strategies: string[];
  positions: Record<string, number>;
  unique_to: string | null;
}

export interface CompareResponse {
  query: string;
  limit: number;
  embedding_latency_ms: number;
  total_latency_ms: number;
  strategies: Record<string, StrategyResults>;
  overlap: OverlapEntry[];
}

export interface ProfileParameter {
  name: string;
  default: number;
  minimum: number;
  maximum: number;
  description: string;
}

export interface ProfileInfo {
  name: RankingProfile;
  strategies: Strategy[];
  parameters: ProfileParameter[];
  description: string;
}

export function runSearch(request: SearchRequest): Promise<SearchResponse> {
  return apiPost<SearchResponse>("/search", request);
}

export function runCompare(request: CompareRequest): Promise<CompareResponse> {
  return apiPost<CompareResponse>("/search/compare", request);
}

export function fetchProfiles(): Promise<{ profiles: ProfileInfo[] }> {
  return apiGet<{ profiles: ProfileInfo[] }>("/search/profiles");
}

export function useProfiles() {
  return useQuery({
    queryKey: ["profiles"],
    queryFn: fetchProfiles,
    staleTime: Infinity,
  });
}
