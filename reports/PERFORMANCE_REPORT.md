# PERFORMANCE AND RELIABILITY REPORT — JobPilot Pro

**Date:** 2026-12-08
**Harness:** `scripts/perf_audit.py` → `tmp/audit/perf_audit.json` (50 samples warm-up + 15 measured per endpoint)
**Data set:** 51 jobs, 28 users, `jobpilot_e2e` on PostgreSQL 17.12
**Machine:** local Windows host; backend and database on loopback

Two configurations were measured, because the comparison itself is a finding.

- **Development mode** (`ENVIRONMENT=development`, SQLAlchemy `echo=True`): every query and bind parameter is printed to the console.
- **Deployment-like mode** (`ENVIRONMENT=test`, echo off, startup guards active): the representative numbers used for the release decision.

---

## 1. API latency (deployment-like mode, ms)

| Endpoint | Mean | p50 | p95 | Max |
|---|---|---|---|---|
| `GET /api/v1/health` | 9.49 | 9.54 | 18.23 | 18.23 |
| `GET /api/v1/jobs?page=1&page_size=25` | 29.53 | 29.35 | 41.50 | 41.50 |
| `POST /api/v1/jobs/search` | **65.31** | 65.74 | 75.57 | 75.57 |
| `POST /api/v1/jobs/match/batch` (10 IDs) | 27.48 | 26.81 | 36.04 | 36.04 |
| `GET /api/v1/applications` | 23.24 | 23.26 | 27.39 | 27.39 |
| `GET /api/v1/saved-jobs` | 23.67 | 20.00 | 47.43 | 47.43 |
| `GET /api/v1/resumes` | 16.59 | 17.13 | 18.93 | 18.93 |
| `GET /api/v1/analytics/dashboard` | 38.27 | 39.72 | 44.41 | 44.41 |
| `GET /api/v1/users/me/preferences` | 16.63 | 14.22 | 30.65 | 30.65 |

For reference, the same probes in development mode were **1.4–2.4× slower** (`health` 14.64 ms, `jobs` 49.12 ms with a 145 ms p95, `analytics` 92.94 ms), confirming that debug SQL echo — not the application — dominates local latency. Production must never run with `ENVIRONMENT=development`.

**Assessment:** every critical endpoint is comfortably inside interactive budgets (<100 ms p95) on this host. `POST /jobs/search` is the slowest and is the one path that will not scale linearly (see §5).

## 2. PostgreSQL hot paths (server-side `EXPLAIN ANALYZE`)

| Query | Execution time |
|---|---|
| jobs list (page 25) | 0.163–0.234 ms |
| applications by user (50) | 0.213–0.306 ms |
| saved jobs join | 0.092–0.166 ms |
| match scores by user (50) | 0.146–0.283 ms |

Database time is a rounding error next to HTTP/auth overhead at this data volume. No missing index was found for these access paths.

## 3. Startup, memory and bundle

| Metric | Value |
|---|---|
| Backend startup → first healthy response (deployment-like) | **6.1 s** (Python import + engine init + first DB connect) |
| Backend RSS | **~122 MB** (server process) |
| Frontend production server RSS | **~89 MB** |
| PostgreSQL RSS | ~105 MB across 8 processes |
| Frontend JavaScript shipped (`frontend/.next/static`) | **1,295.9 KB** (1,325.7 KB all static incl. CSS/fonts) |
| Largest chunks | 399.9 KB, 224.2 KB, 161.7 KB, 110.0 KB |

The three largest chunks correspond to the charting stack (`recharts`) and the shared framework bundle. The dashboard is the only page that needs charts; the App Router already splits per route, but `recharts` still lands in a shared chunk.

**Recommendation (non-blocking):** lazy-load `recharts` with `next/dynamic` inside the analytics cards to cut the initial route payload by roughly 400 KB. This is a measurable improvement, not a correctness defect.

## 4. N+1 and unnecessary requests

| Area | Finding |
|---|---|
| Job list, applications list, saved-jobs list | Use `joinedload` on company/job relationships — **no N+1** found |
| `POST /jobs/match/batch` | One score query for the batch, then one `upsert` per uncached job — N writes are intentional and bounded to 50 IDs |
| Dashboard analytics | **14 separate aggregate queries** per load. Acceptable at current scale (<45 ms) but the highest-value consolidation target (single grouped query or short-lived cache) |
| Frontend | Dashboard fires analytics + jobs + applications concurrently; jobs page fires registry + saved + saved-searches + recent concurrently, then one batch-match. No duplicate or waterfall requests were observed in the browser trace |

## 5. Scaling risk: job search

`services/job.search` uses `ILIKE '%keyword%'` across `jobs.title`, `jobs.job_description` and `companies.name`. Existing indexes (`jobs_pkey`, `ix_jobs_url`, `ix_jobs_source_posted`, `ix_jobs_company_id`, `ix_jobs_extern_id`, `ix_jobs_career_url`, `ix_jobs_is_deleted`) cannot serve a leading-wildcard match.

At **51 rows** the query completes in ~65 ms end-to-end. At 100k+ rows this becomes a full table scan of large text columns.

**Recommendation:** add a `pg_trgm` GIN index on the searched columns (or a `tsvector` full-text index) before the registry grows beyond a few thousand rows. Not a release blocker at the verified data volume, but it must be tracked.

## 6. Reliability

| Property | Evidence |
|---|---|
| Liveness vs readiness | `/api/v1/health` distinguishes `app_status` from `readiness`/`database`; `/api/v1/ready` returns **503** when the database is unreachable (observed live during the misconfigured-role phase) |
| Connection recovery | `pool_pre_ping=True`, `pool_recycle=3600`; the PG pytest module disposes the engine and the next request recovers transparently |
| Transient write contention | Batch matching sorts IDs to avoid lock-order inversion and retries up to 3 times on `OperationalError`/`IntegrityError` with rollback |
| Restart durability | Full backend restart preserved every record (45 seed + 18 verify checks) |
| Error recovery in the UI | Aborted job API rendered an error banner instead of a blank page; session expiry redirects cleanly; duplicate actions are refused with actionable messages |
| Health honesty | The system reported `database: unavailable` rather than faking success when credentials were wrong |

## 7. Conclusion

- Interactive performance is good for the verified workload (p95 ≤ 76 ms on every measured endpoint, database <1 ms).
- No N+1 query or redundant frontend request was found.
- Two forward-looking improvements are recorded: **lazy-load the charting bundle** and **add a trigram/full-text index for job search**.
- Neither is a blocker for this release; both are listed in `reports/PRODUCTION_READINESS.md` as follow-ups.
