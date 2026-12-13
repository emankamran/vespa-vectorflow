/** Phase 6-8 page tests: Playground, Experiments, Performance Lab. */

import { fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { renderWithProviders, stubApiRoutes } from "../test/utils";
import Experiments from "./Experiments";
import PerformanceLab from "./PerformanceLab";
import RankingPlayground from "./RankingPlayground";

const profilesBody = {
  profiles: [
    {
      name: "hybrid_weighted",
      strategies: ["hybrid"],
      parameters: [
        {
          name: "w_bm25",
          default: 0.5,
          minimum: 0,
          maximum: 2,
          description: "BM25 weight",
        },
        {
          name: "w_vec",
          default: 0.5,
          minimum: 0,
          maximum: 2,
          description: "Vector weight",
        },
      ],
      description: "fusion",
    },
    {
      name: "bm25_only",
      strategies: ["lexical"],
      parameters: [],
      description: "lexical",
    },
  ],
};

const experimentsBody = {
  experiments: [
    {
      id: "exp1",
      name: "heavy-lexical",
      description: null,
      dataset_version: "techdocs-v1",
      embedding_model: "all-MiniLM-L6-v2",
      retrieval_strategy: "hybrid",
      ranking_profile: "hybrid_weighted",
      parameters: { w_bm25: 0.8, w_vec: 0.2 },
      result_limit: 10,
      k: 10,
      status: "created",
      created_at: "2026-12-09T13:00:00Z",
      completed_at: null,
      evaluations: [
        {
          id: "eval1",
          name: "experiment:heavy-lexical",
          dataset_version: "techdocs-v1",
          embedding_model: "all-MiniLM-L6-v2",
          retrieval_strategy: "hybrid",
          ranking_profile: "hybrid_weighted",
          parameters: { w_bm25: 0.8, w_vec: 0.2 },
          result_limit: 10,
          k: 10,
          metrics: {
            precision_at_k: 0.7,
            recall_at_k: 0.7,
            reciprocal_rank: 0.99,
            ndcg_at_k: 0.9,
            map_at_k: 0.9,
            hit_rate_at_k: 1,
            judged_coverage_at_k: 0.9,
          },
          status: "completed",
          error: null,
          query_count: 50,
          created_at: "2026-12-09T13:01:00Z",
          completed_at: "2026-12-09T13:02:00Z",
        },
      ],
    },
  ],
};

const benchmarksBody = {
  benchmarks: [
    {
      id: "bench1",
      strategy: "hybrid",
      ranking_profile: "hybrid_weighted",
      parameters: {},
      result_limit: 10,
      query_count: 20,
      concurrency: 1,
      warmup_count: 5,
      stats: {
        count: 20,
        concurrency: 1,
        mean_ms: 812.3,
        p50_ms: 780.1,
        p90_ms: 950.5,
        p95_ms: 1010.2,
        p99_ms: 1200.7,
        min_ms: 700.0,
        max_ms: 1250.3,
        wall_seconds: 16.4,
        throughput_qps: 1.22,
      },
      environment: {
        python: "3.11.0",
        platform: "linux",
        embedding_model: "all-MiniLM-L6-v2",
      },
      status: "completed",
      error: null,
      created_at: "2026-12-09T13:00:00Z",
      completed_at: "2026-12-09T13:01:00Z",
    },
  ],
};

function stubAll() {
  return stubApiRoutes([
    { match: "/search/profiles", body: profilesBody },
    { match: "/experiments", body: experimentsBody },
    { match: "/benchmarks", body: benchmarksBody },
  ]);
}

describe("Ranking Playground", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("saves configuration A as an experiment with the tuned parameters", async () => {
    const fetchMock = vi.fn(
      async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = input.toString();
        const json = (body: unknown) =>
          new Response(JSON.stringify(body), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        if (url.includes("/search/profiles")) return json(profilesBody);
        if (url.includes("/search") && (init?.method ?? "GET") === "POST")
          return json({
            query: "q",
            strategy: "hybrid",
            ranking_profile: "hybrid_weighted",
            parameters_used: {},
            results: [],
            total_results: 0,
            latency_ms: 1,
            embedding_latency_ms: 0,
            vespa_query_latency_ms: 1,
          });
        if (url.includes("/experiments"))
          return json({
            ...experimentsBody.experiments[0],
            evaluations: [],
          });
        return json({ error: { code: "x", message: "no stub" } }, 404);
      },
    );
    vi.stubGlobal("fetch", fetchMock);

    renderWithProviders(<RankingPlayground />);
    await waitFor(() => {
      expect(screen.getByText("w_bm25")).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText("Experiment name"), {
      target: { value: "my-tune" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save as experiment" }));

    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([url, init]) =>
          url.toString().includes("/experiments") &&
          (init as RequestInit).method === "POST" &&
          JSON.parse((init as RequestInit).body as string).name === "my-tune",
      );
      expect(call).toBeDefined();
      const body = JSON.parse((call![1] as RequestInit).body as string);
      expect(body.strategy).toBe("hybrid");
      expect(body.ranking_profile).toBe("hybrid_weighted");
      expect(body.parameters).toEqual({});
      expect(body.dataset_version).toBe("techdocs-v1");
    });
  });
});

describe("Experiments page", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("lists experiments with their evaluation metrics", async () => {
    stubAll();
    renderWithProviders(<Experiments />);
    await waitFor(() => {
      // the name appears in the card and the baseline select options
      expect(screen.getAllByText("heavy-lexical").length).toBeGreaterThan(0);
    });
    expect(screen.getByText(/best NDCG@10 0.900/)).toBeInTheDocument();
    expect(screen.getByText(/w_bm25=0.8 w_vec=0.2/)).toBeInTheDocument();
  });

  it("starts an evaluation when Evaluate is clicked", async () => {
    const fetchMock = vi.fn(
      async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = input.toString();
        const method = init?.method ?? "GET";
        const json = (body: unknown, status = 200) =>
          new Response(JSON.stringify(body), {
            status,
            headers: { "Content-Type": "application/json" },
          });
        if (url.includes("/search/profiles")) return json(profilesBody);
        if (url.includes("/experiments/exp1/evaluate") && method === "POST")
          return json({
            experiment_id: "exp1",
            evaluation_id: "eval2",
            status: "running",
            detail: "scheduled",
          });
        if (url.includes("/experiments")) return json(experimentsBody);
        return json({ error: { code: "x", message: "no stub" } }, 404);
      },
    );
    vi.stubGlobal("fetch", fetchMock);

    renderWithProviders(<Experiments />);
    await waitFor(() => {
      expect(screen.getAllByText("heavy-lexical").length).toBeGreaterThan(0);
    });
    fireEvent.click(screen.getByRole("button", { name: "Evaluate" }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([url, init]) =>
          url.toString().includes("/experiments/exp1/evaluate") &&
          (init as RequestInit).method === "POST",
      );
      expect(call).toBeDefined();
    });
  });
});

