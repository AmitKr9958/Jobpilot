# NEXT EXECUTION CHECKPOINT — Staging (Phase 4)

**Status:** Phases 1–4 complete. **Verdict D — DEPLOYMENT NOT AUTHORIZED.**
**Nothing deployed, created, migrated, pushed or mutated.** No production resource touched.
**Release:** 3.1.1, tag `v3.1.1`, commit `5460cc0…`, source `2adbd581…c90fe`.

---

## 1. Completed

| Phase | Result |
|---|---|
| 1 — Discover cloud infrastructure | Render host unresponsive; Neon inaccessible; Vercel target ambiguous; no credentials/CLIs |
| 2 — Release & configuration audit | Tag/archive verified; Dockerfile, auto-migration, health/readiness/version, CORS, frontend build contract audited; blueprint/service mismatch found; commit not pushed |
| 3 — Infrastructure readiness | Checklist produced; persistent disk missing; isolated DB plan defined; staging secrets named (no values) |
| 4 — Deployment approval gate | Plan + 7 explicit approval gates produced; no gate executed |

## 2. Evidence

| Evidence | Location / value |
|---|---|
| Render health/ready/version probes | timeout, HTTP 000, 0 bytes / 45 s (all paths) |
| Render DNS | resolves to Cloudflare `216.24.57.16/18` — hostname alive, app not serving |
| Blueprint service | `backend-api` (free, no disk) vs existing `jobpilot-pro-api-staging` |
| Remote state | no pushed tags; only `origin/feature/production-hardening` @ `ac9014f` |
| Frontend probe | `jobpilot-pro.vercel.app` HTTP 200, title "JobPilot Pro", references `safeintel` |
| Reports | `reports/staging/01…10`, this checkpoint |
| Release hashes | re-verified unchanged |

## 3. Required user approvals (exact)

1. Render target: existing `srv-dc9ea4rm8hqs7394h6gg` vs new service.
2. Neon staging target (project/branch names only — never credentials in chat).
3. Frontend host you control (not `jobpilot-pro.vercel.app` unless you confirm ownership).
4. Permission to push `remediation/v3.1.1` + tag `v3.1.1`.
5. Permission to set Render secrets and add a 1 GB disk at `/app/data/artifacts` (≈ $7–8/month).
6. Permission for the container's automatic `alembic upgrade head` on the staging DB.
7. AI: disabled, or a specific authorized provider with budget.

## 4. Execution order once approved

```powershell
# 1. Push release (ONLY after approval)
git push origin remediation/v3.1.1
git push origin v3.1.1

# 2. Create isolated Neon staging branch (provider console/API), then verify isolation before first boot
#    SELECT current_database(), current_user; SELECT count(*) FROM information_schema.tables WHERE table_schema='public';

# 3. Configure Render env (names only) + disk, then deploy commit 5460cc0

# 4. Verify hosted with real HTTP
curl.exe -s https://<staging-host>/api/v1/version
curl.exe -s https://<staging-host>/api/v1/health
curl.exe -s -o NUL -w "%{http_code}" https://<staging-host>/api/v1/ready

# 5. Deploy frontend with NEXT_PUBLIC_API_URL=https://<staging-host>

# 6. Two hosted Chrome E2E runs
$env:JOBPILOT_WEB_URL="https://<frontend>"; $env:JOBPILOT_API_URL="https://<staging-host>"
node scripts\e2e_release_gate.mjs   # run twice, fully green
```

## 5. Rollback (if deployment is later approved)

Render rollback to previous deploy or suspend; Neon staging branch restore/delete; frontend promote previous or delete project; rotate staging secrets. Production is never in scope.

## 6. Gotchas

- **The container migrates on boot** (`alembic upgrade head && uvicorn`). Verify the staging DB before the first deploy; a wrong `DATABASE_URL` would migrate the wrong database.
- **The image sets `ENVIRONMENT=production`**; the platform env must explicitly override to `staging`.
- **No disk in `render.yaml`** — résumés vanish on restart until one is added.
- **Free tier sleeps**; acceptance runs need an always-on instance.
- **`--load-extension` is unsupported by stable Chrome**; extension checks use CDP `Extensions.loadUnpacked`.
- **Unpacked extension IDs are path-derived**, so they differ between extraction directories.

## 7. Next command

```powershell
git -C C:\Users\amitk\jobpilot-pro show v3.1.1 --stat --oneline | Select-Object -First 5
```
— then wait for explicit approval before any cloud action.
