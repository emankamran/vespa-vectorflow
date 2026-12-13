# SearchLab — Development Progress

Last updated: 2026-12-09

---

## Current phase

**ALL PHASES (0–8) COMPLETE.** See `docs/REPORT.md` for the measured results summary.

## Phase 8 — Completed (integration, docs, e2e, CI)

- **Playwright e2e** (`frontend/e2e/smoke.spec.ts`, 5 tests, all passing against the live stack): overview status, live hybrid search returning the grade-3 probe document, evaluations history with real metrics, documents list, benchmark history. Requires the running, seeded stack (`npx playwright test`).
- **CI** (`.github/workflows/ci.yml`): backend mypy + unit tests (core requirements only — unit tests never import sentence-transformers thanks to lazy loading), frontend tsc + Vitest + build. Integration/e2e remain local-by-design (they need live Vespa + the seeded corpus).
- **Dashboard**: Overview now shows the relevance summary (best completed NDCG@10/P@10/MRR per strategy — computed from real evaluation runs), experiment count and latest benchmark stats.
- **Settings page** (was the last stub): read-only environment view (backend/Vespa/model status, dataset/judgment counts, deployed rank profiles; Vespa admin endpoints never exposed to the frontend).
- **Docs**: README (full setup incl. seeding + evaluation/benchmark quickstart), `docs/REPORT.md` (final report with every measured number and reproduction commands).

## Phase 7 — Completed (performance benchmarking)

- **Benchmark engine** (`app/services/benchmark_service.py`): warmup-then-measure — warmup queries pay model load/engine caches and are EXCLUDED from the distribution; measured queries run at a configurable concurrency (asyncio.Semaphore); every sample is a real end-to-end client-side timing (embedding where the strategy needs it + Vespa round trip). Percentiles (p50/p90/p95/p99), mean, min/max, wall time and throughput computed from the measured samples; environment provenance (python, platform, model, Vespa URL, dataset version) recorded per run.
- **API**: `POST /benchmarks/run` (202 + background), `GET /benchmarks`, `GET /benchmarks/{id}`. Benchmarks table gained parameters/result_limit/error/completed_at/dataset_version columns (light migration).
- **Frontend Performance Lab**: run form (strategy, measured/warmup counts, concurrency), polling history, expandable run detail with percentile tiles + environment.

### Phase 7 — measured results (executed on this VM, 20 queries, 5 warmup)

| config | p50 | p95 | mean | throughput |
|---|---|---|---|---|
| lexical c=1 | 43.5 ms | 49.9 ms | 43.5 ms | 22.9 qps |
| vector c=1 | 79.1 ms | 343.9 ms | 147.9 ms | 6.75 qps |
| hybrid c=1 | 94.6 ms | 744.5 ms | 189.9 ms | 5.26 qps |
| hybrid c=4 | 350.4 ms | 512.4 ms | 366.8 ms | 10.6 qps |
| hybrid c=8 | 753.3 ms | 1038.3 ms | 730.4 ms | 10.0 qps |

Throughput plateaus ~10.6 qps between c=4 and c=8 — the dev VM's CPU
(Vespa + embedding model) saturates. Warm latencies are tens of ms; the
2–3.5 s figures seen during Phase 3 development were cold-start +
concurrent-work contention, which is exactly why warmup is excluded and
reported separately.

## Phase 6 — Completed (Ranking Playground + experiments)

- **Experiments** (SRS FR-06): saved configurations (strategy + profile + fusion parameters + limit/k) in the `experiments` table; `POST /experiments/{id}/evaluate` runs the standard evaluation pipeline with exactly that configuration and links the run (`evaluations.experiment_id`); experiment detail lists its runs with metrics; the UI compares any experiment against a chosen baseline with metric deltas.
- **Ranking Playground** (SRS FR-05): two configurations (A/B) with per-profile parameter sliders generated from the deployed schema's parameter metadata, live side-by-side result previews, and "save configuration A as experiment". All parameters are query-time Vespa inputs — the deployed application package is never modified.
- **Real experiment finding**: `w_bm25=0.8 / w_vec=0.2` scores NDCG@10 **0.801** vs the balanced 0.5/0.5 baseline **0.844** — the balanced default stands.

## Phase 5 — Completed

