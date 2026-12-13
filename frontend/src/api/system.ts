/** System status API types + TanStack Query hook. */

import { useQuery } from "@tanstack/react-query";
import { apiGet } from "./client";

export type SubsystemState = "up" | "down";

export interface BackendStatus {
  status: SubsystemState;
  app_name: string;
  app_version: string;
}

export interface VespaStatus {
  status: SubsystemState;
  query_url: string;
  document_count: number | null;
  detail: string | null;
}

export interface EmbeddingModelStatus {
  status: SubsystemState;
  model_name: string;
  library_available: boolean;
  detail: string | null;
}

export interface SystemStatusResponse {
  backend: BackendStatus;
  vespa: VespaStatus;
  embedding_model: EmbeddingModelStatus;
  queries_executed: number;
  timestamp: string;
}

export function fetchSystemStatus(): Promise<SystemStatusResponse> {
  return apiGet<SystemStatusResponse>("/system/status");
}

export function useSystemStatus() {
  return useQuery({
    queryKey: ["system-status"],
    queryFn: fetchSystemStatus,
  });
}
