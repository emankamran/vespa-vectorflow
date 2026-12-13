# SearchLab — System Architecture (Phase 0)

**Status:** Draft v1 — awaiting review approval
**Date:** 2026-12-06
**Scope:** Architecture, repository structure, component responsibilities, data flow, Vespa schema design, API design, implementation plan, decisions and risks.

---

## 1. Overview

SearchLab is a search-engineering experimentation platform built on **Vespa** (the actual search engine and vector database — no substitutes). It implements lexical (BM25), semantic (HNSW vector), and hybrid retrieval, with configurable Vespa ranking profiles, a real relevance-evaluation engine, experiment management, and performance benchmarking.

Five modular components:

| # | Component | Technology | Runs as |
|---|-----------|------------|---------|
| 1 | Frontend (Search Explorer UI) | React + TypeScript + Vite + Mantine + Recharts + TanStack Query | Container (Vite dev, later nginx) |
| 2 | Backend API | Python 3.11 + FastAPI + Pydantic + httpx | Container |
| 3 | Search infrastructure | Vespa (application package: schema, services, rank profiles) | Container |
| 4 | Embedding service | sentence-transformers `all-MiniLM-L6-v2` (384-dim, L2-normalized) | Inside backend process |
| 5 | Evaluation & benchmark engine | Pure-Python metrics + asyncio load generator | Inside backend process |

```
                        USER (browser)
                             |
                             v
                FRONTEND (React/Vite/Mantine)
                     |  REST /api/v1/*  (httpx fetch)
                     v
                BACKEND (FastAPI)
        ┌────────────┼────────────────┐
        v            v                v
  DOCUMENT       SEARCH API      EXPERIMENTS /
  SERVICE        (strategy →     EVALUATION /
  (extract,      YQL builder)    BENCHMARK ENGINE
  hash, embed)        |                |
        |            |                |
        v            v                v
  EMBEDDING     VESPA QUERY API   METRICS (pure Python)
  (MiniLM)      (YQL + ranking)   SQLITE (metadata store)
                     |
                     v
              ┌──────────────────────────────┐
              │            VESPA             │
              │  schema: doc                │
              │  index: BM25 + HNSW(384d)   │
              │  rank profiles: bm25_only,  │
              │  vector_only, hybrid_weighted│
              │  hybrid_reranked             │
              └──────────────────────────────┘
```

### Why Vespa

- Single engine that natively does **both** inverted-index BM25 retrieval and **HNSW approximate nearest-neighbour** search over the same documents, so hybrid search is one query, not a client-side merge.
- Ranking is configured in the schema as **rank profiles** (first/second-phase expressions, match-features) — exactly what a "ranking playground" needs.
- Production-grade query API (YQL), document feed API, structured filtering, and per-hit explain/feature inspection.

---

## 2. Repository structure

