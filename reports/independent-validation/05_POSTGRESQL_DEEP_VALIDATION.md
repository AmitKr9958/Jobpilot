# 05 — POSTGRESQL 17 DEEP VALIDATION

**Engine:** PostgreSQL **17.12** (x86_64-windows), service `postgresql-x64-17`
**Databases used:** disposable `jobpilot_audit_mig` (fresh migration), `jobpilot_validation_test` (integration tests), `jobpilot_e2e` (persistence harness). The developer database `jobpilot` was **never** written to.
**Read-only inspection:** constraints, schema, configuration.

---

## 1. Revision and configuration

| Item | Observed |
|---|---|
| Alembic head in repository | `e3f7a9c1b204` |
| `jobpilot_e2e` revision | `e3f7a9c1b204` |
| Freshly migrated disposable DB revision | `e3f7a9c1b204` |
| Public tables (both) | **39** |
| `users` columns | **14** (includes `token_version`) |
| Roles | `postgres` (superuser), `jobpilot` (developer DB owner), `jobpilot_test` (owner of disposable test DBs, superuser — local test provisioning only) |
| Backend connection | `postgresql+psycopg2://jobpilot_test:***@127.0.0.1:5432/jobpilot_e2e` |
| Pool configuration | `pool_pre_ping=True`, `pool_recycle=3600`, `connect_timeout=10` (`backend/app/db/session.py`) |

Credentials are not reproduced here. `jobpilot_test` being a superuser is acceptable only because it owns disposable local test databases; it must not be used for staging/production.

## 2. Migration validation from an empty database

```powershell
createdb jobpilot_audit_mig
$env:DATABASE_URL="…/jobpilot_audit_mig"
alembic upgrade head
```

| Metric | Result |
|---|---|
| Exit code | **0** |
| Duration | **22.6 s** |
| Final revision | `e3f7a9c1b204` (= head) |
| Tables created | 39 |
| Migration compatibility errors | none |

**Schema equivalence with the long-lived E2E database:**

```
fresh columns = 495   live columns = 495
Compare-Object → no differences
```

The fresh migration reproduces the exact `table.column:type` set of the database that was previously repaired from a stale revision. There is no schema drift and no hidden manual step.

## 3. Constraints and integrity

| Metric | Count |
|---|---:|
| Foreign keys | **49** |
| Unique constraints | **12** |

Unique constraints include the ones that carry business meaning:

```
applications_user_id_job_id_key
saved_jobs uq_saved_jobs_user_job
jobs_extern_id_source_key
notification_preferences_user_id_channel_key
recently_viewed_jobs uq_recently_viewed_user_job
resume_sections_resume_id_section_type_key
skills_user_id_name_key
…
```

Join tables carry two or three foreign keys each (`cover_letters` 3, `interview_records` 3, `applications` 2, `job_match_scores` 2, …). The persistence harness independently asserts:

- no orphaned `applications.user_id` → 0 rows;
- no orphaned `saved_jobs.job_id` → 0 rows;
- duplicate saved job → `409`, exactly one row remains;
- duplicate application → `409`, unique constraint holds.

## 4. Transaction behaviour

- **Commit:** every seeded record is visible to an independent `psycopg2` connection opened outside the application.
- **Rollback:** conflict paths (duplicate saved job, duplicate application, duplicate registration) leave no partial rows; counts confirm exactly one row in each successful case.
- **FK rejection:** the integration suite inserts an application with a non-existent `job_id` and asserts `IntegrityError`, then asserts the session remains usable after `rollback()` (`SELECT 1` succeeds) — transaction recovery verified.
- **Pool recovery:** the suite disposes the engine and the next request recovers transparently (`pool_pre_ping`).

## 5. User-data isolation

Independently verified through the API and SQL, not just by reading code:

| Probe | Result |
|---|---|
| User B lists applications | 200, **0** items |
| User B reads User A's application by id | **404** |
| User B lists saved jobs | 200, **0** items |
| SQL: application owned by the correct `user_id` | confirmed |

## 6. Persistence across a real backend restart

The harness stops the `uvicorn` process tree, starts a new process, waits for health, then re-authenticates and re-reads everything:

| Persisted entity | After restart |
|---|---|
| User + token validity | PASS |
| Profile (headline) | PASS |
| Preferences (locations, salary, skills) | PASS |
| Résumé metadata + encrypted file reference | PASS |
| Job record | PASS |
| Saved job | PASS |
| Application, status `Interview`, `submission_date`, `reviewed=true` | PASS |
| Application audit events (≥2) | PASS |
| Dashboard analytics | PASS |
| Alembic revision still `e3f7a9c1b204` | PASS |

Result: **45 seed passed / 18 verify passed / 0 failed**, both phases exit 0.

## 7. Can the stale-schema failure silently recur? — **Yes**

This is the most significant database finding.

The previous release was blocked because `jobpilot_e2e` was three Alembic revisions behind, yet the backend **started successfully** and only failed at request time with HTTP 500.

The same failure mode is still possible today:

1. `/api/v1/health` and `/api/v1/ready` call only `SELECT 1` (`backend/app/api/health_router.py:21`). They test *connectivity*, not *schema compatibility*.
2. No startup check compares `alembic_version` with the migration head. `main.py` creates tables only in development when `CREATE_ALL_ON_START=true`, and performs no version assertion in any environment.

**Empirical proof (disposable database, no project data touched):**

```powershell
createdb jobpilot_stale_probe            # 0 tables
DATABASE_URL=…/jobpilot_stale_probe  uvicorn … --port 8002
```

| Observation | Result |
|---|---|
| `GET /api/v1/health` | `database: ok`, `readiness: ready`, `app_status: ok` |
| `POST /api/v1/auth/register` | **HTTP 500** (`Internal server error`, request id returned) |

So a deployment with missing or stale migrations **looks healthy** to load balancers and orchestrators, while every real request fails. The previous "fix" repaired the specific database; it did not add a guard against recurrence.

**Recommendation:** make readiness assert schema compatibility — e.g. compare `alembic_version.version_num` to the packaged head (or a `schema_version` row) and return 503 with `database: "schema_outdated"` on mismatch. This is cheap and directly prevents the class of outage that blocked the previous release.

## 8. Other database observations

| Item | Observation |
|---|---|
| `pg_trgm` | Available (v1.6) but **not installed** |
| Full-text search objects | none |
| Triggers | 0 non-internal triggers (timestamps are application-managed) |
| Indexes on searched text | none suitable for `%…%` (see `07_PERFORMANCE_REASSESSMENT.md`) |

## 9. PostgreSQL verdict

**Migration, schema, constraints, transactions, isolation and restart durability: VERIFIED.**
**Recurrence protection for stale schemas: NOT VERIFIED — health lies in that scenario (High operational risk).**

All results come from disposable databases; the developer and any hosted database were untouched.
