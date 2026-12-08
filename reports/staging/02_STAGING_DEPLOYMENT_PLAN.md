# 02 — STAGING DEPLOYMENT PLAN (AWAITING APPROVAL)

**Status:** plan only — **nothing has been deployed, created, migrated, pushed or changed.**
**Release:** JobPilot Pro 3.1.1 — tag `v3.1.1` — commit `5460cc08200a9a14c306d8454f238c5f48ec3d6b`
**Source archive:** `releases/jobpilot-pro-3.1.1-source.zip` — SHA-256 `2adbd581a5621a8854ef76ed018d46988878738dd43abfcf81c30b2eb60c90fe`
**Extension (unchanged):** `releases/ai-jobpilot-pro-v3.1.0-extension.zip` — SHA-256 `a0930f78bd9d483a14870a7c1d9a0ef7ca869c5adbd64760c60ed914ef1da66f`

---

## 1. Target Render service (decision required)

The blueprint and the existing service disagree, so a choice is required **before** any mutation.

| Option | What happens | Pros / cons |
|---|---|---|
| **A. Existing service** `jobpilot-pro-api-staging` (`srv-dc9ea4rm8hqs7394h6gg`) | Configure env + add a persistent disk through the dashboard/API, then deploy the release commit | Reuses the known URL; must first diagnose why it returns 0 bytes |
| **B. New staging service** from `render.yaml` | Blueprint creates `backend-api` (free plan, no disk) | Clean slate, but **new URL**, **no disk**, and the blueprint must be amended (disk + paid plan) |

**Recommendation:** **Option A**, with `render.yaml` treated as documentation only (not applied), because it avoids creating a differently named service and keeps the known staging URL. If Option A cannot be recovered, Option B requires a blueprint amendment and a new URL before frontend configuration.

## 2. Target Git commit and how it reaches Render

| Item | Value |
|---|---|
| Commit | `5460cc08200a9a14c306d8454f238c5f48ec3d6b` |
| Tag | annotated `v3.1.1` |
| Remote state | commit/tag **not pushed**; `origin/feature/production-hardening` is at `ac9014f` |
| Render auto-deploy | `true` on the connected branch |

**Deployment therefore requires an approved push** of `remediation/v3.1.1` and tag `v3.1.1` (or a Render deploy of the same commit via dashboard). No push has been made.

## 3. Target database (Neon)

| Requirement | Plan |
|---|---|
| Provider / version | Neon PostgreSQL 17 |
| Target | **new isolated staging database/branch** — never the production database |
| Data | **empty**; schema created by `alembic upgrade head`; no production rows copied |
| Credentials | a staging-only role with a fresh password, stored only in Render's secret settings |
| Isolation proof | before migration: `SELECT current_database(), current_user` and confirm zero application tables; confirm the production project/branch is **not** referenced |
| Backup | enable provider backups/PITR on the staging branch before any data exists |

Creating the Neon branch is an infrastructure mutation and requires approval + Neon access (currently unavailable).

## 4. Environment variables (names only — no values are shown or stored here)

**Backend (Render):**
`ENVIRONMENT=staging`, `DATABASE_URL`, `SECRET_KEY`, `RESUME_ENCRYPTION_KEY`, `OAUTH_ENCRYPTION_KEY`,
`BACKEND_CORS_ORIGINS`, `REDIS_URL` (optional; absent = per-process limits), `SCHEDULER_ENABLED=false`,
`SCHEDULER_TOKEN` (only if enabled), `ARTIFACTS_DIR=/app/data/artifacts`, `GIT_COMMIT`,
`AI_PROVIDER` (leave unset/`ollama`-unreachable for staging; **do not** configure a paid provider without approval),
`AI_LOG_CONTENT=false`.

**Frontend (build-time):** `NEXT_PUBLIC_API_URL=https://<staging-backend-host>` (HTTPS only; no `/api/v1` suffix).

Rules: staging secrets must be newly generated, distinct from production, and never printed. Production encryption keys must **not** be regenerated or reused.

## 5. Persistent disk (mandatory staging requirement)

| Item | Plan |
|---|---|
| Mount path | `/app/data/artifacts` |
| Size | 1 GB (sufficient for staging résumés) |
| Ownership | container runs as `appuser`; disk must be writable by it (verify after mount; `chown` in image or Render disk ownership) |
| Verification | upload → restart backend → download; delete → confirm removal; confirm encryption at rest (`*.enc`); confirm user isolation (other user → 404) |

