# 05 — DATABASE MIGRATION AND BENCHMARK (pg_trgm)

## Migration

`backend/app/db/migrations/versions/f5c2e8a91d03_add_pg_trgm_search_indexes.py` (down_revision `e3f7a9c1b204`):

- `CREATE EXTENSION IF NOT EXISTS pg_trgm`
- GIN trigram indexes: `ix_jobs_title_trgm`, `ix_jobs_description_trgm`, `ix_companies_name_trgm`
- `downgrade` drops only those indexes, never the extension.

## Tested on disposable DB `jobpilot_validation_trgm`

| Step | Result |
|---|---|
| Upgrade to old head `e3f7a9c1b204` | pass |
| Seed 5,000 synthetic jobs | pass |
| Baseline ILIKE query (20 runs) | median **13.701 ms**, p95 15.781 ms, plan Aggregate/Seq Scan |
| Upgrade to head | pass; indexes created |
| Post-index query | median **15.821 ms**, p95 47.815 ms, plan still Seq Scan |
| Downgrade -1 | pass; trgm indexes removed (count 0) |
| Re-upgrade | pass |

## Honest conclusion

At **14% selectivity** on 5,000 rows the planner legitimately prefers a sequential scan; measured speedup was **0.87x (no improvement)**. The indexes are correct and reversible, but they only help more selective/longer substring searches and larger tables. **No performance-improvement claim is made.** Production would need representative data and `EXPLAIN`-driven validation (and `CREATE INDEX CONCURRENTLY` outside a transaction).

Migration applied to the **local dev database only**; no cloud/production database was touched.
