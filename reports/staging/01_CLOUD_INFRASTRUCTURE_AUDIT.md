# 01 — CLOUD INFRASTRUCTURE AUDIT (READ-ONLY)

**Date:** 2026-12-08
**Scope:** discovery only. **No cloud mutation, no deployment, no push, no secret read or output.**
**Release under test:** 3.1.1, tag `v3.1.1` → commit `5460cc08200a9a14c306d8454f238c5f48ec3d6b`

---

## 1. Local capability and credential inventory

| Item | Result |
|---|---|
| `RENDER_API_KEY` | **absent** |
| `NEON_API_KEY` / `NEON_PROJECT_ID` | **absent** |
| `VERCEL_TOKEN` | **absent** |
| `DATABASE_URL` / `STAGING_DATABASE_URL` in environment | **absent** |
| `render` CLI | not installed |
| `neonctl` / `neon` CLI | not installed |
| `vercel` CLI | not installed |
| `docker` | not installed |
| `git` | installed (`C:\Program Files\Git\cmd\git.exe`) |
| `psql` | not on PATH (local PostgreSQL 17 binaries exist for localhost only) |

**Consequence:** cloud mutations (service updates, secret changes, Neon branch creation, frontend deployment) **cannot be performed from this workstation** until credentials/CLIs are explicitly provided. This is a safe default and matches the instruction not to mutate infrastructure without approval.

## 2. Render staging backend

Reported resource: `jobpilot-pro-api-staging`, service id `srv-dc9ea4rm8hqs7394h6gg`,
`https://jobpilot-pro-api-staging.onrender.com`.

| Probe | Result |
|---|---|
| DNS resolution | resolves via CNAME → `gcp-us-west1-1.origin.onrender.com` → Cloudflare `216.24.57.16/18` |
| TCP connect | succeeds (~22 ms) |
| HTTPS response, 45 s | **HTTP 000 — 0 bytes received, timeout** |
| `GET /api/v1/health` | timeout |
| `GET /api/v1/ready` | timeout |
| `GET /api/v1/version` | timeout |
| `GET /` | timeout |

**Interpretation:** the hostname still exists in DNS, but the service is not serving requests. Plausible causes (cannot be distinguished without the Render API): a sleeping free-tier instance that failed to wake, a suspended service, a crashed container, or an unhealthy deployment. **Its previous deployment and version cannot be confirmed.** It is therefore *not* a verified staging target today.

No Render API call was attempted because no key is present; no dashboard access was used.

## 3. Render blueprint vs. existing service — **material mismatch**

`render.yaml` in the release commit defines:

| Field | Blueprint value |
|---|---|
| Blueprint name | `jobpilot-pro` |
| **Service name** | **`backend-api`** |
| Runtime | Docker (`./backend/Dockerfile`, context `.`) |
| Plan | **`free`** |
| Health check | `/api/v1/ready` |
| Auto-deploy | `true` |
| Persistent disk | **none defined** |

The existing staging service is named **`jobpilot-pro-api-staging`**. Applying `render.yaml` would **create a new service**, not update the existing one, and would **not** provision persistent artifact storage. This must be resolved before any deployment (choose: create a new staging service from the blueprint, or bind the existing service manually without applying the blueprint).

## 4. Backend image / startup behaviour

`backend/Dockerfile` (multi-stage, Python 3.12-slim) relevant points:

- Sets `ENV ENVIRONMENT=production` in the image; the platform's runtime environment variable takes precedence, so staging must set `ENVIRONMENT=staging` explicitly.
- Runs as non-root `appuser`; `/app` is chowned to it.
- **Startup command auto-migrates:**
  `alembic -c /app/alembic.ini upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}`
  This means a deploy **will run migrations automatically** against whatever `DATABASE_URL` is configured. Staging must therefore point at an isolated staging database before the first boot, and the plan must treat this as an irreversible step requiring approval.
- Copies `backend/app` (including `app/db/migrations`) and `alembic.ini`; single worker, 512 MB free-tier note.
- `/app/data/artifacts` is **not** created or mounted in the image. With no Render disk, uploaded résumés would live in ephemeral container storage and disappear on restart/redeploy.

## 5. Frontend hosting

