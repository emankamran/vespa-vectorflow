# VectorFlow

AI-powered hybrid search & relevance engineering platform built on **Vespa** — the actual search engine and vector database (BM25 lexical retrieval, HNSW vector retrieval, and hybrid ranking with configurable Vespa rank profiles), plus a real relevance-evaluation engine and performance benchmarking.

> Full design: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) · Progress log: [`DEVELOPMENT_PROGRESS.md`](DEVELOPMENT_PROGRESS.md)

## Components

| Component                     | Stack                                                              | Location                       |
| ----------------------------- | ------------------------------------------------------------------ | ------------------------------ |
| Frontend (Search Explorer UI) | React 19 + TypeScript + Vite + Mantine + TanStack Query + Recharts | `frontend/`                    |
| Backend API                   | Python 3.11+ / FastAPI / Pydantic / httpx                          | `backend/`                     |
| Search engine                 | Vespa 8.797.12 (BM25 + HNSW, 4 rank profiles)                      | `vespa/` (application package) |
| Metadata store                | SQLite (experiments, judgments, benchmarks)                        | `backend/app/db/`              |

Vespa is the source of truth for documents and embeddings; SQLite never mirrors it.

## Requirements

- **Docker Desktop** (Vespa only runs on Linux containers) — assign **at least 6 GB** to Docker Desktop (Settings → Resources → Memory); Vespa itself needs ~4 GB.
- Node 22+ and Python 3.11+ only needed for bare-metal development.

## Setup

```bash
# 1. Start the stack (Vespa first or all at once)
docker compose up -d --build

# 2. Wait for the Vespa config server (the query endpoint starts only after step 3)
bash scripts/wait_for_vespa.sh

# 3. Deploy the Vespa application package (schemas + rank profiles)
python scripts/deploy_vespa.py

# 4. Seed the evaluation dataset: 559 docs into Vespa (real embeddings,
#    ~2 min) + 50 queries + 1,246 graded judgments into SQLite
docker compose exec backend python -m app.cli seed-dataset

# 5. Verify — backend status should report Vespa "up" with 559 documents
curl http://localhost:8000/api/v1/system/status
```

Open the UI at http://localhost:5173 (backend API at http://localhost:8000, docs at `/docs`).

### Try it

- **Search Explorer** — run lexical / vector / hybrid queries, inspect
  per-hit ranking signals (BM25, closeness, calibrated fusion), compare
  strategies side by side.
- **Evaluations** — one click runs all 50 dataset queries through a
  strategy and scores them against the judgment set (P@10, NDCG@10, MRR,
  MAP, judged coverage). Real executed numbers, never fabricated.
- **Ranking Playground** — tune fusion weights live (query-time Vespa
  inputs; the deployed profiles are never modified), A/B two
  configurations, save one as an experiment.
- **Experiments** — evaluate saved configurations, compare any experiment
  against a baseline with metric deltas.
- **Performance Lab** — measured latency benchmarks (warmup-then-measure,
  percentiles, concurrency sweeps, throughput).

Via the API:

```bash
# run an evaluation (202 + background execution, then poll)
curl -X POST localhost:8000/api/v1/evaluations/run \
  -H "Content-Type: application/json" -d '{"strategy": "hybrid"}'

# run a latency benchmark
curl -X POST localhost:8000/api/v1/benchmarks/run \
  -H "Content-Type: application/json" \
  -d '{"strategy": "hybrid", "query_count": 20, "concurrency": 4}'
```

## Development

Backend:

```bash
cd backend
python -m venv .venv && .venv/Scripts/pip install -r requirements-dev.txt  # or pip on POSIX
.venv/Scripts/python -m pytest -q              # unit tests (no Vespa required)
.venv/Scripts/python -m pytest -m integration  # needs the live stack
.venv/Scripts/python -m mypy                   # type check
```

Frontend:

```bash
cd frontend
npm install
npm test          # Vitest + React Testing Library
npm run build     # tsc + production bundle
npx playwright install chromium   # once
npx playwright test               # e2e — needs the live, seeded stack
```

CI (`.github/workflows/ci.yml`) runs backend mypy + unit tests and
frontend tsc + Vitest + build on every push; the integration and e2e
suites run locally against the live stack (they need Vespa and the
seeded corpus).

## Current status

All phases (1–8) implemented and live-verified; see
[`DEVELOPMENT_PROGRESS.md`](DEVELOPMENT_PROGRESS.md) for the phase log and
[`docs/REPORT.md`](docs/REPORT.md) for the measured results summary.
