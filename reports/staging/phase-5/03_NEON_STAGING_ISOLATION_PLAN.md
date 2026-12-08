# 03 — NEON STAGING ISOLATION PLAN

**Status: BLOCKED — no Neon access, no staging project/branch, nothing created or read.**
The production project `jobpilot-pro-production` was **not** accessed, branched, queried or modified.

---

## 1. Verified facts

| Fact | Evidence |
|---|---|
| Neon credentials/CLI | absent (`NEON_API_KEY`, `NEON_PROJECT_ID`, `neonctl` all missing) |
| Neon hostnames/project/branch ids in repo | **none found** in `render.yaml`, workflows, README, docs, or reports |
| Staging database | **does not exist / unverified** |
| Production database | untouched; no connection attempted |

## 2. Separate project vs. separate branch

| Criterion | Separate Neon project (recommended) | Branch of `jobpilot-pro-production` |
|---|---|---|
| Isolation | **Strong** — separate project, host, credentials, quotas, deletion blast radius | Weaker — same project; a mis-pointed console/API can reach production branches |
| Data inheritance | Starts empty; run migrations | A branch created from `main` **copies production data (PII)** — unacceptable for staging |
| Credentials | Independent role/password | Same project roles; easier to confuse |
| Cost | Free tier | Free tier (branch storage counts against the project) |
| Cleanup | Delete project; production untouched | Delete branch; production untouched if careful |
| Recommendation | **YES** | Only if a **schema-only, data-free** branch is possible and explicitly verified |

**Recommendation:** create a **separate Neon project** (e.g. `jobpilot-pro-staging`) on PostgreSQL **17**, empty, and migrate it with `alembic upgrade head`. This avoids copying production data and removes credential ambiguity.

## 3. How to prove isolation before migrating

Run these against the candidate database and record the output (no secrets):

```sql
SELECT current_database();              -- expect the staging DB name
SELECT current_user;                    -- expect the staging role
SELECT inet_server_addr(), inet_server_port();
SELECT version();                       -- expect PostgreSQL 17.x
SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public';  -- expect 0 before migration
SELECT to_regclass('public.alembic_version');                                  -- expect NULL before migration
```

Plus, outside SQL:
- confirm the connection **hostname** equals `EXPECTED_DB_HOST` and **not** the production host;
- confirm the Neon **project id/branch id** in the console is the staging one;
- confirm the staging project was created new/empty (no imported production data);
- record the checks in the deployment log.

## 4. Preventing accidental production migrations

Layered controls (all required):

1. **Separate project + separate credentials** (above).
2. **Blueprint env isolation:** staging service has its own `DATABASE_URL` secret; production values are never copied.
3. **Startup guard (proposed, `deploy/entrypoint.staging.sh`):**
   - refuse unless `ENVIRONMENT=staging`;
   - refuse unless `ALLOW_AUTO_MIGRATIONS=true`;
   - require `DATABASE_URL` host == `EXPECTED_DB_HOST` and database == `EXPECTED_DB_NAME`;
   - refuse hosts in `DENY_DB_HOSTS` or equal to `PRODUCTION_DB_HOST`;
   - verify packaged Alembic head == `EXPECTED_ALEMBIC_REVISION`;
   - connect and confirm `current_database()` before migrating.
4. **No production credentials on the Render staging service** — not even as unused variables.
5. **Manual gate for the first deploy:** keep `ALLOW_AUTO_MIGRATIONS=false` until the guard is adopted or the first migration is run manually after identity verification.

## 5. Staging credentials

| Requirement | Plan |
|---|---|
| Role | dedicated staging role with only the privileges the app needs |
| Password | newly generated, stored only in Render's secret settings |
| TLS | `sslmode=require` in the connection URL |
| Rotation | rotate on schedule and on any suspected exposure; never reuse production credentials |
| Display | never printed in reports/terminal; this repository stores only placeholders |

## 6. Verifying the revision after deployment

```bash
# from an authorized operator environment
psql "$STAGING_DATABASE_URL" -tAc "select version_num from alembic_version;"   # expect e3f7a9c1b204
curl -s https://<staging-api>/api/v1/ready                                    # expect 200, schema ok
```

Also assert `/api/v1/ready` returns **503** if the revision is moved back (test on a disposable DB, not staging).

## 7. Backup and restore (staging)

| Item | Plan |
|---|---|
| Pre-migration backup | provider snapshot/branch copy or `pg_dump` immediately before the first deploy |
| Routine backup | enable Neon PITR/backups for the staging project |
| Restore drill | restore into a scratch database and verify row counts + readiness before staging data matters |
| Rollback | delete/recreate the staging project from the backup; production untouched |

## 8. Blockers

| Blocker | Needed |
|---|---|
| No Neon access | API key or console access to create the staging project/branch |
| No staging credentials | create role/password (only in provider dashboard) |
| No migration authorization | explicit approval for `alembic upgrade head` on the verified staging DB |

## 9. Not executed

No Neon project/branch was created, read, branched, connected, migrated, backed up or deleted.
