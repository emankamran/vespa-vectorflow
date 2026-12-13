/** Documents API types + TanStack Query hooks. */

import {
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { apiGet, apiRequest } from "./client";

export interface IngestJob {
  id: string;
  filename: string;
  status: "pending" | "processing" | "indexed" | "failed" | "duplicate";
  error: string | null;
  content_hash: string | null;
  document_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface DocumentSummary {
  id: string;
  title: string;
  category: string;
  doc_type: string;
  tags: string[];
  source_filename: string;
  content_hash: string;
  created_at: number | null;
  indexed_at: number | null;
  embedding_model: string;
}

export interface DocumentListResponse {
  total: number;
  limit: number;
  offset: number;
  documents: DocumentSummary[];
}

export interface DocumentStats {
  total_documents: number | null;
  categories: { category: string; count: number }[];
  jobs: Record<string, number>;
}

export interface UploadResponse {
  jobs: IngestJob[];
}

export function uploadDocuments(files: File[]): Promise<UploadResponse> {
  const form = new FormData();
  for (const file of files) {
    form.append("files", file);
  }
  // No explicit Content-Type: the browser sets the multipart boundary.
  return apiRequest<UploadResponse>("/documents/upload", {
    method: "POST",
    body: form,
  });
}

export function fetchDocuments(params: {
  limit: number;
  offset: number;
  category?: string;
}): Promise<DocumentListResponse> {
  const search = new URLSearchParams({
    limit: String(params.limit),
    offset: String(params.offset),
  });
  if (params.category) search.set("category", params.category);
  return apiGet<DocumentListResponse>(`/documents?${search.toString()}`);
}

export function fetchJobs(limit: number): Promise<IngestJob[]> {
  return apiGet<IngestJob[]>(`/documents/jobs?limit=${limit}`);
}

export function fetchDocumentStats(): Promise<DocumentStats> {
  return apiGet<DocumentStats>("/documents/stats");
}

export function removeDocument(id: string): Promise<{ status: string }> {
  return apiRequest<{ status: string }>(`/documents/${id}`, {
    method: "DELETE",
  });
}

export function useDocuments(limit: number, offset: number, category?: string) {
  return useQuery({
    queryKey: ["documents", limit, offset, category ?? ""],
    queryFn: () => fetchDocuments({ limit, offset, category }),
  });
}

/** Polls while jobs are in flight, stops once all are terminal. */
export function useJobs(limit: number) {
  return useQuery({
    queryKey: ["jobs", limit],
    queryFn: () => fetchJobs(limit),
    refetchInterval: (query) => {
      const jobs = query.state.data;
      if (
        jobs?.some((j) => j.status === "pending" || j.status === "processing")
      ) {
        return 2000;
      }
      return false;
    },
  });
}

export function useDocumentStats() {
  return useQuery({
    queryKey: ["document-stats"],
    queryFn: fetchDocumentStats,
  });
}

export function useUploadDocuments() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: uploadDocuments,
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["jobs"] });
      void queryClient.invalidateQueries({ queryKey: ["document-stats"] });
    },
  });
}

export function useDeleteDocument() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => removeDocument(id),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["documents"] });
      void queryClient.invalidateQueries({ queryKey: ["document-stats"] });
      void queryClient.invalidateQueries({ queryKey: ["jobs"] });
    },
  });
}