- **Evaluation dataset** (`dataset/`, see `dataset/DATASET.md` for full provenance):
  - **Corpus**: 559 documents built from Kubernetes (CC-BY-4.0), Ray (Apache-2.0) and FastAPI (MIT) docs by `scripts/build_corpus.py` — deterministic stride sampling, front-matter/anchor stripping, "Page not found" stubs dropped; every record carries source url + license.
  - **Queries**: 50 evaluation queries (`dataset/queries/eval_queries.jsonl`) with documented intents, covering exact identifiers (`HorizontalPodAutoscaler`, `kubeconfig`), token-disjoint semantic paraphrases ("health checks to detect and restart hung containers"), synonym expansions (CORS, RBAC, CRD), ambiguous terms and task phrasings.
  - **Judgments**: TREC-style pooling (`scripts/build_judgment_pool.py`: union of top-10 over all three strategies = 1,262 candidates) followed by manual grading 0–3 → **1,246 judgments** (765/258/143/80 over grades 0/1/2/3), `judgment_source: manual-pooled`. 16 pool candidates stayed unjudged — never treated as irrelevant (SRS FR-07).
  - Seeding: `python -m app.cli seed-dataset` inside the backend container (corpus → Vespa with real embeddings, 559 docs in ~107 s; queries/judgments → SQLite; idempotent via deterministic `corpus-*` ids).
- **Metrics engine** (`app/services/metrics.py`): pure functions — P@K (TREC divide-by-K), R@K (denominator = judged relevant pool), MRR, NDCG@K (graded 2^g−1 discount; unjudged keep rank position with zero gain), MAP@K, HitRate@K, judged-coverage@K — with 33 hand-computed unit tests (every expected value derived on paper).
- **Evaluation runner + API**: `EvaluationService` executes each dataset query through the real search path (embedding + Vespa), scores per-query metrics, macro-aggregates, persists runs + per-query rows (SQLite tables `evaluations`/`evaluation_results`, light column migration for map_at_k/hit_rate_at_k/parameters/k). `POST /api/v1/evaluations/run` (202 + background execution), `GET /evaluations`, `GET /evaluations/{id}`, `GET /evaluations/{id}/queries`, `GET /evaluations/judgments/info`.
- **τ recalibrated on the real corpus**: median measured BM25 top-hit sum = **8.92** over the 50 eval queries (was 5.0 from the tiny test corpus); default updated in the deployed schema + profile metadata and redeployed (session 15).
- **Frontend Evaluations page**: judgment-set status, run form (strategy/profile/name/limit/K with validation), live-polling run history, run detail with aggregate metric tiles + per-query breakdown table.
- **First REAL evaluation results (executed, not fabricated)** — limit 10, K 10, 50 queries:

  | strategy | P@10 | R@10 | MRR | NDCG@10 | MAP@10 | Hit@10 | judged-cov |
  |---|---|---|---|---|---|---|---|
  | lexical (bm25_only) | 0.622 | 0.663 | 0.967 | 0.776 | 0.863 | 1.000 | 0.990 |
  | vector (vector_only) | 0.626 | 0.658 | 0.967 | 0.775 | 0.888 | 1.000 | 0.986 |
  | hybrid (hybrid_weighted) | **0.666** | **0.716** | **0.980** | **0.844** | **0.906** | 1.000 | 0.924 |
  | hybrid (hybrid_reranked) | 0.664 | 0.714 | 0.980 | 0.840 | 0.904 | 1.000 | 0.914 |

### Phase 5 — the evaluation harness caught a real ranking bug (found live, fixed live)

The first hybrid run scored **NDCG@10 = 0.058, Hit@10 = 0.400** — worse than
either single strategy, burying relevant docs. Signal inspection showed
junk docs with `bm25 ≈ 0.002` (weakAnd stopword noise) at `bm25cal = 1.0`
(the MAXIMUM lexical value) while true matches with `bm25 ≈ 10` scored
`bm25cal ≈ 0.47`: the Phase 3 calibration `1/(1+bm25/τ)` is *decreasing* in
BM25, so weak matches maximized the lexical signal and the `match > 0` gate
was useless under weakAnd (nearly everything "matches" something).
**Fix**: saturating calibration `bm25cal = bm25sum / (bm25sum + τ)` —
increasing in BM25, noise (≈0) → ≈0, median hit (8.92) → 0.5, vector-only
docs → 0 with no gate needed. After redeploy, hybrid went from worst to
best on every metric (table above). The buggy run stays in the evaluation
history as evidence. Regression test updated; smoke testing alone had not
caught this — the graded corpus did.

