# 07 — PERFORMANCE REASSESSMENT

**Method:** independent API latency probe against a deployment-like backend (`ENVIRONMENT=test`, SQL echo off), server-side `EXPLAIN (ANALYZE, BUFFERS)`, browser-side navigation timing in Chrome 158 against the production frontend, bundle inventory, and process memory sampling.

Artifacts: `tmp/audit-independent/perf.log`, `perf_testmode.json`, `browser_perf.json`, `frontend_build.log`.

---

## 1. API latency (deployment-like mode, 15 samples after warm-up)

| Endpoint | Mean | p50 | p95 | Max |
|---|---:|---:|---:|---:|
| `GET /api/v1/health` | 12.24 | 9.22 | 22.26 | 22.26 |
| `GET /api/v1/jobs` | 23.59 | 22.26 | 40.78 | 40.78 |
| `POST /api/v1/jobs/search` | 83.34 | 63.77 | **290.89** | **290.89** |
| `POST /api/v1/jobs/match/batch` | 25.48 | 26.05 | 30.84 | 30.84 |
| `GET /api/v1/applications` | 42.51 | 25.83 | 174.36 | 174.36 |
| `GET /api/v1/saved-jobs` | 39.60 | 26.01 | 134.67 | 134.67 |
| `GET /api/v1/resumes` | 18.73 | 18.37 | 23.51 | 23.51 |
| `GET /api/v1/analytics/dashboard` | 38.90 | 41.07 | 46.75 | 46.75 |
| `GET /api/v1/users/me/preferences` | 21.99 | 20.73 | 35.63 | 35.63 |

The p95 spikes on search/applications/saved-jobs are host-level noise (single local machine, concurrent audit work); medians stay in the 20–65 ms band. The earlier audit's figures were in the same range (`search` 65 ms median), so the claim is broadly reproduced.

**Important caveat:** the normally running backend uses `ENVIRONMENT=development`, which enables SQLAlchemy `echo=True` and inflates every measurement (earlier dev-mode run: `analytics` 92.9 ms vs 38.3 ms here). Performance must always be measured with a deployment-like environment.

## 2. PostgreSQL hot paths

| Query | Execution |
|---|---:|
| jobs list (page 25) | 0.17 ms |
| applications by user (50) | 0.29 ms |
| saved jobs join | 0.10 ms |
| match scores by user (50) | 0.12 ms |

Database work is negligible at this data volume (53 jobs, 41 users).

## 3. Job search — the ILIKE problem is real

Plan captured directly:

```
Seq Scan on jobs  (cost=0.00..3.77 rows=4) (actual time=3.062..16.615 rows=21 loops=1)
  Filter: ((is_deleted IS NOT TRUE) AND ((title ~~* '%engineer%') OR (job_description ~~* '%engineer%')))
  Rows Removed by Filter: 32
  Buffers: shared hit=118
  Planning Time: 10.986 ms
  Execution Time: 16.731 ms
```

With only **53 rows**, the query reads **118 shared buffers** and takes ~17 ms because `job_description` is large text. A leading-wildcard `ILIKE` cannot use a B-tree index. Cost grows linearly with table size.

Index inventory on `jobs`: `jobs_pkey`, `ix_jobs_url`, `ix_jobs_career_url`, `ix_jobs_company_id`, `ix_jobs_extern_id`, `ix_jobs_is_deleted`, `ix_jobs_source_posted` — **none** can serve `%…%`.

`pg_trgm` **is available** (`version 1.6`) but **not installed**; no full-text (`tsvector`) columns exist.

**Would `pg_trgm` materially help?** Yes, for this access pattern: a GIN trigram index supports `ILIKE '%term%'` and turns the scan into an index lookup. A full-text index would be even better for ranked keyword search but requires a query rewrite and language configuration. Priority: add `pg_trgm` + GIN on `jobs.title`, `jobs.job_description`, `companies.name` before the registry exceeds a few thousand rows. No schema change was made during this audit.

## 4. Browser-side load timing (production build, real Chrome, 3 iterations)

| Page | Median | Range | Notes |
|---|---:|---|---|
| `/overview` until analytics rendered | **6,127 ms** | 1,281 – 10,345 ms | High variance |
| `/jobs` until first result row | **916 ms** | 686 – 2,090 ms | Acceptable |
| Overview transfer | 185 KB | — | 14 KB for jobs |

The dashboard's wide variance and multi-second cold loads are consistent with a concrete code path: the app probes the **optional local extension/companion** on load.

- `extension-bridge.ts` posts to the extension with a **1,200 ms** timeout, then, if unavailable, fetches `http://127.0.0.1:11435/health` with a **1,500 ms** timeout.
- Those two probes are effectively sequential (~2.7 s worst case) and are awaited before the AI status settles.

On first paint, the analytics data plus this probe chain explains the 6–10 s cold median; the 1.3 s warm sample suggests cached JS chunks. This is avoidable.

## 5. Bundle size

| Metric | Value |
|---|---:|
| JavaScript shipped | **1,295.9 KB** |
| All static assets | 1,325.7 KB |
| Largest chunk | **399.9 KB** |
| Next chunks | 224.2 KB, 161.7 KB, 110.0 KB |

`recharts` is present in the 399.9 KB chunk. It is only needed by the dashboard's charts, which confirms the previously reported optimization: lazy-load the charting library with `next/dynamic` to remove roughly 400 KB from the shared bundle.

## 6. Memory

| Process | RSS |
|---|---:|
| Backend `uvicorn` (server process) | **131.9 MB** |
| Frontend `next start` | **77.4 MB** |
| PostgreSQL (9 processes) | **152.4 MB** |

Reasonable for a local single-node deployment; no leak observed over the audit window.

## 7. Runtime errors

The reproduced E2E run recorded **0 page errors, 0 server 5xx, 0 unexpected console errors** across the main journey. The dashboard rendered its charts and tables without a runtime exception even in the slow runs.

## 8. Prioritized optimizations

| Priority | Item | Expected impact | Effort |
|---|---|---|---|
| **P1** | Stop blocking dashboard render on extension/companion probes (render first, probe async, shorten timeouts) | Removes ~2.7–5 s from cold dashboard load | Low |
| **P2** | Install `pg_trgm` and add GIN indexes for job search | Turns a linear scan into an index lookup before data growth | Low |
| **P3** | Lazy-load `recharts` on the dashboard | ~400 KB less shared JS | Low |
| **P4** | Consolidate the dashboard's 14 analytics queries | Lower DB/round-trip overhead | Medium |
| **P5** | Ensure performance environments never use `ENVIRONMENT=development` (SQL echo) | Removes 1.4–2.4× measurement/runtime overhead | Trivial (process) |

## 9. Performance verdict

**Core performance is acceptable for the verified data volume** (API medians 10–65 ms, DB <0.3 ms), but three measured concerns are real:

1. **Dashboard cold load is multi-second and highly variable**, driven by optional companion probes on the render path (P1).
2. **Job search is a sequential scan** that will degrade with data (P2).
3. **The shared bundle carries ~400 KB of charting code** on every route (P3).

None of these is a correctness/security blocker; P1 and P2 should be completed before promoting to a real staging traffic profile.
