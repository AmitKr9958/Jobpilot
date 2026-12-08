# STAGING DEPLOYMENT CHECKLIST — JobPilot Pro 3.1.1

This checklist is a **dry-run preparation document**. It does not authorize a
deployment and contains no secret values. Follow it only after the staging
provider and credentials have been explicitly approved.

---

## 1. Required environment variables

| Variable | Requirement |
|---|---|
| `ENVIRONMENT` | `staging` or `production` (never `development`) |
| `DATABASE_URL` | PostgreSQL 17 with TLS to a remote host |
| `SECRET_KEY` | ≥32 random characters, not the repository default |
| `RESUME_ENCRYPTION_KEY` | ≥32 random characters, distinct from `SECRET_KEY` |
| `OAUTH_ENCRYPTION_KEY` | ≥32 random characters, distinct from both above |
| `BACKEND_CORS_ORIGINS` | Explicit JSON array (e.g. `["https://staging.example.com"]`) |
| `REDIS_URL` | Reachable Redis; required for multi-worker rate limiting |
| `SCHEDULER_ENABLED` | `false` unless the scheduler is intended |
| `SCHEDULER_TOKEN` | Long random value if the scheduler is enabled |
| `ARTIFACTS_DIR` | Path on a persistent volume (default `data/artifacts`) |
| `GIT_COMMIT` | Optional build metadata surfaced by `/api/v1/version` |
| `NEXT_PUBLIC_API_URL` | HTTPS backend origin, no path suffix (frontend build arg) |
| `ALLOW_INSECURE_LOCAL_API` | **Must be unset** outside local loopback testing |

Generate secrets with:
`python -c "import secrets; print(secrets.token_urlsafe(48))"`

## 2. Pre-deploy

- [ ] Provision PostgreSQL 17 (TLS, restricted network) and Redis.
- [ ] Generate the four secrets above independently; store them in the platform secret store.
- [ ] Mount a persistent volume at `ARTIFACTS_DIR`.
- [ ] Build the frontend with the HTTPS `NEXT_PUBLIC_API_URL`.
- [ ] Decide the AI provider. Any hosted/billable provider needs explicit authorization, quota limits and a data-handling review.
- [ ] Configure a backup schedule (`pg_dump`/PITR) and test one restore into a scratch database.
- [ ] Confirm the target release commit is tagged and its archives' SHA-256 recorded.

## 3. Deploy

- [ ] Run `alembic upgrade head` before starting the API; fail the release on error.
- [ ] Confirm `/api/v1/ready` returns 200 **and** perform one authenticated request (readiness now verifies the Alembic revision and critical structures).
- [ ] Confirm `/api/v1/health` (liveness) returns 200 and reports `schema: ok`.
- [ ] Confirm `/api/v1/version` reports the expected version (and commit if `GIT_COMMIT` is set).
- [ ] Verify frontend security headers: CSP, HSTS, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`.

## 4. Post-deploy

- [ ] Run `scripts/e2e_release_gate.mjs` with `JOBPILOT_WEB_URL` / `JOBPILOT_API_URL` pointed at staging; require a fully green run.
- [ ] Confirm `/api/v1/health` reports `rate_limit_backend: redis`.
- [ ] Upload a résumé and confirm encrypted storage on the persistent volume survives an instance restart.
- [ ] Confirm logs contain no SQL echo, passwords, tokens or résumé content.
- [ ] Perform the rollback drill described in `ROLLBACK_AND_RECOVERY_GUIDE.md`.

## 5. Known staging limitations (documented, not silently ignored)

| Limitation | Mitigation |
|---|---|
| No Redis in the local baseline | Provision Redis for staging; verify the health payload reports it |
| OpenAPI/Swagger enabled in all environments | Restrict by network policy or set `docs_url=None` in a future hardening iteration |
| No automated backup job in-repo | Configure provider-level backups/PITR before staging data exists |
| Hosted AI provider in `render.yaml` (`groq`) | Requires explicit authorization and cost controls; local Ollama remains the default |
| Free-tier hosting sleeps | Use a paid always-on plan for staging acceptance |

## 6. Rollback

1. Stop traffic to the new instance.
2. Restore the previous application image/tag.
3. If a migration was applied, follow `DATABASE_MIGRATION_AND_RECOVERY.md`; never downgrade a production database without a tested backup.
4. Re-run readiness and one authenticated smoke call before restoring traffic.