## Test results (executed, this machine — final state)

- Backend unit: **111 passed / 0 failed** (metrics, evaluation + experiment + benchmark services, all API suites). Integration (live Vespa + real model): **12 passed / 0 failed**. mypy clean (40 source files).
- Frontend: **21 passed / 0 failed** (Vitest + RTL; run sequentially — parallel jsdom flakes on this VM), `tsc` + vite build clean.
- Playwright e2e against the live stack: **5 passed / 0 failed**.
- Live verification: experiment create + evaluate through the API (linked run, real metrics), five benchmark runs completed through the API with the stats above.

## Known issues / notes

- Judged coverage for the fixed hybrid is 0.924: the improved fusion surfaces some docs outside the original judgment pool. An honest improvement would be to re-pool with the fixed hybrid and grade the new candidates; noted for a later iteration.
- The evaluation history mixes the pre-fix hybrid run (NDCG 0.058) with post-fix runs — intentional (it documents the bug).
- `hybrid_reranked` ≈ `hybrid_weighted` on this dataset (fieldMatch(title) neither helps nor hurts).
- IR-category corpus gap and thin `software-engineering`/`data-engineering` coverage — documented honestly in `dataset/DATASET.md`.

## Next steps

1. **Phase 6 — Ranking Playground + experiments**: saved experiment configurations, parameter sweeps against the evaluation dataset, experiment-vs-baseline comparison.

## Phase 4 — Completed

- **Search Explorer** (SRS FR-06): query input, strategy selector (lexical/vector/hybrid), ranking profile selector (options filtered by strategy compatibility from `/search/profiles`), result limit, category/doc-type filters, **ranking parameter controls generated from profile metadata** (w_bm25/w_vec/tau/w_title_match with min/max bounds), result cards with **safely highlighted dynamic snippets** (HTML-escaped first, then `<hi>`→`<mark>` — no untrusted HTML reaches the DOM), per-hit ranking-signal inspection, latency breakdown line, and a **compare mode**: three strategy columns + overlap table (strategies, positions, unique-to).
- **Documents page** (SRS FR-01): multi-file upload (multipart; browser-set boundary), job feed with status badges (pending/processing/indexed/failed/duplicate) that **polls while jobs are in flight**, document table with pagination + category filter, confirm-then-delete, index statistics (total + per-category from live Vespa grouping).
- **Overview dashboard**: system status cards (backend/Vespa/embedding), searches executed, ingestion stats (indexed/duplicates/failures), category breakdown — all from real API data.
- **API client hardening**: `apiRequest` for multipart/DELETE without forcing JSON content types; fetch-route stubbing helper for tests.
- **Backend**: `/system/status` gained `queries_executed` (real query-log count); shared QueryLogRepository instance.
- **Dev experience**: frontend container now live-mounts source (Vite HMR) with node_modules kept from the image.

## Test results (executed)

- Frontend: **14 passed / 0 failed** (Vitest + RTL: search execution + request body shape, profile parameter rendering, compare view, documents list/delete/upload-formdata, snippet XSS-safety, overview cards, app shell) · `tsc` + vite build clean.
- Backend: **57 unit passed** (queries_executed addition included) · mypy clean.
- Live verification through the UI's Vite proxy: pages served (200), `/system/status` with real query counter, hybrid search executed through the proxy path.

## Known issues / notes

- Bundle exceeds the 500 kB chunk-size warning (Mantine + Recharts); code-splitting is a Phase 8 polish item.
- Uploads still default to `category: "uncategorized"`; a metadata form (category/tags/author on upload or document edit) remains a small backlog item.
- Dynamic snippets are empty for vector-only hits (no term match to abstract around) — the card simply omits the snippet.

## Next steps

1. **Phase 5 — Evaluation**: public-docs corpus (500-1,000 docs) + 30-50 labelled queries, pure IR metrics (P@K, R@K, MRR, NDCG@K, judged-coverage), evaluation run API + persistence, τ recalibration on the full corpus.

## Phase 3 — Completed

