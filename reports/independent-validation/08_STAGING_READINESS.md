# 08 — STAGING DEPLOYMENT READINESS (DRY RUN ONLY)

**No deployment was performed. No hosted environment was contacted. No secret values are reproduced in this report.**

Method: configuration review (`backend/.env.example`, `frontend/.env.example`, `render.yaml`, `config.py`, `next.config.js`, `main.py`, `encryption.py`), production-guard boot tests, migration dry run, and health/readiness probing.

---

## 1. Required environment — what staging must provide

| Variable | Required value / shape | Verified behaviour |
|---|---|---|
| `ENVIRONMENT` | Any non-dev value (`production`, `staging`) | Deployed-mode guards activate; `CREATE_ALL_ON_START` is refused; encryption validation runs |
| `DATABASE_URL` | PostgreSQL 17, SSL-enabled for a remote host | App connects; **schema compatibility is not checked** (see §4) |
| `SECRET_KEY` | ≥32 chars, random, not the default | Short/default key → startup **aborts** (tested) |
| `BACKEND_CORS_ORIGINS` | Explicit JSON array of the frontend origin(s) | Wildcard → startup **aborts** (tested) |
| `RESUME_ENCRYPTION_KEY` | Dedicated 32+ byte key, ≠ `SECRET_KEY` | Missing → startup **aborts** (tested) |
| `OAUTH_ENCRYPTION_KEY` | Dedicated key, distinct from the résumé key | Missing/distinctness violation → startup **aborts** |
| `RESUME_ENCRYPTION_PREVIOUS_KEYS` / `OAUTH_…` | Optional, for rotation | Supported |
| `REDIS_URL` | Shared Redis for rate limiting and revocation shadow | Optional at boot, but **required for correctness at scale** |
| `SCHEDULER_ENABLED` | `false` unless the scheduler is intended | Default false |
| `SCHEDULER_TOKEN` | Long random value if the scheduler is enabled | Required by task endpoint |
| `ARTIFACTS_DIR` | Path on a **persistent** volume | Default `data/artifacts`; résumés are written here |
| `AI_*` | Provider config | See §5 (hosted provider caution) |
| `NEXT_PUBLIC_API_URL` (frontend build) | HTTPS backend origin, no path suffix | Non-HTTPS non-loopback → build **aborts**; loopback needs `ALLOW_INSECURE_LOCAL_API=true` |
| `ALLOW_INSECURE_LOCAL_API` | **Must not be set** for staging/production | Only intended for local loopback E2E |

## 2. Production fail-closed guards — independently tested

| Scenario | Behaviour | Exit |
|---|---|---|
| `ENVIRONMENT=production` + `SECRET_KEY="short-secret"` | `ValidationError: SECRET_KEY … at least 32 characters` | 1 |
| `ENVIRONMENT=production` + 64-char key + `BACKEND_CORS_ORIGINS="*"` | `RuntimeError: Wildcard CORS is forbidden outside dev/test` | 1 |
| `ENVIRONMENT=production` + explicit CORS, no encryption keys | `EncryptionConfigError: RESUME_ENCRYPTION_KEY is required in deployed environments` | 1 |

The guards work. A misconfigured staging deployment fails at boot rather than silently running insecurely.

## 3. Secrets and frontend build hygiene

| Check | Result |
|---|---|
| Development secrets reused in build | **No** |
| Secrets embedded in frontend JS | **No** — scanned built chunks for key/secret patterns; 0 hits |
| API base embedded | Yes, expected: `NEXT_PUBLIC_API_URL` (one occurrence of `127.0.0.1:8000` in a local build) |
| `.env` committed | **No** (git-ignored); only `.env.example` tracked |
| Release archives contain production secrets | **No** (see `02_RELEASE_ARCHIVE_INTEGRITY.md`) |
| Debug mode in production | Off by design (`echo` only when `ENVIRONMENT=development`); staging must not use `development` |
| Cookies / HTTPS-only | **No cookies are used**; auth is a bearer token in `sessionStorage`, so cookie flags are not applicable. HSTS and CSP are served by the frontend |

## 4. Deployment gaps that must be closed first

