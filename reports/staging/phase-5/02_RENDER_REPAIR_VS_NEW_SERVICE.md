# 02 — RENDER: REPAIR EXISTING SERVICE vs CREATE A NEW ONE

**Phase 5 decision document. Neither option has been executed.**
Legend: **Verified** / **Assumption** / **Recommendation** / **Blocker** / **Not executed**.

---

## 1. Verified facts

| Fact | Evidence |
|---|---|
| Existing service name/id | `jobpilot-pro-api-staging` / `srv-dc9ea4rm8hqs7394h6gg` (supplied by owner) |
| DNS | resolves → `gcp-us-west1-1.origin.onrender.com` → Cloudflare `216.24.57.16/18` |
| TCP | connects in ~30 ms |
| HTTPS | **no bytes returned**: 45 s and 120 s probes both `HTTP 000`, `size=0` on `/api/v1/health` and `/api/v1/ready` |
| Blueprint service name | `backend-api` — **not** the existing service |
| Blueprint plan | `free` (cannot attach a persistent disk) |
| Blueprint disk | **none** |
| Blueprint AI | `groq` hosted provider configured |
| Local access | no `RENDER_API_KEY`, no `render` CLI |
| Git | release commit/tag **not pushed**; Render `autoDeploy: true` cannot deploy 3.1.1 |

**Conclusion:** this is not a normal cold start. A free-tier spin-up normally returns within ~60 s; 120 s with zero bytes indicates a suspended, crashed, misconfigured, or otherwise unhealthy service. The cause cannot be diagnosed without Render dashboard/API access.

## 2. Option 1 — Repair the existing service

**Required access:** Render dashboard or API key with access to `srv-dc9ea4…`.

**Steps (read-only first):**
1. Open the service → **Events/Logs**: identify suspend/crash/OOM/build failure.
2. Check **Settings**: connected repo/branch, Dockerfile path, health-check path, plan.
3. Check **Environment**: whether `DATABASE_URL` points at a non-existent/production database and whether startup is failing at `alembic upgrade head`.
4. Manually resume/redeploy to confirm the service can start at all.
5. If healthy, confirm it can deploy commit `5460cc0…` (requires an approved push, or a manual deploy of that commit).

**Configuration changes required:**
- plan → **Starter** (for a disk); attach disk **1 GB** at `/app/data/artifacts`;
- `ARTIFACTS_DIR=/app/data/artifacts`, `ENVIRONMENT=staging`, explicit `BACKEND_CORS_ORIGINS`;
- staging `DATABASE_URL`, staging `SECRET_KEY`/`RESUME_ENCRYPTION_KEY`/`OAUTH_ENCRYPTION_KEY`;
- remove/disable the Groq AI configuration;
- keep `/api/v1/ready` as health check; disable auto-deploy if manual control is preferred.

**Cost:** Starter ≈ **$7/month** + 1 GB disk ≈ **$0.25/month** ≈ **$7.25/month**.
**Downtime:** already down; repair may require a restart (minutes).
**Risks:**
- Unknown failure mode may recur; ownership/config is unverified.
- Updating an existing service could conflict with other work using the same URL.
- A wrong `DATABASE_URL` on repair would migrate the wrong database — must verify isolation first.
**Rollback:** Render keeps previous deploys; roll back or suspend. No production resource is touched.
**Approval required:** dashboard/API access + explicit permission to modify this service, its plan, secrets and disk.

**Recommendation:** only choose repair if the URL `jobpilot-pro-api-staging.onrender.com` must be preserved. Diagnose first; do not change configuration blind.

## 3. Option 2 — Create a new staging service from a corrected blueprint

**Prepared (not applied): `deploy/render.staging.yaml`.**

| Field | Value |
|---|---|
| Service name | `jobpilot-pro-api-staging-v311` (unique; cannot collide) |
| Runtime | Docker, `backend/Dockerfile`, context `.` |
| Plan | `starter` (disk-capable) |
| Disk | `jobpilot-artifacts-staging`, 1 GB, mount `/app/data/artifacts` |
| Health check | `/api/v1/ready` |
| Auto-deploy | **false** (manual, approved deploys only) |
| `ENVIRONMENT` | `staging` (overrides the image's `production` default) |
| `ARTIFACTS_DIR` | `/app/data/artifacts` |
| AI | loopback Ollama only, no API key, `AI_LOG_CONTENT=false`, fallback `template` — hosted/paid AI disabled |
| Secrets | `DATABASE_URL`, `BACKEND_CORS_ORIGINS` via `sync: false`; keys via `generateValue` |
| DB guard env | `ALLOW_AUTO_MIGRATIONS=false`, `EXPECTED_DB_HOST`, `EXPECTED_DB_NAME`, `EXPECTED_ALEMBIC_REVISION` |

**Steps:** push branch/tag (approval) → create service from this blueprint → set secrets in dashboard → isolate/verify DB → enable `ALLOW_AUTO_MIGRATIONS` **only after** adopting the guard or verifying manually → deploy `5460cc0…` → verify endpoints → frontend → hosted E2E.

**Cost:** Starter + 1 GB disk ≈ **$7.25/month**; Neon staging separate; frontend separate.
**Downtime:** none (new service); first build/start ≈ 3–6 min.
**Risks:**
- New URL ⇒ frontend `NEXT_PUBLIC_API_URL` and CORS must use it.
- Blueprint must be applied by the owner (no credentials here).
- Two staging services could coexist; explicitly retire the old one or leave it dormant.
**Rollback:** delete the new service (and disk). No production impact.
**Approval required:** permission to create a service, attach paid disk, set secrets, and deploy.

**Recommendation:** **Option 2** is the safer default: clean isolation, explicit staging-only names, disk included, AI disabled, no auto-deploy, and no ambiguity with the dead service. Choose Option 1 only to preserve the existing hostname.

## 4. Cannot be determined without access (Blockers)

| Question | Status |
|---|---|
| Who owns `srv-dc9ea4…`? | **BLOCKED** — no API/dashboard |
| Why does HTTPS return no bytes? | **BLOCKED** — needs Render logs/events |
| Can the current plan attach a disk? | **NO** (free plan) — requires plan change |
| Can the existing service deploy `5460cc0…`? | **BLOCKED** — commit not pushed; config unknown |
| Does the existing service point at production data? | **UNKNOWN** — must be checked before any repair |

## 5. Not executed

No service was repaired, created, renamed, reconfigured, resumed or deployed. No plan, secret or disk was changed.