- **Search service** (`app/services/search_service.py`): strategy YQL builders (lexical `userQuery()` + weakAnd / vector `nearestNeighbor` / hybrid `NN or userQuery()`), profile-strategy compatibility validation, per-profile parameter validation (unsupported params rejected — never silently ignored), structured filters (category/doc_type via `matches`, tags via `contains`), latency breakdowns (end-to-end / embedding / Vespa), query logging.
- **API**: `POST /search`, `POST /search/compare` (three strategies, identical limits, overlap/position analysis), `GET /search/profiles` (metadata incl. parameter schemas for the playground).
- **Vespa schema**: `search` document-summary with a **dynamic snippet** (real Vespa abstract extraction around matches, `<hi>` highlighting); **match-gated BM25 calibration** in both hybrid profiles (bug found live — see below).
- **τ calibration** (`scripts/calibrate_tau.py`): measures the BM25 top-hit distribution on the live index and recommends τ (median). Run on the current corpus: median 0.93 (placeholder — re-run on the Phase 5 evaluation corpus).
- **Model warm-up** at backend startup (background task): first-query cold-start latency (~150-250 s model load on this VM) is paid at container start, not by the first user query.

## Phase 3 — Live-validated Vespa behaviors (found via real errors)

- `ranking.listFeatures` must be the **string `"true"`** (boolean is ignored); match-features arrive at `hit.fields.matchfeatures`; the vector feature is named `closeness(field,embedding)` (no space).
- Document V3: **POST creates** documents; **PUT parses bodies as update-style per-field operations** ("Expected start of JSON object") — the client already used POST.
- YQL precedence: `and` binds tighter than `or` — hybrid + filter requires parenthesizing the retrieval condition or the filter applies only to the `userQuery()` side.
- `match` is a **global** rank feature (no field parameter); `match(title)` is invalid.
- weakAnd matches **stopwords** ("in" matched document content) — lexical-vs-vector contrast tests need token-disjoint queries.
- Dynamic summary: `summary <name> { source: content; dynamic }` — `dynamic` is a bare keyword (not `dynamic: on`); no `max-length` option exists for summaries.

## Phase 3 — Hybrid fusion bug found and fixed (live smoke testing)

Plain `bm25cal = 1/(1+bm25/τ)` is decreasing in BM25 → documents with **no term match** (retrieved via the vector side) received the **maximum** lexical contribution (score 1.0 with w_vec=0). Fixed with a match gate: `if (match > 0, calibrated, 0)`. Verified live (vector-only docs now contribute 0.0) and regression-tested in the integration suite.

## Test results (executed)

- Unit: **57 passed / 0 failed** (YQL builders incl. parenthesization, profile/parameter validation, hit/signal mapping, compare overlap, query logging, API endpoints).
- Integration (live Vespa + real model): **12 passed / 0 failed** — lexical exact-term retrieval with BM25 signals; vector retrieval on a token-disjoint query where lexical finds nothing; hybrid weights measurably change scores; match-gate regression (bm25cal=0 for non-matching docs); hybrid_reranked second phase executes (fieldMatch signal present); category filter across all strategies; compare overlap; plus Phase 2 suites.
- mypy: clean (27 files). Containerized API smoke: profiles/search/compare verified with correct fused scores.

## Known issues / notes

- Warm search latency on this VM: ~2-3.5 s total (embedding ~1-1.5 s, Vespa ~1-2 s) — real measured numbers; Phase 7 benchmarks characterize them properly and will separate cold-start.
- Uploads default to `category: "uncategorized"` until the Phase 4 UI adds metadata input.
- Dynamic snippets are empty for vector-only hits (no term match to abstract around) — acceptable; the UI can fall back to title/content head.

## Next steps

1. **Phase 4 — Frontend**: Search Explorer (query box, strategy/profile selectors, result cards with signals + latency, side-by-side comparison), Documents page (upload/list/jobs/delete), Overview dashboard (system status + doc counts + query counter). All wired to the live API.

## Phase 2 — Completed

