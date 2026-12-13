import { screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { renderWithProviders, stubApiRoutes } from "../test/utils";
import Overview from "./Overview";

const statusBody = {
  backend: { status: "up", app_name: "SearchLab", app_version: "0.1.0" },
  vespa: {
    status: "up",
    query_url: "http://vespa:8080",
    document_count: 42,
    detail: null,
  },
  embedding_model: {
    status: "up",
    model_name: "sentence-transformers/all-MiniLM-L6-v2",
    library_available: true,
    detail: null,
  },
  queries_executed: 17,
  timestamp: "2026-12-09T12:00:00Z",
};

const statsBody = {
  total_documents: 42,
  categories: [
    { category: "cloud", count: 20 },
    { category: "networking", count: 12 },
  ],
  jobs: { pending: 0, processing: 0, indexed: 50, failed: 2, duplicate: 3 },
};

describe("Overview page", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("renders subsystem status, index stats and query counter from the API", async () => {
    stubApiRoutes([
      { match: "/system/status", body: statusBody },
      { match: "/documents/stats", body: statsBody },
    ]);
    renderWithProviders(<Overview />);

    await waitFor(() => {
      expect(screen.getByText("42")).toBeInTheDocument();
    });
    expect(screen.getByText("Searches executed")).toBeInTheDocument();
    expect(screen.getByText("17")).toBeInTheDocument();
    expect(screen.getByText("Ingested (all time)")).toBeInTheDocument();
    expect(screen.getAllByText(/all-MiniLM-L6-v2/).length).toBeGreaterThan(0);
    expect(screen.getByText(/cloud: 20/)).toBeInTheDocument();
  });

  it("shows an error alert when the backend is unreachable", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockRejectedValue(new Error("network down")),
    );
    renderWithProviders(<Overview />);

    await waitFor(() => {
      expect(screen.getByText("Backend unreachable")).toBeInTheDocument();
    });
    expect(screen.getByText(/network down/)).toBeInTheDocument();
  });
});
