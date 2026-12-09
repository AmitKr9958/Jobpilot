# 08 — DATABASE AND PERFORMANCE (P2)

## Status: NOT IMPLEMENTED this phase — no migration, no index change

- PostgreSQL 17.12 remains at Alembic head `e3f7a9c1b204`; schema unchanged by 3.4.0 (mock sessions and comparison use existing tables/services).
- `pg_trgm` remains uninstalled; no GIN indexes added; no benchmark run.
- No production/cloud database was contacted.

## Measured baseline (prior phase, unchanged queries)

| Endpoint | Mean ms | p95 ms |
|---|---:|---:|
| GET /jobs | 44.65 | 120.12 |
| POST /jobs/search | 89.16 | 549.58 |
| GET /applications | 35.52 | 80.44 |
| GET /analytics/dashboard | 103.50 | 211.99 |

## Deferred work (needs migration + rollback test)

1. Query-plan capture before/after.
2. `pg_trgm` + GIN indexes, measured on disposable DB.
3. Reversible Alembic migration with upgrade/downgrade tests.
4. Benchmark report with dataset size and p50/p95.

**Classification:** Not executed. **Risk:** search scalability; documented, not a regression.