- **Text extraction** (`app/services/extraction.py`): PDF (pypdf), TXT, MD, CSV; filename sanitization; size/extension validation; meaningful errors for empty/unsupported/oversized/unextractable files.
- **Embeddings** (`app/services/embeddings.py`): sentence-transformers `all-MiniLM-L6-v2` (384-d, L2-normalized matching the field's `prenormalized-angular` metric), lazy model load, embeds `title + content`; runs off the event loop via `anyio.to_thread`.
- **Vespa document operations** (`vespa_client.py`): Document V3 put/get/delete, content-hash lookup, typed tensor feed format `{"type": "tensor<float>(x[384])", "values": [...]}`.
- **Ingestion orchestration** (`document_service.py`): job state machine pending → processing → indexed | duplicate | failed; dedupe on the hash of *extracted text* (duplicates are never re-embedded); job records with errors; explicit existence check before delete (Vespa DELETE is idempotent — 200 for missing ids — so API 404 semantics are service-side).
- **API**: `POST /documents/upload` (multipart, multi-file, 202 + per-file jobs), `GET /documents` (Vespa `short` summary — no embedding tensor), `GET /documents/{id}` (`detail` summary), `DELETE /documents/{id}` (404 semantics), `GET /documents/stats` (Vespa grouping by category + job stats), `GET /documents/jobs`.
- **Schema updates**: `document-summary short/detail` (incl. built-in `documentid`), `duplicate` job status with a SQLite migration for pre-existing volumes (table rebuild — CHECK constraints cannot be altered).
- **Docker**: backend image with CPU torch + model baked at build (deterministic, offline startup); requirements split (core vs `requirements-ml.txt`).

## Phase 2 — Live-validated Vespa behaviors (from real errors, not assumptions)

- String-attribute equality in current YQL is **`matches`**, not `=` (`=` is numeric-only).
- With an explicit `summary`, hit `id` is an internal index id — the document id must come from the built-in `documentid` summary field.
- Grouping response: `root.children[0].children[0].children[]` with `value: "<string>"` and `fields: {"count()": n}`.
- Document V3 DELETE returns 200 for missing documents (idempotent).
- Vespa DELETE of a just-deleted doc: second delete also 200.
- `document-summary` blocks require `summary <name> { }` with braces.

## Test results (executed on this machine)

- Unit: **41 passed / 0 failed** (extraction, document service with fakes, jobs repo incl. migration test, API endpoints with faked service; previous suites included).
- Integration (live Vespa, `-m integration`): **6 passed / 0 failed** — feed/get/delete lifecycle, tensor roundtrip, category filter (`matches`), stats grouping via service, **vector search roundtrip with the real model** (embed → feed → nearestNeighbor retrieval with `vector_only` profile, closeness ∈ [0,1]).
- mypy: clean, 23 files. Containerized E2E (`scripts/e2e_ingestion_check.py`): upload TXT/MD/CSV/PDF → all indexed; duplicate re-upload → `duplicate`; `.exe` → failed with message; list/detail/delete/stats verified; embedding model `up` in the container.

## Known issues

- Vespa query API returns 504 transiently right after container restarts; the client surfaces this as `vespa_unavailable` (acceptable; bounded retries could be added later).
- Uploads currently ingest with `category: "uncategorized"` — a metadata UI for category/tags/author arrives with the Phase 4 Documents page (the schema and feed path already support the fields).
- Frontend Documents page remains a stub until Phase 4 (per plan); the API is live now.

## Next steps

1. **Phase 3 — Search**: per-strategy YQL builders (BM25 / vector / hybrid), `/api/v1/search`, `/search/compare`, `/search/profiles`, signal inspection via `match-features`, τ calibration from measured BM25 distribution; integration tests per strategy × profile.

## Phase 1 live verification (Docker Desktop installed 2026-12-06)

- Docker Desktop (29.10.1) installed per-user; VM raised to 5 GB via `MemoryMiB` in settings; full stack `docker compose up -d --build` runs: Vespa healthy, backend, frontend (HTTP 200).
- App package deployed to Vespa 8.797.12 and **validated live** — corrections made from actual config-server/engine errors (not guesses):
  1. Deploy endpoint: `/application/v2/tenant/default/prepareandactivate` (v4 returns 404 on this version).
  2. `services.xml`: content-cluster `<node>` now requires `distribution-key="0"`.
  3. `closeness` syntax: first argument is the literal keyword `field` → `closeness(field, embedding)`.
  4. `match-features` lists are **space-separated** (not `and`/comma separated).
  5. Document count with `hits: 0` is reported at `root.fields.totalCount` (client parsing fixed + unit test updated).
  6. Hybrid retrieval YQL (verified executing): `{totalTargetHits: 100}nearestNeighbor(embedding, q) or userQuery()` with `type=weakAnd` — annotation must precede the NN operator, NN comes before the infix `or`.
- End-to-end verified: `/api/v1/system/status` through the backend container → Vespa `up`, `document_count: 0`; `hybrid_weighted` profile executes with query-time weight features (`ranking.features.query(w_bm25|w_vec)`).
- Remaining honest status: embedding model reports `down` (sentence-transformers not installed — arrives with Phase 2 by design).

## Approved decisions (Phase 0 review)

- Architecture approved as drafted (`docs/ARCHITECTURE.md`).
- Evaluation dataset: **public docs corpus** (permissively-licensed technical docs, bundled with attribution; manually authored graded judgments) — built in Phase 5.
- Hybrid fusion weights: **query-time Vespa inputs** (`query(w_bm25) double` etc.; confirmed supported by Vespa's rank-profile `inputs` reference).
- Folder name `vectorflow` kept (contents reference "SearchLab"; folder name is just the checkout directory).

## Phase 1 — Completed

- Git repository initialized (`main`); initial commit recorded.
- **Vespa application package** (`vespa/`): `schemas/doc.sd` with all fields + 4 rank profiles (`bm25_only`, `vector_only`, `hybrid_weighted`, `hybrid_reranked`) with query-time inputs and calibrated BM25 fusion; `services.xml`, `hosts.xml`.
- **Deployment tooling** (`scripts/`): `deploy_vespa.py` (stdlib-only; zips the app package, POSTs to the config server deploy API with v4→v2 fallback), `wait_for_vespa.sh` (health checks on 19071 + 8080).
- **Backend** (`backend/`): FastAPI app factory with lifespan; pydantic-settings config (`SEARCHLAB_*`); uniform error envelope with sanitized 500s; `VespaClient` (httpx; connectivity probe + doc count; transport injectable for tests); SQLite bootstrap with all 8 metadata tables + CHECK constraints; `/api/v1/health`, `/api/v1/system/status` (real Vespa probe, real model availability — no fabricated status).
- **Frontend** (`frontend/`): Vite + React 19 + TS + Mantine 9; typed API client with error-envelope parsing; TanStack Query status hook; router with all 8 pages from the SRS nav; Overview page wired to `/api/v1/system/status` with status cards and error handling; 7 stub pages labelled with their phase.
- **Docker**: `docker-compose.yml` (Vespa 8.797.12 pinned, healthcheck, persistent volumes; backend with data volume; frontend dev server with proxy), backend + frontend Dockerfiles, `.env.example`.
- **README** with setup instructions.

## Test results (actually executed, this machine)

- Backend unit tests: **15 passed / 0 failed / 0 skipped** (`pytest`, includes config, error envelope, DB constraints, status endpoint with faked Vespa, httpx MockTransport client tests).
- Backend type check: **mypy clean — 16 source files, no issues**.
- Frontend tests: **5 passed / 0 failed / 0 skipped** (Vitest + React Testing Library: app shell nav, stub pages, Overview status cards, error state, Vespa-down detail).
- Frontend build: **tsc + vite build OK** (353.57 kB bundle).
- Backend smoke test (live uvicorn on this machine): `/api/v1/health` → `{"status":"ok"}`; `/api/v1/system/status` correctly reports Vespa `down` (real probe refused) and embedding library `down` (not installed yet) — graceful degradation verified.

## Known issues / open validation items

- **Docker Desktop is not installed on this machine** — the live Vespa portion of Phase 1 (compose up, app package deploy, Vespa health) is blocked until installed. Everything else is verified.
- Vespa-side validation pending first real deploy: exact `match-features` separator (`and`), `closeness(embedding, q)` argument order, healthcheck endpoint `/state/v1/health` inside the container, `root.fieldsTotalCount` with `hits=0`, config-server deploy path (v4 vs v2 — script tries both), `hosts.xml` hostname resolution. Deploy errors will be fixed from the config server's response, not guessed.
- Local dev Python is 3.14 (Docker pins 3.11); sentence-transformers intentionally not installed locally yet (Phase 2).

## Pending features

- Phase 1 exit verification: install Docker Desktop → `docker compose up -d --build` → `wait_for_vespa.sh` → `deploy_vespa.py` → status endpoint Vespa `up` + document count 0.
- Phase 2: document extraction (PDF/TXT/MD/CSV), embedding generation, Vespa feed/get/delete, dedupe, ingestion jobs + integration tests against real Vespa.

## Next implementation steps

1. User installs Docker Desktop (admin action; requires WSL2).
2. Run the Phase 1 exit verification above; fix any Vespa syntax issues surfaced by the deploy.
3. Begin Phase 2 (document ingestion + embeddings).
