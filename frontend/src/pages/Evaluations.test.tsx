import { fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { renderWithProviders, stubApiRoutes } from "../test/utils";
import Evaluations from "./Evaluations";

const judgmentInfoBody = {
  queries: 50,
  judgments: 1246,
  judgment_source: "manual-pooled",
  dataset_version: "techdocs-v1",
};

const profilesBody = {
  profiles: [
    {
      name: "hybrid_weighted",
      strategies: ["hybrid"],
      parameters: [],
      description: "fusion",
    },
    {
      name: "hybrid_reranked",
      strategies: ["hybrid"],
      parameters: [],
      description: "two-phase",
    },
    {
      name: "bm25_only",
      strategies: ["lexical"],
      parameters: [],
      description: "lexical",
    },
  ],
};

const evaluationsBody = {
  evaluations: [
    {
      id: "run00001",
      name: "hybrid-baseline",
      dataset_version: "techdocs-v1",
      embedding_model: "all-MiniLM-L6-v2",
      retrieval_strategy: "hybrid",
      ranking_profile: "hybrid_weighted",
      parameters: { w_bm25: 0.5, w_vec: 0.5, tau: 8.92 },
      result_limit: 10,
      k: 10,
      metrics: {
        precision_at_k: 0.666,
        recall_at_k: 0.716,
        reciprocal_rank: 0.98,
        ndcg_at_k: 0.844,
        map_at_k: 0.906,
        hit_rate_at_k: 1,
        judged_coverage_at_k: 0.924,
      },
      status: "completed",
      error: null,
      query_count: 50,
      created_at: "2026-12-09T12:00:00Z",
      completed_at: "2026-12-09T12:01:00Z",
    },
  ],
};

function stubEvaluationsApi() {
  return stubApiRoutes([
    { match: "judgments/info", body: judgmentInfoBody },
    { match: "/search/profiles", body: profilesBody },
    { match: "/evaluations", body: evaluationsBody },
  ]);
}

describe("Evaluations page", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("shows judgment-set status and the run history with metrics", async () => {
    stubEvaluationsApi();
    renderWithProviders(<Evaluations />);

    await waitFor(() => {
      expect(screen.getByText("hybrid-baseline")).toBeInTheDocument();
    });
    expect(screen.getByText("50 queries")).toBeInTheDocument();
    expect(screen.getByText("1246 graded judgments")).toBeInTheDocument();
    // judgment source text is split across text nodes — substring match
    expect(screen.getByText(/manual-pooled/)).toBeInTheDocument();
    // aggregate metrics render in the run table
    expect(screen.getByText("0.844")).toBeInTheDocument();
  });

  it("schedules a run with the selected strategy and profile", async () => {
    const fetchMock = vi.fn(
      async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = input.toString();
        const method = init?.method ?? "GET";
        const json = (body: unknown, status = 200) =>
          new Response(JSON.stringify(body), {
            status,
            headers: { "Content-Type": "application/json" },
          });
        if (url.includes("judgments/info")) return json(judgmentInfoBody);
        if (url.includes("/search/profiles")) return json(profilesBody);
        if (url.includes("/evaluations/run") && method === "POST") {
          return json(
            {
              evaluation_id: "newrun",
              status: "running",
              detail: "scheduled",
            },
            202,
          );
        }
        if (url.includes("/evaluations")) return json(evaluationsBody);
        return json({ error: { code: "x", message: "no stub" } }, 404);
      },
    );
    vi.stubGlobal("fetch", fetchMock);

    renderWithProviders(<Evaluations />);
    await waitFor(() => {
      expect(screen.getByText("hybrid-baseline")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Run evaluation" }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([url, init]) =>
          url.toString().includes("/evaluations/run") &&
          (init as RequestInit).method === "POST",
      );
      expect(call).toBeDefined();
      const body = JSON.parse((call![1] as RequestInit).body as string);
      expect(body.strategy).toBe("hybrid");
      expect(body.ranking_profile).toBe("hybrid_weighted");
      expect(body.k).toBe(10);
      expect(body.dataset_version).toBe("techdocs-v1");
    });
  });
});