`render.yaml` currently defines **no disk**; adding one requires a paid instance type.

## 6. Build, start and migration commands

| Step | Command |
|---|---|
| Build | Render Docker build using `backend/Dockerfile` (context = repository root) |
| Start | Image CMD: `alembic -c /app/alembic.ini upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT` |
| Migration | Performed automatically by the start command; it is **irreversible-ish** against the staging DB and therefore gated on approval |
| Frontend build | `npm ci && NEXT_PUBLIC_API_URL=https://<staging-api> npm run build` on the hosting provider |

Note: the container image sets `ENV ENVIRONMENT=production`; Render's `ENVIRONMENT=staging` must override it. This will be verified from `/api/v1/version`/behaviour, not assumed.

## 7. Verification plan after deployment (actual HTTP, not dashboard state)

1. `/api/v1/health` → 200, `version=3.1.1`, `schema=ok`, `readiness=ready`.
2. `/api/v1/ready` → 200; then, in an isolated test DB, empty/stale schema → **503**.
3. `/api/v1/version` → 3.1.1 and the deployed commit (if `GIT_COMMIT` set).
4. Alembic revision equals `e3f7a9c1b204`.
5. Register/login, CORS from the staging frontend origin only, security headers over HTTPS.
6. Persistent-storage cycle and resume encryption/decryption.
7. Two complete hosted Chrome E2E runs (25-step journey) + expired-session check.
8. Hosted AI stays **BLOCKED/disabled**; third-party discovery only if authorized.

## 8. Rollback procedure

| Layer | Rollback |
|---|---|
| Backend | Render → roll back to the previous deploy (or suspend the service); no production impact |
| Database | Staging DB/branch is disposable: restore from the pre-deploy backup or delete and recreate; never touch production |
| Frontend | Promote the previous deployment or delete the staging project |
| Secrets | Rotate staging secrets; production secrets untouched |
| Git | No force-push; revert commit on the staging branch if needed |

## 9. Expected downtime and cost

| Item | Estimate |
|---|---|
| Downtime | **None for production** (not touched). New staging service: one-time build/start ~3–6 min; an existing sleeping service may take ~1 min to wake |
| Render | Starter instance **≈ $7/month** + 1 GB disk **≈ $0.25/month** (free plan cannot attach a disk) |
| Neon | Free tier branch **$0** (usage-limited); paid tier only if limits are exceeded |
| Frontend | Vercel Hobby **$0** (or an equivalent static host) |
| AI | **$0** — hosted/paid AI stays disabled unless separately authorized |
| Total | **≈ $7–8/month** (excluding optional paid AI) |

Prices are indicative and must be confirmed on the provider's current pricing page before approval.

## 10. Security implications

- Staging gets fresh secrets; production secrets and the production Neon database are never read or reused.
- HTTPS everywhere; explicit CORS origin; HSTS/CSP from the frontend.
- The service runs as non-root; the persistent disk is limited to résumé artifacts.
- Logs must not contain SQL echo, credentials or résumé contents (`AI_LOG_CONTENT=false`, deployed mode disables SQL echo).
- Rate limiting remains per-process (memory) until Redis is provisioned — a documented staging limitation.
- No real job applications are submitted; all data is dummy.

## 11. Confirmation that production is unaffected

This plan references **no** production service, database, branch, secret or frontend project. The only shared artifact is the source code, deployed as a separate staging service with a separate database and fresh secrets.

## 12. Approval gates — explicit authorization required before each

1. [ ] Push `remediation/v3.1.1` + tag `v3.1.1` to the Git remote.
2. [ ] Create/choose the Neon staging database or branch (may modify cloud resources).
3. [ ] Create or update Render secrets and environment variables.
4. [ ] Add the persistent disk / change the Render plan (cost).
5. [ ] Deploy the backend (triggers `alembic upgrade head` on staging).
6. [ ] Create the legitimate frontend hosting project and deploy.
7. [ ] Authorize (or explicitly keep disabled) any hosted AI provider.

**No gate has been executed.** Reply with which gates are approved, the chosen Render option, the Neon staging target (project/branch name only) and the authorized frontend project; access credentials/CLIs must also be made available to this workstation.
