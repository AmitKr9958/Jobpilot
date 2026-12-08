# 03 — BACKEND STAGING VALIDATION

**Status: NOT EXECUTED — awaiting deployment approval and cloud access.**
No backend was deployed, restarted, migrated or modified in any hosted environment.

---

## 1. Preflight completed (local, read-only)

| Check | Result |
|---|---|
| Release commit / tag | `5460cc0…` / `v3.1.1` — verified |
| Source archive SHA-256 | `2adbd581…c90fe` — matches the published hash |
| Archive tree origin | built with `git archive v3.1.1` |
| Backend image | `backend/Dockerfile` present: multi-stage Python 3.12-slim, non-root `appuser`, port `$PORT` |
| Startup command | `alembic -c /app/alembic.ini upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}` |
| Health/readiness paths | `/api/v1/health` (liveness), `/api/v1/ready` (schema-aware) |
| Version endpoint | `/api/v1/version` reports `settings.VERSION` = 3.1.1 |
| Blueprint health check | `/api/v1/ready` — correct |

## 2. Blockers

1. **No cloud credentials or CLIs** (`RENDER_API_KEY` absent, no `render` CLI).
2. **The staging service does not respond** — TCP connects but HTTPS returns 0 bytes for 45 s on every path.
3. **Service identity mismatch** — `render.yaml` declares `backend-api`; the existing service is `jobpilot-pro-api-staging`.
4. **Release commit is not pushed**, so Render auto-deploy cannot pick it up.
5. **No Neon staging database** exists (unverified/no access).

## 3. Required validation once approved

| Check | Expected | Status |
|---|---|---|
| Deployment succeeds | Render deploy state `live` | NOT EXECUTED |
| Deployed commit | `5460cc0…` (or `/version` commit) | NOT EXECUTED |
| Application version | `3.1.1` | NOT EXECUTED |
| Process starts | no crash loop | NOT EXECUTED |
| PostgreSQL connection | `database=ok` | NOT EXECUTED |
| Alembic revision | `e3f7a9c1b204` | NOT EXECUTED |
| `/api/v1/health` | 200, `schema=ok`, `readiness=ready` | NOT EXECUTED |
| `/api/v1/ready` | 200 | NOT EXECUTED |
| Stale/empty schema | 503 `schema_missing`/`schema_outdated` | NOT EXECUTED (local matrix already proves the code path) |
| Database outage | 503 `database_unavailable` | NOT EXECUTED |
| Secret exposure | none in responses/logs | NOT EXECUTED |
| HTTPS enforcement | valid certificate, no plaintext | NOT EXECUTED |

## 4. Local evidence that the code path is correct (not a hosted test)

The 8-case schema-readiness matrix and 153-test backend suite passed locally against PostgreSQL 17. They demonstrate the container's behaviour, **not** the hosted deployment. No hosted evidence exists yet.