| ID | Severity | Gap | Impact on staging |
|---|---|---|---|
| ST-1 | **High** | **Readiness is schema-blind.** `/api/v1/health` and `/api/v1/ready` only run `SELECT 1`. Proven empirically: an empty database returned `readiness=ready` while registration returned HTTP 500. | An orchestrator will route traffic to an instance whose migrations did not run. This is exactly the failure that blocked the previous release. |
| ST-2 | **Medium** | **`.env.example` does not list `RESUME_ENCRYPTION_KEY` / `OAUTH_ENCRYPTION_KEY`**, although deployed mode requires them and aborts without them. | Following the documented setup literally produces a boot failure. Deployers must learn the requirement from code or `render.yaml`. |
| ST-3 | **Medium** | **No database backup job is configured.** Recovery guides exist (`DATABASE_MIGRATION_AND_RECOVERY.md`, `ROLLBACK_AND_RECOVERY_GUIDE.md`, `PRODUCTION_DEPLOYMENT_AND_ROLLBACK_GUIDE.md`), but no scheduled `pg_dump`/PITR configuration is present. | No verified restore point for staging data. |
| ST-4 | **Medium** | **No Redis** in the current environment (`rate_limit_backend: memory`). | Per-process limits; must be addressed before multi-worker staging. |
| ST-5 | **Medium** | **Release not tagged; checksum sidecars uncommitted; source archive lacks 3 of 9 reports.** | An operator cannot tie a deployed artifact to an immutable tag or read the complete release documentation from the archive. |
| ST-6 | Low | **`ARTIFACTS_DIR` defaults to a relative path**; staging must mount a persistent volume or résumés are lost on redeploy. | Data loss on instance replacement. |
| ST-7 | Low | `render.yaml` targets Render's **free plan** and remarks that free services may sleep — not an always-on production SLA. | Cold starts / failed health checks under load. |
| ST-8 | Low | **OpenAPI/Swagger remain enabled** in every environment. | Schema disclosure. |

## 5. Hosted AI caution (staging policy)

`render.yaml` configures `AI_PROVIDER=groq`, `AI_BASE_URL=https://api.groq.com/openai/v1` and a `sync: false` `AI_API_KEY`. That is a **hosted, potentially billable** AI provider — not the local Ollama default.

- This audit made **no** calls to it and had no authorization to do so.
- Before staging with this blueprint, the operator must explicitly authorize the hosted provider, set cost/quota limits, and confirm the data-handling policy for résumé/job content sent to it (`AI_LOG_CONTENT=false` is the default; the proxy host allowlist is `api.groq.com`).

## 6. Migrations and health endpoints

| Item | Status |
|---|---|
| Migrations deployable | **Yes** — fresh empty DB → `alembic upgrade head` → 39 tables, revision `e3f7a9c1b204`, 22.6 s |
| Migration ordering / constraints | Clean; 49 FKs and 12 unique constraints created |
| Pre-start migration step | **Not automated** in the reviewed config; must be run before/at container start (or via a release command). The app never migrates in deployed mode (`CREATE_ALL_ON_START=false` is enforced). |
| `GET /api/v1/health` | 200 with service/db/readiness/rate-limit mode |
| `GET /api/v1/ready` | 200 when DB reachable, 503 when not — **does not detect schema drift** (ST-1) |
| Healthcheck wiring | `render.yaml` uses `healthCheckPath: /api/v1/ready` — correct path, insufficient check |

## 7. Staging deployment checklist

**Before deploy**
- [ ] Create the staging PostgreSQL 17 instance with TLS and restricted network access; record the connection string as a secret.
- [ ] Generate distinct random values for `SECRET_KEY`, `RESUME_ENCRYPTION_KEY`, `OAUTH_ENCRYPTION_KEY`, `SCHEDULER_TOKEN`.
- [ ] Set `ENVIRONMENT=staging` (non-dev) and `BACKEND_CORS_ORIGINS` to the exact staging frontend origin.
- [ ] Provision Redis and set `REDIS_URL` (required for multi-worker).
- [ ] Mount a persistent volume for `ARTIFACTS_DIR`.
- [ ] Do **not** set `ALLOW_INSECURE_LOCAL_API`; build the frontend with an HTTPS `NEXT_PUBLIC_API_URL`.
- [ ] Decide and document the AI provider; obtain explicit authorization for any hosted/billable provider.
- [ ] **Close ST-1**: make readiness compare `alembic_version` to the packaged head and return 503 on mismatch.
- [ ] **Close ST-2**: document the encryption keys in `.env.example` / deployment guide.
- [ ] Define a backup schedule and a tested restore procedure (ST-3).
- [ ] Tag the release commit and publish checksums (ST-5).

**At deploy**
- [ ] Run `alembic upgrade head` before starting the API; fail the release if it errors.
- [ ] Start the API and verify `/api/v1/ready` **and** a real authenticated request (not just health).
- [ ] Verify response headers (CSP/HSTS/nosniff/frame-deny) from the deployed frontend.

**After deploy**
- [ ] Run `scripts/e2e_release_gate.mjs` with `JOBPILOT_WEB_URL` / `JOBPILOT_API_URL` pointed at staging; require 32/32 **after** fixing the S04 flake.
- [ ] Confirm rate limiting reports `redis`.
- [ ] Confirm no development SQL echo in logs and no secrets/PII in logs.
- [ ] Confirm a résumé uploaded through staging is stored encrypted on the persistent volume and survives an instance restart.
- [ ] Restore a backup into a scratch database and verify row counts.

## 8. Staging readiness verdict

**Not ready to promote as-is.** Authentication/secret guards and migration mechanics are solid, but four items must be fixed first: readiness must detect schema drift (ST-1), the encryption keys must be documented (ST-2), backups must be defined (ST-3), and shared Redis must be provisioned for anything beyond a single worker (ST-4). Release provenance must also be tightened (ST-5). With those closed, the stack is a credible staging candidate.