| Resource | Observation |
|---|---|
| `https://jobpilot-pro.vercel.app/` | HTTP **200** |
| Page title | `JobPilot Pro — Intelligence-grade job search` |
| Body contains `safeintel` | **yes** |
| Body contains `JobPilot` | yes |

The page brands itself as JobPilot Pro **and** references `safeintel`, so ownership is ambiguous and cannot be established with the available access. It was previously identified as an unrelated application belonging to `safeintel.net`.

- No Vercel token or CLI is available, so the project list cannot be enumerated.
- **No legitimate frontend hosting target has been identified.**
- Deploying to `jobpilot-pro.vercel.app` would violate the explicit instruction not to use an unrelated frontend deployment.

**Frontend hosting: BLOCKED pending identification of a project the owner controls.**

The release's frontend build contract is clear: `next build` requires `NEXT_PUBLIC_API_URL` to be an absolute **HTTPS** origin, rejects loopback/credentials/query strings, and the CI workflow builds with `https://jobpilot-pro-api-staging.onrender.com` while failing the build if `127.0.0.1:8000`/`localhost:8000` leaks into `.next/static`.

## 6. Neon PostgreSQL

- The local report/configuration set contains **no Neon hostnames, project ids, branch ids, roles or connection strings** (scanned: `render.yaml`, workflows, README, 20 `docs/*.md`, all `reports/**/*.md`; matches redacted in the scan).
- No Neon API key or CLI is available, so the project `jobpilot-pro-production` and any staging branch **cannot be inspected**.
- **No Neon resource was read, created, branched or migrated.**

Staging database status: **UNKNOWN / BLOCKED pending access.** The production Neon database must remain untouched; a separate staging branch (or a separate local/other PostgreSQL 17 instance) is required.

## 7. Git and deployment provenance

| Check | Result |
|---|---|
| Local release commit | `5460cc08200a9a14c306d8454f238c5f48ec3d6b` (`v3.1.1`) |
| Tag pushed to origin? | **no** — `git ls-remote --tags origin` returns no tags |
| Release branch pushed? | **no** — only `origin/feature/production-hardening` exists, at `ac9014f…` (older than the local release) |
| Remote | `https://github.com/AmitKr9958/Job-auto-fill.git` |
| Render `autoDeploy` | `true` (would deploy on push to the connected branch) |

**Is Render deploying the exact release commit?** **Cannot be confirmed, and is almost certainly not.** The release commit is not on any remote branch, no tag is pushed, and the staging service does not answer. A deployment requires an approved push (or an uploaded archive) plus a Render-side deploy — neither has occurred.

## 8. Production isolation

- No production `DATABASE_URL` is present in this environment; no connection to Neon production was made.
- The local release and its artifacts were not modified.
- The plan in `02_STAGING_DEPLOYMENT_PLAN.md` uses a dedicated staging database and staging-only secrets; production identifiers are never referenced.

## 9. Risk register from discovery

| ID | Risk | Severity | Status |
|---|---|---|---|
| I-1 | Render staging service is unresponsive (timeout, zero bytes) | High (staging) | Open — needs dashboard/API access |
| I-2 | `render.yaml` service name ≠ existing staging service; applying it creates a new service | High | Open — decide target before deploy |
| I-3 | No persistent disk defined; résumés are ephemeral | **Staging blocker** | Open |
| I-4 | Container auto-runs `alembic upgrade head` at boot | Medium | Mitigated by isolated staging DB + approval gate |
| I-5 | Image sets `ENVIRONMENT=production` by default | Medium | Mitigated by explicit `ENVIRONMENT=staging` |
| I-6 | No valid frontend hosting target; Vercel ownership ambiguous | **Staging blocker** | Open |
| I-7 | No cloud credentials/CLIs locally | Process blocker | Requires user-supplied access |
| I-8 | Release commit/tag not pushed; remote branch stale | High for hosted validation | Requires approval to push |
| I-9 | Hosted AI provider (`groq`) configured in blueprint | Cost/policy | Requires explicit authorization; keep disabled for staging |
| I-10 | Free plan may sleep; health checks can fail when asleep | Medium | Use always-on instance for staging acceptance |

## 10. Audit conclusion

Discovery completed. The release is verified locally but **cannot be staged yet**: no cloud credentials, the Render service is unresponsive, the blueprint targets a different service and lacks persistent storage, and no legitimate frontend host is available. Every item is captured in the deployment plan with an explicit approval gate.
