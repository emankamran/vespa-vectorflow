import {
  fireEvent,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { renderWithProviders, stubApiRoutes } from "../test/utils";
import SearchExplorer from "./SearchExplorer";

const profilesBody = {
  profiles: [
    {
      name: "bm25_only",
      strategies: ["lexical"],
      parameters: [],
      description: "lexical only",
    },
    {
      name: "vector_only",
      strategies: ["vector"],
      parameters: [],
      description: "vector only",
    },
    {
      name: "hybrid_weighted",
      strategies: ["hybrid"],
      parameters: [
        { name: "w_bm25", default: 0.5, minimum: 0, maximum: 2, description: "bm25 weight" },
        { name: "w_vec", default: 0.5, minimum: 0, maximum: 2, description: "vec weight" },
        { name: "tau", default: 5, minimum: 0.1, maximum: 100, description: "scale" },
      ],
      description: "weighted fusion",
    },
  ],
};

const searchBody = {
  query: "vector search",
  strategy: "hybrid",
  ranking_profile: "hybrid_weighted",
  parameters_used: { w_bm25: 0.5, w_vec: 0.5, tau: 5 },
  results: [
    {
      id: "doc1",
      title: "Vector search overview",
      snippet: "dense <hi>embeddings</hi> for retrieval",
      category: "ml",
      doc_type: "txt",
      source_filename: "overview.txt",
      score: 0.8123,
      signals: { "bm25(title)": 0.4231, "closeness(field,embedding)": 0.7 },
    },
  ],
  total_results: 1,
  latency_ms: 42.1,
  embedding_latency_ms: 5.2,
  vespa_query_latency_ms: 30.4,
};

describe("SearchExplorer", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("executes a search and renders results with signals and latency", async () => {
    const fetchMock = stubApiRoutes([
      { match: "/search/profiles", body: profilesBody },
      { match: "/search", body: searchBody },
    ]);

    renderWithProviders(<SearchExplorer />);

    // Wait for profile metadata (and its parameter inputs) to load first —
    // the request includes parameter defaults from that metadata.
    await screen.findByText("w_bm25");

    const input = screen.getByTestId("search-input");
    fireEvent.change(input, { target: { value: "vector search" } });
    fireEvent.click(screen.getByRole("button", { name: /Search/ }));

    await waitFor(() => {
      expect(screen.getByText("Vector search overview")).toBeInTheDocument();
    });

    // request body shape sent to the backend
    const searchCall = fetchMock.mock.calls.find(([url]) =>
      url.toString().endsWith("/search"),
    ) as [RequestInfo, RequestInit] | undefined;
    const requestBody = JSON.parse(searchCall?.[1]?.body as string);
    expect(requestBody).toMatchObject({
      query: "vector search",
      strategy: "hybrid",
      ranking_profile: "hybrid_weighted",
      limit: 10,
    });
    expect(requestBody.parameters).toMatchObject({ tau: 5 });

    // latency line
    expect(screen.getByText(/embedding 5\.2 ms/)).toBeInTheDocument();
    // highlighted snippet rendered safely
    expect(screen.getByText(/embeddings/)).toBeInTheDocument();
  });

  it("shows ranking parameters for the selected profile", async () => {
    stubApiRoutes([{ match: "/search/profiles", body: profilesBody }]);
    renderWithProviders(<SearchExplorer />);

    await waitFor(() => {
      expect(screen.getByText("w_bm25")).toBeInTheDocument();
    });
    expect(screen.getByText("w_vec")).toBeInTheDocument();
    expect(screen.getByText("tau")).toBeInTheDocument();
  });

  it("renders the three-strategy comparison with overlap", async () => {
    const compareBody = {
      query: "test",
      limit: 10,
      embedding_latency_ms: 4,
      total_latency_ms: 20,
      strategies: {
        lexical: {
          strategy: "lexical",
          ranking_profile: "bm25_only",
          results: [
            { id: "doc1", title: "Shared doc", snippet: "", category: "", doc_type: "", source_filename: "", score: 1.2, signals: {} },
          ],
          total_results: 1,
          latency_ms: 3,
          vespa_query_latency_ms: 2,
        },
        vector: {
          strategy: "vector",
          ranking_profile: "vector_only",
          results: [
            { id: "doc1", title: "Shared doc", snippet: "", category: "", doc_type: "", source_filename: "", score: 0.9, signals: {} },
          ],
          total_results: 1,
          latency_ms: 4,
          vespa_query_latency_ms: 3,
        },
        hybrid: {
          strategy: "hybrid",
          ranking_profile: "hybrid_weighted",
          results: [],
          total_results: 0,
          latency_ms: 5,
          vespa_query_latency_ms: 4,
        },
      },
      overlap: [
        {
          document_id: "doc1",
          title: "Shared doc",
          strategies: ["hybrid", "lexical", "vector"],
          positions: { lexical: 1, vector: 1 },
          unique_to: null,
        },
      ],
    };
    stubApiRoutes([
      { match: "/search/profiles", body: profilesBody },
      { match: "/search/compare", body: compareBody },
    ]);

    renderWithProviders(<SearchExplorer />);
    fireEvent.change(screen.getByTestId("search-input"), {
      target: { value: "test" },
    });
    fireEvent.click(screen.getByLabelText("Compare all strategies"));
    fireEvent.click(screen.getByRole("button", { name: /Search/ }));

    await waitFor(() => {
      expect(screen.getByText("Overlap analysis")).toBeInTheDocument();
    });
    expect(screen.getByText("Shared doc")).toBeInTheDocument();
  });
});
