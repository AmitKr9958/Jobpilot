# 03 — SCHEMA READINESS FIX

**Defect:** an empty PostgreSQL database reported `readiness: ready` while registration returned HTTP 500.
**Root cause:** readiness ran only `SELECT 1`; it validated connectivity, never schema compatibility.
**Status:** fixed and verified — **8/8 PostgreSQL scenarios pass**, migrated databases remain HTTP 200.

---

## 1. Implementation

New service `backend/app/services/schema_readiness.py` + rewritten `backend/app/api/health_router.py`.

### What readiness now validates (PostgreSQL)

1. connectivity (`SELECT 1`);
2. `alembic_version` exists and is readable;
3. exactly one revision row is recorded;
4. the recorded revision equals the **single Alembic head of this build**;
5. the migration scripts themselves expose exactly one head (multiple heads → unsupported);
6. every critical table exists;
7. every critical column exists;
8. the schema is not in an incompatible state.

The expected head is resolved at runtime from the packaged `alembic.ini` via `ScriptDirectory.get_heads()` — **no revision is hardcoded**, so future migrations cannot silently invalidate the check.

Critical structures verified: `users` (incl. `token_version`), `companies`, `jobs`, `resumes`, `resume_sections`, `candidate_preferences`, `saved_jobs`, `applications` (incl. `submission_date`, `reviewed`), `job_match_scores`.

SQLite (development/unit-test only) falls back to the structural checks, because its schema is created from ORM metadata rather than migrations. PostgreSQL is the only supported deployment engine and receives the full revision enforcement.

### Endpoint contract

| Endpoint | Semantics | Status |
|---|---|---|
| `GET /api/v1/health` | **Liveness** — the process can answer | Always **200**, while the body still reports the true serving state (`readiness`, `database`, `schema`) |
| `GET /api/v1/ready` | **Readiness** — safe to serve with the required schema | **200** only when database + schema are valid, otherwise **503** |

Safe reason codes returned to clients (no SQL, connections, credentials or traces):

`ready`, `database_unavailable`, `schema_missing`, `schema_outdated`, `schema_multiple_heads`, `schema_incompatible`.

Technical detail (revision values, missing table/column names, tracebacks) is logged server-side only.

## 2. PostgreSQL 17 test matrix

Executed with `RUN_POSTGRES_TESTS=1` against disposable databases (`*_test`), each created from a template migrated with the real `alembic upgrade head`:

```powershell
cd backend; $env:RUN_POSTGRES_TESTS="1"
.\.venv\Scripts\python.exe -m pytest app/tests/test_schema_readiness.py -q
```

| # | Condition | Expected | Observed | Result |
|---|---|---|---|---|
| 1 | Fresh empty database | 503 `schema_missing` | 503 `schema_missing`; `/health` still 200 | **PASS** |
| 2 | No `alembic_version` table | 503 `schema_missing` | 503 `schema_missing` | **PASS** |
| 3 | Schema behind migration head | 503 `schema_outdated` | 503 `schema_outdated` | **PASS** |
| 4 | Schema at current head | 200 `ready` | 200 `ready`, `schema=ok` | **PASS** |
| 5 | Missing critical table (`resume_sections`) | 503 `schema_incompatible` | 503 `schema_incompatible` | **PASS** |
| 6 | Missing critical column (`users.token_version`) | 503 `schema_incompatible` | 503 `schema_incompatible` | **PASS** |
| 7 | Database unavailable | 503 `database_unavailable` | 503; `database=unavailable` | **PASS** |
| 8 | Multiple recorded heads | 503 `schema_multiple_heads` | 503 `schema_multiple_heads` | **PASS** |

**8 passed, 0 failed, exit 0, 139 s.** Log: `tmp/remediation/schema_matrix.log`.

## 3. Live verification

After restarting the real backend (version 3.1.1) against the migrated `jobpilot_e2e` database:

```
GET /api/v1/health → 200 {"database":"ok","schema":"ok","readiness":"ready","version":"3.1.1"}
GET /api/v1/ready  → 200 {"status":"ready","schema":"ok","database":"ok"}
GET /api/v1/version → {"version":"3.1.1"}
```

Before the fix, an empty database produced `readiness: ready` + HTTP 500 on registration; that scenario is now case 1 above and returns **503**.

## 4. Developer database safety

- The matrix only creates/drops `jobpilot_schema_*_test` databases.
- The `jobpilot` developer database was never connected to or modified.
- No migration was run against an existing user database; readiness is read-only.

## 5. Files changed

| File | Change |
|---|---|
| `backend/app/services/schema_readiness.py` | **new** — Alembic-aware schema validation with safe reason codes |
| `backend/app/api/health_router.py` | liveness/readiness separation; schema-aware `/ready` |
| `backend/app/tests/test_schema_readiness.py` | **new** — 8-case PostgreSQL matrix (opt-in) |
| `backend/app/tests/test_production_hardening_p0.py` | health test updated to the new contract (now also asserts schema-failure and DB-down behaviour) |

## 6. Residual notes

- Readiness performs schema reflection on each call (a few milliseconds). Acceptable for orchestrator probes; it could be cached with invalidation if probe frequency becomes high.
- The live `/api/v1/version` reports `commit: "unknown"` unless `GIT_COMMIT` is supplied by the deployment. This is a staging configuration item, not a defect in the readiness fix (see `07_STAGING_GAP_ASSESSMENT.md`).
