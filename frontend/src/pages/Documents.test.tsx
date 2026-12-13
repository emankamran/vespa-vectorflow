import { fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { renderWithProviders, stubApiRoutes } from "../test/utils";
import Documents from "./Documents";
import { uploadDocuments } from "../api/documents";

const documentsBody = {
  total: 2,
  limit: 20,
  offset: 0,
  documents: [
    {
      id: "abc111",
      title: "Penguin facts",
      category: "nature",
      doc_type: "txt",
      tags: [],
      source_filename: "penguin.txt",
      content_hash: "h1",
      created_at: 1796566000000,
      indexed_at: 1796566000000,
      embedding_model: "all-MiniLM-L6-v2",
    },
    {
      id: "def222",
      title: "Kubernetes nodes",
      category: "cloud",
      doc_type: "md",
      tags: [],
      source_filename: "k8s.md",
      content_hash: "h2",
      created_at: 1796566000000,
      indexed_at: 1796566000000,
      embedding_model: "all-MiniLM-L6-v2",
    },
  ],
};

const statsBody = {
  total_documents: 2,
  categories: [
    { category: "nature", count: 1 },
    { category: "cloud", count: 1 },
  ],
  jobs: { pending: 0, processing: 0, indexed: 2, failed: 0, duplicate: 0 },
};

const jobsBody = [
  {
    id: "job1",
    filename: "penguin.txt",
    status: "indexed",
    error: null,
    content_hash: "h1",
    document_id: "abc111",
    created_at: "2026-12-09T10:00:00Z",
    updated_at: "2026-12-09T10:00:00Z",
  },
];

function stubDocumentsApi() {
  return stubApiRoutes([
    { match: /\/documents\?/, body: documentsBody },
    { match: "/documents/stats", body: statsBody },
    { match: "/documents/jobs", body: jobsBody },
  ]);
}

describe("Documents page", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("lists documents and statistics", async () => {
    stubDocumentsApi();
    renderWithProviders(<Documents />);

    await waitFor(() => {
      expect(screen.getByText("Penguin facts")).toBeInTheDocument();
    });
    expect(screen.getByText("Kubernetes nodes")).toBeInTheDocument();
    expect(screen.getByText("2 documents")).toBeInTheDocument();
    // filename appears in both the document table and the jobs feed
    expect(screen.getAllByText("penguin.txt").length).toBeGreaterThan(0);
  });

  it("deletes a document after confirmation", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = input.toString();
      const method = init?.method ?? "GET";
      const json = (body: unknown) =>
        new Response(JSON.stringify(body), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      if (url.includes("/documents/abc111") && method === "DELETE") {
        return json({ status: "deleted" });
      }
      if (url.includes("/documents?")) return json(documentsBody);
      if (url.includes("/documents/stats")) return json(statsBody);
      if (url.includes("/documents/jobs")) return json(jobsBody);
      return new Response(JSON.stringify({}), { status: 404 });
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithProviders(<Documents />);
    await waitFor(() => {
      expect(screen.getByText("Penguin facts")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByLabelText("Delete Penguin facts"));
    expect(await screen.findByText("Delete document")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));

    await waitFor(() => {
      const deleteCall = fetchMock.mock.calls.find(
        ([url, init]) =>
          url.toString().includes("/documents/abc111") &&
          (init as RequestInit).method === "DELETE",
      );
      expect(deleteCall).toBeDefined();
    });
  });
});

describe("uploadDocuments", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("posts multipart form data without forcing a JSON content type", async () => {
    const fetchMock = vi.fn(async () =>
      new Response(JSON.stringify({ jobs: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    const file = new File(["hello world"], "notes.txt", { type: "text/plain" });
    await uploadDocuments([file]);

    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toContain("/documents/upload");
    expect(init.body).toBeInstanceOf(FormData);
    // no JSON content type: the browser must set the multipart boundary
    const headers = new Headers(init.headers);
    expect(headers.get("Content-Type") ?? "").not.toContain(
      "application/json",
    );
  });
});
