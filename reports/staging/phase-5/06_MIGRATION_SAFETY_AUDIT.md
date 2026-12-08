# 06 — MIGRATION SAFETY AUDIT

**Finding: the container automatically runs `alembic upgrade head` against whatever `DATABASE_URL` it is given, with no staging/production guard.**
No migration was executed in this phase. A guard is **proposed**, not applied.

---

## 1. Verified current behaviour

`backend/Dockerfile:32`:

```
CMD ["sh", "-c", "alembic -c /app/alembic.ini upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --timeout-keep-alive 30"]
```

Other verified facts:

- `backend/app/db/migrations/env.py` resolves the database from `settings.DATABASE_URL`.
- `Dockerfile:14` sets `ENV ENVIRONMENT=production` (platform env can override).
- `CREATE_ALL_ON_START` is refused outside development.
- `/api/v1/ready` detects a stale/empty schema **after** the fact (returns 503), but does not prevent a migration against the wrong database.

## 2. Required safety checks vs. current state

| # | Check | Enforced today? |
|---|---|---|
| 1 | `ENVIRONMENT` explicitly identifies staging | **No** (no guard; default in image is production) |
| 2 | Database hostname equals the authorized staging host | **No** |
| 3 | Database identity (`current_database()`) verified | **No** |
| 4 | Database is not production | **No** |
| 5 | Packaged migration head equals the expected release revision | **No** |
| 6 | Backup/rollback documented before migration | **No** (runbook exists; not enforced) |

**Risk:** a misconfigured `DATABASE_URL` on a staging service could migrate a production database on first boot. This is a genuine blocker for automatic migration.

## 3. Options

### Option A (smallest change, recommended for first deploy): do **not** auto-migrate

Change the start command to `uvicorn` only and run migrations as an explicit, approved operator step **after** verifying isolation.

- Pros: no code change beyond the CMD; impossible to auto-migrate the wrong DB.
- Cons: requires an extra manual step/job; the app will report `schema_missing` (503) until migrated — which is the correct, visible failure.
- Proposal (not applied): `CMD ["sh","-c","exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --timeout-keep-alive 30"]`

### Option B (defence in depth): guarded entrypoint

Prepared, **not wired**: `deploy/entrypoint.staging.sh`. It fails closed unless all of the following hold:

1. `ENVIRONMENT=staging`;
2. `ALLOW_AUTO_MIGRATIONS=true` (explicit opt-in);
3. `DATABASE_URL` host == `EXPECTED_DB_HOST` and database == `EXPECTED_DB_NAME`;
4. host is not in `DENY_DB_HOSTS` and not equal to `PRODUCTION_DB_HOST`;
5. packaged Alembic head is single and equals `EXPECTED_ALEMBIC_REVISION`;
6. a live connection confirms `current_database()` matches;
7. after `upgrade head`, the applied revision equals the head (otherwise exit 1 before uvicorn).

It never prints the connection string, password or keys — only host/db name and the revision.

**Adoption would require a code change** (copy the script, chmod, change `CMD`), a unit test for the guard, an integration test on a disposable PostgreSQL 17 database, and a new release. `Dockerfile` was **not** modified now.

## 4. Recommended sequence for staging

1. Keep the current image for the first deploy **without** auto-migration (Option A), or adopt Option B in a follow-up patch.
2. Verify the staging DB identity with the SQL in `03_NEON_STAGING_ISOLATION_PLAN.md`.
3. Take a backup.
4. Run `alembic upgrade head` explicitly (approved).
5. Confirm revision `e3f7a9c1b204` and `/api/v1/ready` → 200.
6. Only then enable any auto-migration path.

## 5. Tests required if Option B is adopted

| Test | Expected |
|---|---|
| `ENVIRONMENT=production` | guard refuses (exit ≠ 0) |
| `ALLOW_AUTO_MIGRATIONS` unset/false | guard refuses |
| host ≠ `EXPECTED_DB_HOST` | guard refuses |
| DB name ≠ `EXPECTED_DB_NAME` | guard refuses |
| host in `DENY_DB_HOSTS` / equals `PRODUCTION_DB_HOST` | guard refuses |
| packaged head mismatch | guard refuses |
| disposable staging DB at head | guard passes, no migration |
| disposable staging DB behind head | migrates, verifies, exits 0 |
| disposable DB with empty schema | migrates, 39 tables, readiness 200 |

## 6. Not executed

No migration was run; `Dockerfile` was not modified; no startup wrapper was installed; no guard test was executed.