```
vectorflow/                        # repo root (folder name predates project; see §11 Q4)
├── backend/
│   ├── pyproject.toml
│   ├── Dockerfile
│   ├── app/
│   │   ├── main.py                # FastAPI app factory, router registration, startup
│   │   ├── core/
│   │   │   ├── config.py          # pydantic-settings: env vars (VESPA_URL, model name, limits)
│   │   │   └── errors.py          # API error envelope + exception handlers
│   │   ├── api/v1/                # routers: documents, search, evaluations, experiments,
│   │   │                          #   benchmarks, system (health/status)
│   │   ├── schemas/               # Pydantic request/response models (typed API contract)
│   │   ├── services/
│   │   │   ├── extraction.py      # PDF/TXT/MD/CSV → text (pypdf + stdlib)
│   │   │   ├── embeddings.py      # sentence-transformers wrapper, hash-keyed cache
│   │   │   ├── vespa_client.py    # httpx wrapper: query, feed, get, delete (Query API + Document V3)
│   │   │   ├── document_service.py# ingestion orchestration, validation, dedupe, job status
│   │   │   ├── search_service.py  # per-strategy YQL builders + Vespa response mapping
│   │   │   ├── metrics.py         # pure IR metrics: P@k, R@k, MRR, NDCG@k, MAP, hit rate
│   │   │   ├── evaluation_service.py
│   │   │   ├── experiment_service.py
│   │   │   └── benchmark_service.py  # asyncio load generator + latency statistics
│   │   ├── db/
│   │   │   ├── database.py        # sqlite3 connection + schema bootstrap (WAL mode)
│   │   │   └── repositories/      # queries, judgments, experiments, results, benchmarks, jobs, query_log
│   │   └── cli.py                 # `python -m app.cli seed` (dataset seeding)
│   └── tests/
│       ├── unit/                  # pytest, no Vespa required (metrics, extraction, YQL builders, stats)
│       └── integration/           # pytest against a real local Vespa (marked, separate run)
├── frontend/
│   ├── package.json  vite.config.ts  tsconfig.json  Dockerfile
│   └── src/
│       ├── main.tsx  App.tsx       # router: 8 pages per SRS §5.2
│       ├── api/                    # typed client + TanStack Query hooks
│       ├── types/                  # shared API types
│       ├── pages/                  # Overview, SearchExplorer, Documents, RankingPlayground,
│       │                            #   Evaluations, Experiments, PerformanceLab, Settings
│       └── components/             # ResultCard, SignalPanel, MetricTile, LatencyChart, ...
│   └── tests/                      # Vitest + React Testing Library; Playwright e2e at repo root
├── vespa/                          # Vespa application package (deployed as-is)
│   ├── schemas/doc.sd
│   ├── services.xml
│   └── hosts.xml
├── dataset/
│   ├── corpus/documents.jsonl      # 500–1,000 documents
│   ├── queries/eval_queries.jsonl  # 30–50 queries
│   ├── judgments/judgments.jsonl   # graded 0–3 judgments
│   └── DATASET.md                  # sources, licenses, preparation, version
├── scripts/
│   ├── deploy_vespa.py             # zip app package → POST to config server (no CLI dependency)
│   └── wait_for_vespa.sh
├── e2e/                            # Playwright specs
├── docs/                           # ARCHITECTURE.md (this file), API.md, reports (Phases 5–8)
├── docker-compose.yml
├── .env.example
├── DEVELOPMENT_PROGRESS.md
└── README.md
```

Monorepo, single docker-compose. Deployment scripts are plain Python/bash — no extra orchestration tooling.

---

## 3. Component responsibilities

**Backend (`app/services/`)** — all business logic; API layer is thin.

- `vespa_client.py`: the *only* component that talks to Vespa. Two Vespa HTTP APIs:
  - Query API (`POST /search/` on container port 8080) with YQL, `ranking.profile`, `input.query(...)` tensors, `hits`, `timeout`, filters. Response parsing incl. `match-features` per hit.
  - Document V3 feed API (`POST /document/v1/searchlab/doc/docid/<id>`) for put/get/delete.
- `embeddings.py`: singleton `SentenceTransformer` load; L2-normalized float32 vectors (384-d). Embeddings are cached by content hash so unchanged documents are never re-embedded (FR-02).
- `document_service.py`: validate file type/size → extract text → sha256 hash → dedupe check (YQL on `content_hash`) → embed → feed to Vespa → record job status (pending → processing → indexed/failed) in SQLite.
- `search_service.py`: builds the per-strategy Vespa request (see §6.2); maps Vespa hits (incl. signals from `match-features`) to API response models. **No result fabrication** — every score shown is what Vespa returned.
- `metrics.py`: pure functions, fully unit-tested, no I/O (see §7).
- `benchmark_service.py`: asyncio workers with bounded concurrency; separates end-to-end latency, embedding latency, and Vespa-only latency; percentile stats from real measurements only.

**Frontend** — presentation and interaction only; calls only the backend REST API. Never talks to Vespa. All numbers displayed come from API responses; nothing is simulated (SRS §2.3).

**Vespa** — the source of truth for documents, embeddings, text indexes, HNSW graph, and all ranking. Retrieval and ranking always execute inside Vespa.

**SQLite** — application metadata only: ingestion jobs, evaluation queries/judgments, experiments + per-query results, benchmark runs, query log. **Never** a shadow copy of the document index (SRS §6.7). Repository-pattern isolation keeps a PostgreSQL migration open.

---

## 4. Data flow

### 4.1 Ingestion

```
upload (multipart) ─▶ validate type/size ─▶ extract text ─▶ sha256 hash
   ─▶ dedupe: YQL `content_hash = "..."` exists? ─▶ embed (cached) ─▶ Vespa Document V3 PUT
   ─▶ SQLite: job status; on any failure → status=failed + error message
```

Runs as a FastAPI background task (in-process — acceptable for local single-user use; limitation noted in §10 R7). Duplicate content hash → 409-style response with existing document id (FR-01.9).

### 4.2 Query

