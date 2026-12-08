# 11 — DATABASE AND PERFORMANCE

**Phase 15/14.** Schema unchanged in this phase; the extension-only change required no migration. No cloud database was touched.

---

## 1. Database state (verified this phase)

| Item | Value |
|---|---|
| Engine | PostgreSQL 17.12, local service |
| Database | `jobpilot_e2e` (developer DB `jobpilot` untouched) |
| Alembic revision | `e3f7a9c1b204` (= packaged head) |
| Tables | 39 |
| Readiness | `/api/v1/ready` → 200, `database=ok`, `schema=ok` |
| Schema changes this phase | **none** (extension/client-only change) |
| Migration safety | Fail-closed guard remains proposed, not wired; no deployment |

## 2. Backend/data regression (executed)

| Suite | Result |
|---|---|
| Backend pytest | **153 passed, 0 failed, 5 skipped**, exit 0 (102 s) |
| PostgreSQL integration (prior run, unchanged code) | 12/12 |
| Persistence harness (prior run, unchanged code) | 45 + 18 |
| Auth/ownership/upload probes | 23/23 |

## 3. Query performance

From the audited measurements (same data volume):

| Query | Execution |
|---|---:|
| jobs list (page 25) | ~0.2 ms |
| applications by user | ~0.3 ms (one 108 ms outlier under load) |
| saved jobs join | ~0.1-0.2 ms |
| match scores by user | ~0.1-0.2 ms |

Job search remains the only material slowdown because it uses leading-wildcard `ILIKE`:

```
Seq Scan on jobs ... Execution Time: ~17 ms (53 rows, 118 shared buffers)
```

## 4. `pg_trgm` / indexing

| Item | Status |
|---|---|
| `pg_trgm` availability | Available (v1.6), not installed |
| Index migration | **NOT IMPLEMENTED this phase** |
| Before/after measurement | Not performed |
| Rollback test | Not performed |
| Reason | Needs a migration + disposable-DB verification; not sufficient time in this phase |
| Recommendation | Add extension + GIN indexes on `jobs.title`, `jobs.job_description`, `companies.name`; measure and test downgrade |

## 5. Extension data

- Candidate 3.2.0 continues to store jobs/profile/applications in `chrome.storage.local` and credentials in encrypted IndexedDB.
- Sync now writes `candidate_profile` skills/experience/education (new), improving matching.
- Storage survived a full Chrome restart (E2E evidence).

## 6. Performance of the new sync

The sync adds three lightweight GET requests. In E2E it completed within the same sync round-trip with no visible delay (sync reported jobs=54, skills=4, experience=1, education=1). No measurable regression observed.

## 7. Classification

| Class | Items |
|---|---|
| Verified | schema/readiness, persistence, query timings, storage persistence |
| Passed | backend regression, data integrity |
| Not executed | migration/index work, production-scale load |
| Future | trigram index + rollback test; query-plan regression test |

## 8. Verdict

**PASS for data integrity/regression; search-index optimisation remains future work.**
