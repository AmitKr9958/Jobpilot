# POSTGRESQL 17 PERSISTENCE VERIFICATION — JobPilot Pro

**Engine:** PostgreSQL **17.12** (x86_64-windows), service `postgresql-x64-17`
**Database under test:** `jobpilot_e2e` (isolated release database; the developer database `jobpilot` was never written to)
**Backend:** real `uvicorn` process on `127.0.0.1:8000` (no TestClient, no SQLite, no mocks)
**Harness:** `scripts/run_pg_e2e_harness.ps1` → `scripts/pg_persistence_verify.py`
**Method:** drive the real HTTP API → inspect PostgreSQL independently with `psycopg2` → **restart the backend** → re-authenticate → re-read everything through the API and re-verify in SQL.

```
SEED   : 45 passed / 0 failed / 0 blocked
VERIFY : 18 passed / 0 failed / 0 blocked   (after a full backend restart)
```

Artifacts: `tmp/pg_verify/seed_report.json`, `tmp/pg_verify/verify_report.json`, `tmp/pg_verify/checkpoint.json`, `tmp/pg_verify/harness_summary.json`, `tmp/logs/pg_harness*.log`.

---

## 0. Migration readiness (checked first, because it was the failure)

| Item | Before | After |
|---|---|---|
| `alembic_version` in `jobpilot_e2e` | `f4b8d2e6c910` | `e3f7a9c1b204` (head) |
| Public tables | 35 | 39 |
| `users.token_version` | **missing** | present |

`alembic upgrade head` was executed against the isolated test database only. The harness re-runs it idempotently and asserts the revision at head; the post-restart phase asserts it again.

## 1. Workflow results (all through the real API, all confirmed in SQL)

| # | Required workflow | Checks | Result |
|---|---|---|---|
| 1 | User registration | `POST /auth/register` 201; SQL row with `role`, `token_version=1` | PASS |
| 2 | User login | `POST /auth/login` 200, fresh token | PASS |
| 3 | Session/token validation | `GET /users/me` 200 with the same id; unauthenticated request → 401 | PASS |
| 4 | Job creation / ingestion | admin fixture → `POST /jobs` 201; SQL row with real `source`/`url` | PASS |
| 5 | Job search | `POST /jobs/search` 200, bare JSON array, contains the created job | PASS |
| 6 | Job matching | `POST /jobs/match/batch` returns a score for the job; `job_match_scores` row persisted | PASS |
| 7 | Saved job creation | `POST /saved-jobs` 201; duplicate → 409; exactly one row (unique constraint) | PASS |
| 8 | Saved job retrieval | `GET /saved-jobs` contains the job; survives restart | PASS |
| 9 | Resume upload + metadata | `POST /resumes/upload` 201; encrypted file path, `word_count=39`, `status=ready`, sections persisted | PASS |
| 10 | Application creation | `POST /applications` 201 with `Review Required`, **no** `submission_date`; duplicate → 409 | PASS |
| 11 | Application status updates | reviewed → authorized submit → `Applied` + date → `Interview`; audit events | PASS |
| 12 | User preference updates | `PUT /users/me/preferences` 200; values persisted; survive restart | PASS |
| 13 | Dashboard analytics | `GET /analytics/dashboard` 200 before and after restart | PASS |

## 2. Human-confirmation gate (security-critical, verified three ways)

| Attempt | Expected | Observed |
|---|---|---|
| `PUT /applications/{id}/submit` **without** `confirm` | refused | **409** "Human confirmation is required…" |
| `PUT /applications/{id}/submit?confirm=true` while **not reviewed** | refused | **409** "Mark the application as reviewed…" |
| Reviewed + `confirm=true` | recorded | **200**, `status=Applied`, `submission_date` set, `human_confirmed: true` event |
| Creating an application directly with `status=Applied` and `reviewed=false` | refused | **409** |
| Submission audit event forged via `POST /{id}/event` with `event_type=submitted` | refused | **403** |

No application was submitted to any real employer. The API records a submission the human already performed outside the system; it never performs one.

## 3. Constraint, transaction and isolation checks

| Check | Result |
|---|---|
| Foreign keys — orphaned `applications.user_id` | **0 rows** |
| Foreign keys — orphaned `saved_jobs.job_id` | **0 rows** |
| Unique constraint — saved job per (user, job) | exactly **1** row after a duplicate save attempt |
| Unique constraint — application per (user, job) | duplicate creation refused with **409** |
| Unique constraint — user email | duplicate registration refused with **409** (also covered by pytest) |
| Transaction commit | every seeded row is visible to an independent psycopg2 connection |
| Rollback | duplicate/conflict paths leave no partial rows (verified by counts) |
| User ownership | `sql_application_owned_by_user`; application and resume queries are scoped by `user_id` |
| Cross-user isolation | second user sees **0** applications, **0** saved jobs; direct `GET /applications/{id}` → **404** |
| Null handling | `submission_date` null before confirmation, non-null after; `job_match_scores` optional fields nullable |
| Date/time handling | `submission_date` persisted as a real `date` (`2026-12-08`) and survived restart |
| JSON fields | `matching_weights_json` validated on write (422 on `NaN`/unknown keys — covered by backend suite); resume sections stored as JSON text |
| Restart durability | user, profile, preferences, resume, job, saved job, application, status, submission date, reviewed flag, events and analytics all re-read successfully after restarting the backend process |

## 4. What restarted, precisely

The PowerShell harness:

1. verified PostgreSQL 17 connectivity,
2. ensured Alembic was at head,
3. reused the healthy backend,
4. ran **seed** (45 checks),
5. **killed the uvicorn process tree**, waited for port 8000 to be free, started a new `uvicorn` process, and polled `/api/v1/health` until `database=ok`,
6. ran **verify** (18 checks) against the new process,
7. wrote a combined summary JSON.

This proves PostgreSQL durability rather than in-process caching.

## 5. Notes and scope limits

- A dedicated `*_test`/`*_ci` database was used for every write. The developer database `jobpilot` and any deployed database were untouched.
- The seed phase temporarily promotes its own throwaway fixture user to `admin` **inside the isolated test database** so that the admin-only `POST /jobs` ingestion contract can be exercised. No production role was changed.
- The destructive PostgreSQL pytest module (`test_postgres_integration.py`, which drops and recreates every table) was run against the disposable `jobpilot_ci` database, never `jobpilot_e2e` or `jobpilot`.
- Live third-party job ingestion (`/jobs/discover`) was exercised through the product's own code path in earlier sessions, but this harness deliberately does not depend on external providers; it creates a real job through the admin API instead.
