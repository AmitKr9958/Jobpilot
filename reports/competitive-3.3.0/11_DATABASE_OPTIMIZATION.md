# 11 — DATABASE OPTIMIZATION (P2)

## Status: NOT IMPLEMENTED — analysis only

## Verified state

- PostgreSQL 17.12, Alembic head `e3f7a9c1b204`, 39 tables, readiness `database=ok schema=ok`.
- No schema changes were required by the 3.3.0 features: dedupe and résumé comparison are read-only services.
- Search still uses `ILIKE` sequential scans; `pg_trgm` is available locally (v1.6) but not installed.
- No migration was created or applied this phase; no production/cloud database was touched.

## Plan (requires migration + rollback test)

1. Painstaking query-plan review for job search and résumé listing.
2. `CREATE EXTENSION IF NOT EXISTS pg_trgm`; GIN indexes on `jobs.title`, `jobs.job_description`, `companies.name`.
3. Benchmark before/after on the disposable test database; test `alembic downgrade`.
4. Keep a fallback when the extension is unavailable.

## Classification

**Implemented:** none. **Tested:** existing schema/readiness only. **Not executed:** index migration, query plans, rollback. **Blocked by scope**, not by infrastructure.