```
POST /api/v1/search {query, strategy, profile, limit, filters}
  ─▶ validate (unknown strategy/profile → 422)
  ─▶ if strategy ∈ {vector, hybrid}: embed query (measured: embedding_latency_ms)
  ─▶ build YQL + ranking profile + filters (see §6.2)
  ─▶ POST Vespa Query API (measured: vespa_query_latency_ms)
  ─▶ map hits → results (title, snippet, score, signals from match-features)
  ─▶ response incl. latency breakdown (end-to-end vs embedding vs Vespa)
  ─▶ log query (SQLite) for the dashboard's query counter
```

### 4.3 Comparison (`/search/compare`)

One query executed against all three strategies in one request; backend returns three result lists plus overlap analysis (docs in multiple strategies, unique to one, position deltas). Overlap is computed, not simulated.

### 4.4 Evaluation run

```
POST /evaluations/run {profile/strategy set, dataset_version, limit}
  ─▶ load queries + judgments (SQLite)
  ─▶ per query: real Vespa search → retrieved ids + scores
  ─▶ compute per-query metrics (metrics.py) → aggregate
  ─▶ persist run + per-query results (retrieved ids, scores, metrics, latency)
```

### 4.5 Benchmark run

```
POST /benchmarks/run {strategy, profile, queries, concurrency, timeout}
  ─▶ warm-up phase (default 50, measured separately, discarded)
  ─▶ measured phase: asyncio workers, per-request latency end-to-end + embed-only + Vespa-only
  ─▶ stats: mean, p50, p90, p95, p99, QPS, error rate; environment info recorded
```

---

## 5. Vespa application package design

### 5.1 `services.xml` (single node)

```xml
<services version="1.0">
  <container id="searchlab-container" version="1.0">
    <search/>
    <document-api/>
    <nodes><node hostalias="node1"/></nodes>
  </container>
  <content id="searchlab-content" version="1.0">
    <redundancy>1</redundancy>
    <documents><document type="doc" mode="index"/></documents>
    <nodes><node hostalias="node1"/></nodes>
  </content>
</services>
```

### 5.2 `schemas/doc.sd` (draft — exact syntax validated in Phase 1–2 integration tests)

```
schema doc {
  document doc {
    field title type string {
      indexing: summary | index
      index { enable-bm25 }
    }
    field content type string {
      indexing: summary | index
      index { enable-bm25 }
    }
    field category type string {
      indexing: summary | attribute
      match: exact                      # structured filter
    }
    field tags type array<string> {
      indexing: summary | attribute
      match: exact
    }
    field source_filename type string { indexing: summary | attribute }
    field content_hash    type string { indexing: summary | attribute }
    field doc_type        type string { indexing: summary | attribute, match: exact }
    field author          type string { indexing: summary | attribute }
    field url             type string { indexing: summary | attribute }
    field created_at      type long   { indexing: summary | attribute }
    field indexed_at      type long   { indexing: summary | attribute }
    field embedding_model type string { indexing: summary | attribute }
    field embedding type tensor<float>(x[384]) {
      indexing: summary | attribute | index
      attribute { distance-metric: prenormalized-angular }   # embeddings are L2-normalized
      index { hnsw { max-links-per-node: 16, neighbors-to-explore-at-insert: 200 } }
    }
  }
  fieldset default { fields: title, content }

  rank-profile bm25_only inherits default {
    first-phase { expression: bm25(title) + bm25(content) }
    match-features: bm25(title), bm25(content)
  }

  rank-profile vector_only inherits default {
    inputs { query(q) tensor<float>(x[384]) }
    first-phase { expression: closeness(embedding, q) }
    match-features: closeness(embedding, q)
  }

  rank-profile hybrid_weighted inherits default {
    inputs { query(q) tensor<float>(x[384])
             query(w_bm25) tensor<float>(x[1])      # runtime-tunable weights (playground)
             query(w_vec)  tensor<float>(x[1]) }
    # calibrated BM25 → (0,1); see §6.3. τ passed as query input so the
    # playground can tune fusion without redeploying the app package.
    first-phase { expression: query(w_bm25)[x0] * bm25cal + query(w_vec)[x0] * closeness(embedding, q) }
    match-features: bm25(title), bm25(content), closeness(embedding, q)
  }

  rank-profile hybrid_reranked inherits default {
    inputs { query(q) tensor<float>(x[384]) }
    first-phase  { expression: bm25(title) + bm25(content) }     # cheap recall phase
    second-phase {
      expression: bm25cal + closeness(embedding, q)
      rerank-count: 100
    }
    match-features: bm25(title), bm25(content), closeness(embedding, q)
  }
}
```

