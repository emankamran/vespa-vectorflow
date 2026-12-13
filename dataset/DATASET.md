# SearchLab Evaluation Dataset

Version: **techdocs-v1** (2026-12-09)

## Purpose

The relevance-evaluation dataset for SRS FR-07: a 500–1,000 document
corpus plus 30–50 queries with graded 0–3 relevance judgments, used to
measure P@K, R@K, MRR, NDCG@K, MAP@K, HitRate@K and judged-coverage of the
retrieval strategies (lexical / vector / hybrid) running on the real Vespa
index. No metric in this project is ever computed against fabricated data.

## Composition

| Part | Path | Count |
|---|---|---|
| Corpus documents | `corpus/documents.jsonl` | 559 |
| Evaluation queries | `queries/eval_queries.jsonl` | 50 |
| Graded judgments | `judgments/judgments.jsonl` | produced by pooling (below) |

### Sources and licenses

| Source | Content root | License | Docs kept |
|---|---|---|---|
| Kubernetes documentation (kubernetes.io) | `content/en/docs` | CC-BY-4.0 | 320 |
| Ray documentation (docs.ray.io) | `doc/source` | Apache-2.0 | 140 |
| FastAPI documentation (fastapi.tiangolo.com) | `docs/en/docs` | MIT | 99 |

Every document record carries its `source` (repo-relative slug), the
original `url`, and the `license` of the site it came from. These docs are
redistributed here only as a local evaluation corpus under those
permissive licenses; no proprietary content is included.

## Preparation (reproducible)

`scripts/build_corpus.py --source-dir <sparse-clones> --target-size 600`

1. **Selection is deterministic**: per source, files are sorted by path
   and stride-sampled (`files[i * len/count]`) to hit a per-source cap
   (58% Kubernetes, 25% Ray, 17% FastAPI). The same clones + flags always
   produce the same corpus. Clones are not bundled in the repo (size);
   the script documents the exact paths used.
2. **Cleaning**: Hugo/Jekyll front matter is stripped; the `title:` field
   (or first H1) becomes the title; raw HTML includes are removed;
   anchor suffixes (`{ #... }`) cleaned from titles; content truncated at
   10,000 chars; pages under 200 chars and "Page not found" stubs dropped.
3. **Categories** derive from the source path segment (e.g. k8s
   `tasks/` → `operations`, ray `train/` → `machine-learning`), giving the
   category facet used by filtered search and the evaluation corpus
   spread: operations 156, distributed-systems 126, web-engineering 99,
   distributed-computing 77, machine-learning 54, software-engineering 26,
   cloud-infrastructure 12, data-engineering 9.

### Corpus fields

`id` (source-prefixed, stable), `title`, `content`, `category`, `tags`,
`source`, `url`, `license`.

## Evaluation queries

50 queries (`queries/eval_queries.jsonl`), each with a documented
`intent`, deliberately covering the retrieval behaviors the system must
support:

- **exact identifiers / rare terms** (lexical should win):
  `HorizontalPodAutoscaler`, `kubeconfig`, `PersistentVolumeClaim`,
  `kubeadm`, `OAuth2 scopes`, `multi LoRA adapter deployment`
- **conceptual paraphrase, token-disjoint from the target docs** (vector
  should win): "health checks to detect and restart hung containers" →
  liveness/readiness probes; "what happens to in-memory objects when a
  worker dies" → object fault tolerance
- **synonym / expansion**: "cross origin resource sharing" (CORS),
  "role based access control" (RBAC), "custom resource definitions" (CRD)
- **ambiguous terms**: "checkpoint training progress" (Ray Train vs
  RLlib checkpointing), "background tasks" (FastAPI vs cluster ops)
- **task-oriented phrasings**: "port forward to a service for local
  debugging", "troubleshoot a cluster that will not start"

## Judgments

Produced by **TREC-style pooling** (`scripts/build_judgment_pool.py`):
every query is run through all three strategies (lexical, vector, hybrid)
on the seeded index; the union of each strategy's top-10 results is the
candidate pool (1,262 candidate docs over 50 queries); every pool document
is then manually graded 0–3 by the project author (the `judgment_source`
is recorded as `manual-pooled`):

- **3** — directly answers the query intent (the page exists for this)
- **2** — substantially relevant, partially answers
- **1** — marginally related, same topic but not an answer
- **0** — judged and irrelevant
- **no judgment** — the document was never pooled for that query; it is
  NOT treated as irrelevant (SRS FR-07). Metric impact of unjudged
  documents is reported explicitly via judged-coverage@K.

Final judgment set (`judgments/judgments.jsonl`): **1,246 judgments**
(distribution: 765 grade-0, 258 grade-1, 143 grade-2, 80 grade-3; 16 pool
candidates remained ungraded and stay unjudged). Working files:
`judgments/grades.json` (per-query grading notes),
`judgments/grading_sheets.txt` (the rendered pool that was graded from),
`queries/calibration_queries.json` (query texts used for τ calibration).

Known honest limitation: category coverage is uneven. An
information-retrieval-theory category was intended, but no suitable
permissively-licensed IR textbook/documentation corpus could be located
after several candidates turned out to be empty or restructured; the
dataset is instead a practitioner-oriented tech-docs corpus. The
`software-engineering` and `data-engineering` categories are also thin.

## Reproducibility notes

- Embedding model: `all-MiniLM-L6-v2` (384-d, L2-normalized), pinned in
  `backend/requirements-ml.txt` and baked into the backend image.
- Seeding the corpus into Vespa: `docker compose exec backend
  python -m app.cli seed-corpus` (idempotent via deterministic ids).
- τ (BM25 calibration) is measured on the live index by
  `scripts/calibrate_tau.py --queries dataset/queries/eval_queries.jsonl`.