describe("Performance Lab", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("lists benchmark history with measured stats", async () => {
    stubAll();
    renderWithProviders(<PerformanceLab />);
    await waitFor(() => {
      expect(screen.getByText(/hybrid \/ hybrid_weighted/)).toBeInTheDocument();
    });
    expect(screen.getByText("780.1 ms")).toBeInTheDocument();
    expect(screen.getByText("1.22 qps")).toBeInTheDocument();
  });

  it("schedules a benchmark with the chosen configuration", async () => {
    const fetchMock = vi.fn(
      async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = input.toString();
        const method = init?.method ?? "GET";
        const json = (body: unknown, status = 200) =>
          new Response(JSON.stringify(body), {
            status,
            headers: { "Content-Type": "application/json" },
          });
        if (url.includes("/benchmarks/run") && method === "POST")
          return json({ benchmark_id: "b2", status: "running", detail: "ok" }, 202);
        if (url.includes("/benchmarks")) return json(benchmarksBody);
        return json({ error: { code: "x", message: "no stub" } }, 404);
      },
    );
    vi.stubGlobal("fetch", fetchMock);

    renderWithProviders(<PerformanceLab />);
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Run benchmark" })).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: "Run benchmark" }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([url, init]) =>
          url.toString().includes("/benchmarks/run") &&
          (init as RequestInit).method === "POST",
      );
      expect(call).toBeDefined();
      const body = JSON.parse((call![1] as RequestInit).body as string);
      expect(body.strategy).toBe("hybrid");
      expect(body.query_count).toBe(20);
      expect(body.concurrency).toBe(1);
      expect(body.warmup_count).toBe(5);
    });
  });
});