Notes:
- **Why `prenormalized-angular`:** sentence-transformers vectors are L2-normalized, so Vespa can skip norm recomputation; with angular distance, `closeness` maps directly onto cosine similarity (relationship to normalization documented in README, per FR-04).
- **HNSW parameters** (`max-links-per-node: 16`, `neighbors-to-explore-at-insert: 200`) follow Vespa's documented guidance; tuned against measured recall in Phase 7, never hardcoded "results".
- `match-features` is what powers FR-03.6 / FR-05.5 (inspectable signals): Vespa returns per-hit feature values in the response, surfaced by the backend and UI.
- Exact spellings (e.g., `closeness(field, q)` argument order, tensor cell-access `query(w)[x0]`, `rerank-count` vs `total-rerank-count`) are **verified against deployed Vespa with integration tests in Phase 2/3** before being treated as final.

### 5.3 Connectivity & deployment

- Local single-node Vespa runs **plain HTTP** (verified: without `VESPA_TLS_CONFIG_FILE` Vespa starts in insecure mode; port 8080 is the query/feed endpoint). The backend talks to `http://vespa:8080` on the compose network. The frontend never has network access to Vespa. For production hardening, mTLS is documented as the migration path (`VESPA_TLS_CONFIG_FILE`, PKCS#8 keys).
- App-package deployment is a **dev-time step**, not backend runtime: `scripts/deploy_vespa.py` zips `vespa/` and POSTs to the config server deploy API (port 19071) — or `vespa deploy` with the CLI, documented as the alternative. The backend never holds config-server credentials.
- Vespa image tag is **pinned** (exact tag chosen in Phase 1 from Docker Hub) so the whole stack is reproducible.

---

## 6. Search strategies & ranking design

### 6.1 Retrieval (YQL)

| Strategy | Retrieval condition |
|---|---|
| `lexical` | `userInput()` over fieldset `default` |
| `vector` | `{totalTargetHits: 200}nearestNeighbor(embedding, q)` |
| `hybrid` | `or(userInput(), {totalTargetHits: 200}nearestNeighbor(embedding, q))` |

Filters (`category`, `doc_type`, `tags`) are YQL `and`-conjoined on all three strategies; result limits are kept identical across comparison modes (FR-05.7). `targetHits` is set high enough (≥ limit) that ranking sees a full candidate pool.

### 6.2 Query request shape (Vespa Query API)

```json
{
  "yql": "select * from doc where or(userInput(), {totalTargetHits:200}nearestNeighbor(embedding, q))",
  "query": "distributed system latency optimization",
  "ranking.profile": "hybrid_weighted",
  "ranking.listFeatures": true,
  "input.query(q)": [/* 384 floats — omitted when strategy is lexical */],
  "input.query(w_bm25)": [0.5],
  "input.query(w_vec)": [0.5],
  "hits": 10,
  "timeout": "1500ms"
}
```

### 6.3 Hybrid score fusion — the normalization problem

Vespa's `bm25()` is **unbounded** (verified in rank-features docs), while `closeness()` is already in `[0,1]`. Summing raw BM25 with closeness would let BM25 silently dominate. `hybrid_weighted` therefore calibrates BM25 into `(0,1)` before weighting — **match-gated**:

```
bm25cal = if (match > 0, 1 / (1 + (bm25(title) + bm25(content)) / τ), 0)
```

- The match gate is a Phase 3 live-testing finding: a plain `1/(1+bm25/τ)` is *decreasing* in BM25, so a document with **no query-term match at all** (BM25 = 0, retrieved only via the vector side) would receive the **maximum** lexical contribution. Gating on Vespa's global `match` feature forces non-matching documents to contribute exactly 0 (regression-tested in the integration suite).
- `τ` is a scale constant **calibrated from the measured BM25 score distribution on the seed corpus** (median of top-hit BM25 sums — `scripts/calibrate_tau.py`; re-run on the full evaluation corpus in Phase 5), exposed as a query input so the Ranking Playground can tune it live.
- Weights (`w_bm25`, `w_vec`) are query inputs with defaults `0.5/0.5`; the playground varies them **at query time** — the deployed app package is untouched (FR-05 playground constraint).
- `hybrid_reranked` uses Vespa second-phase ranking (`total-rerank-count: 100`): cheap fusion phase for recall, `fieldMatch(title)` as the more expensive second-phase signal.

---

## 7. Evaluation engine design (metrics)

Pure functions in `metrics.py`, unit-tested against hand-computed cases (SRS 10.1):

| Metric | Definition | Notes |
|---|---|---|
| Precision@K | judged-relevant in top K / K | relevant = grade ≥ 1 |
| Recall@K | judged-relevant retrieved in top K / total judged-relevant for query | per-query denominator from judgments |
| MRR | 1 / rank of first grade ≥ 1 result; 0 if none | |
| NDCG@K | DCG/IDCG, DCG = Σ (2^grade − 1) / log2(rank + 1) | graded 0–3 |
| MAP, HitRate@K | optional, included | |

**Unjudged documents (FR-07):** judgments are a per-query *pool*. Metrics are computed with unjudged docs handled explicitly — a document with no judgment is **not** silently counted as grade 0 in the graded-gain calculation; retrieval quality is additionally reported with a **judged-coverage@K** metric per run so any metric distortion from sparse pools is visible. The full treatment (strict vs judged-only reporting) is finalized and documented in Phase 5 with the dataset.

Every run records: dataset version, embedding model name/version, ranking profile, runtime weights, result limit, timestamp, and per-query raw results (ids + scores) — reproducible modulo documented nondeterminism (HNSW approximation, concurrent timing; FR-07.9).

---

## 8. API design (v1)

Consistent envelope: success → resource JSON; error → `{ "error": { "code": "...", "message": "...", "detail": ... } }` with proper status codes (400 invalid input, 404, 409 duplicate, 413 oversized, 422 unknown profile, 503 Vespa unavailable). Pydantic models in `app/schemas/` are the single source of truth; OpenAPI docs auto-generated at `/docs`.

| Endpoint | Purpose |
|---|---|
| `POST /api/v1/documents/upload` | multipart upload (single/multi) → background ingestion |
| `GET /api/v1/documents` | list (from **Vespa**, paginated, filter by category/status) |
| `GET /api/v1/documents/{id}` | metadata + content from Vespa |
| `DELETE /api/v1/documents/{id}` | remove from Vespa (+ local job records) |
| `GET /api/v1/documents/stats` | counts by category, type, embedding coverage |
| `POST /api/v1/search` | single strategy search (latency breakdown in response) |
| `POST /api/v1/search/compare` | same query → bm25 + vector + hybrid result sets + overlap analysis |
| `GET /api/v1/search/profiles` | ranking profiles with parameter schemas (playground) |
| `POST /api/v1/evaluations/run` | run evaluation over labelled query set |
| `GET /api/v1/evaluations` | list runs |
| `GET /api/v1/evaluations/{id}` | aggregated metrics + config |
| `GET /api/v1/evaluations/{id}/queries` | per-query metrics + retrieved ids |
| `POST /api/v1/experiments` | create experiment (config persisted, SRS §6.4 fields) |
| `POST /api/v1/experiments/{id}/run` | execute |
| `GET /api/v1/experiments` `GET /api/v1/experiments/{id}` `GET /api/v1/experiments/compare?ids=` | list / detail / compare |
| `POST /api/v1/benchmarks/run` | start benchmark (returns run id; poll status) |
| `GET /api/v1/benchmarks` `GET /api/v1/benchmarks/{id}` | history / results |
| `GET /api/v1/evaluations|experiments export` | CSV/JSON export (FR-08.7) |
| `GET /api/v1/health` | liveness |
| `GET /api/v1/system/status` | backend, Vespa connectivity, model availability, doc count, version, deployed app-package hash |

---

## 9. Persistence design (SQLite)

Tables: `ingestion_jobs`, `queries`, `judgments`, `experiments`, `experiment_results`, `evaluations` (runs), `benchmarks`, `query_log`. WAL mode, schema bootstrapped at startup, accessed only via repository classes. Migration path to PostgreSQL: repositories are the seam; table DDL kept standard SQL.

---

## 10. Technical risks & mitigations

| # | Risk | Impact | Mitigation |
|---|------|--------|-----------|
| R1 | Vespa version drift (docs recently reorganized; Vespa 9 upcoming) | Schema/ranking syntax differences | Pin exact image tag in Phase 1; every Vespa interaction covered by integration tests before the phase is called done |
| R2 | Ranking-expression details unverified (`closeness` arg order, cell access `query(w)[x0]`, rerank-count spelling) | Compile errors at deploy/query | Treated as to-validate items in Phase 2/3 integration tests; fallback documented per item (e.g., fixed-weight profile variants if query-input weights don't work) |
| R3 | BM25/closeness scale mismatch | Hybrid dominated by one signal | Calibration design in §6.3; τ measured from real corpus data |
| R4 | Vespa resource needs on Docker Desktop for Windows (WSL2) — Vespa requires ≥ ~4 GB and specific ulimits | Deploy fails / instability | Compose with healthchecks + `wait_for_vespa.sh`; README documents Docker Desktop memory requirement; verified first thing in Phase 1 |
| R5 | Embedding model download at runtime (network flakiness, nondeterminism) | Broken first start | Model baked into backend image at build time (cached under `/app/models`); deterministic offline startup |
| R6 | Dataset licensing + labeling effort (500–1,000 docs, 30–50 queries, graded judgments) | Blocked Phase 5 | Source candidates with permissive licenses selected in Phase 5; manual judgments authored and stored in `dataset/judgments`; sources + licenses in `DATASET.md` (see open questions) |
| R7 | In-process background ingestion / benchmark | Lost job state on restart | Job status persisted; stale `processing` jobs marked failed at startup; documented limitation for local scope |
| R8 | ANN + concurrency nondeterminism affects reproducibility | Experiment variance | Documented per FR-07.9: HNSW approximate flag, timeout, concurrency recorded; evaluation runs single-flight and sequential |
| R9 | In-backend load generator could distort latency (same process serves the load and measures it) | Biased benchmarks | Benchmark workers are async I/O-bound against a *separate* Vespa container; documented; option to raise workers; this is a local-dev measurement tool, not a production load rig — stated in README |

---

## 11. Implementation plan (phase gates)

| Phase | Deliverables | Exit criteria |
|-------|--------------|---------------|
| **0 (this)** | Architecture, repo layout, schema/API design, plan | User approval |
| **1** | docker-compose (vespa + backend + frontend), Vespa app package deployed, health/status endpoints, SQLite bootstrap | `compose up` + deploy → `/system/status` green; unit tests for config/errors pass |
| **2** | Extraction, embeddings, Vespa feed/get/delete, dedupe, ingestion jobs; **integration tests**: index/retrieve/delete/filter on real Vespa | Upload → indexed → searchable; tests green |
| **3** | Three strategies + 4 rank profiles, signals via match-features, compare endpoint, calibration of τ | Integration tests for each strategy/profile; compare works end-to-end |
| **4** | Frontend: all 8 pages wired to real API (Search Explorer, compare view, Documents, Playground) | Vitest suites pass; pages usable |
| **5** | Dataset + judgments + evaluation engine + experiments API/UI | Metrics unit-tested; an evaluation run produces stored, inspectable results |
| **6** | Experiment comparison, ranking playground parameter sweeps, exports | SRS FR-08 satisfied |
| **7** | Benchmark engine + latency dashboards + benchmark report | Real measured benchmarks recorded and visualized |
| **8** | Playwright e2e, CI (GH Actions), README/reports, polish, final acceptance sweep | SRS §14 checklist all green |

Tests, type checks (mypy, `tsc --noEmit`), and builds run before any phase is declared complete; results are reported honestly (total/passed/failed/skipped) and recorded in `DEVELOPMENT_PROGRESS.md`.

---

## 12. Open questions for review

1. **Evaluation dataset source** (needs your call — affects Phase 5):
   - **(a) Multi-source public technical docs** (e.g., Kubernetes docs CC-BY-4.0, Python docs PSF, scikit-learn BSD, Vespa docs) bundled with attribution, + manually authored graded judgments. Realistic, licenses clean, covers the SRS's technical categories.
   - **(b) Self-authored synthetic corpus** (~600 short technical documents written for the project). Full control of difficulty (queries where lexical wins, others where semantic wins), zero licensing questions, but less "real-world".
   - Recommendation: **(a)** — more credible as a search-engineering demo; we author the judgments either way.
2. **Hybrid fusion weights**: query-input runtime weights (playground-tunable, small syntax risk R2) vs fixed per-profile weights (zero risk, less interactive). Recommendation: query-input, fallback ready.
3. Folder is named `vectorflow` while the project is SearchLab — fine to keep as repo name, or you can rename before Phase 1 (no files reference it yet).
4. Any target for the pinned Vespa version — latest stable 8.x (recommended) vs waiting for Vespa 9?
