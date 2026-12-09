# 12 — PERFORMANCE BENCHMARK

## Status: NOT EXECUTED this phase (no new index/query changes to measure)

Previous measured baselines (unchanged application code paths, same local dataset):

| Endpoint | Mean (ms) | p95 (ms) |
|---|---:|---:|
| GET /api/v1/jobs | 44.65 | 120.12 |
| POST /api/v1/jobs/search | 89.16 | 549.58 |
| POST /api/v1/jobs/match/batch | 37.84 | 51.52 |
| GET /api/v1/applications | 35.52 | 80.44 |
| GET /api/v1/analytics/dashboard | 103.50 | 211.99 |

New 3.3.0 endpoints:

| Endpoint | Complexity | Measured |
|---|---|---|
| `GET /jobs/recommended` (existing 3.2.0) | ≤100 deterministic match computations | functional tests only |
| `GET /jobs/{id}/duplicates` | ≤300 pair comparisons, pure Python | functional tests only |
| `GET /resumes/{id}/compare/{other}` | section diff on small documents | functional tests only |

No performance-improvement claim is made. Benchmarking these endpoints on a realistic dataset remains future work.

## Classification

**Implemented:** none. **Tested:** functional correctness. **Not executed:** latency benchmarks. **Future:** benchmark with pg_trgm indexes.
