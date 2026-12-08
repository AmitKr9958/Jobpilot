# NEXT EXECUTION CHECKPOINT — JobPilot Pro

**State at checkpoint:** release gate green, artifacts built, work committed, nothing in flight.
**Branch / commit:** `feature/production-hardening` @ `85d9c5701ce4eb0476bf5a6ed3e585661fccddb7`
**Checkpoint written:** 2026-12-08

---

## 1. Resume-here summary

The previous execution stopped mid-recovery with a red release gate. This execution found the real causes, fixed them, and closed the gate:

- The E2E database was **3 Alembic revisions behind** (`users.token_version` missing → register/login 500). Migrated to `e3f7a9c1b204`.
- The backend's local `DATABASE_URL` named a **nonexistent PostgreSQL role**, so it ran degraded. Corrected.
- Two product defects found *by* the new gate were fixed: `/users/me/preferences` returning 404 for every new account, and expired sessions losing their `reason=expired` redirect. Also removed the `/favicon.ico` 404.
- Built the missing automation: a **Chrome-only Playwright release gate (32 checks)** and a **PostgreSQL 17 persistence harness (63 checks incl. a real backend restart)**, plus integration and performance audits.
- Produced the nine required reports, the release artifacts and their SHA-256, and committed the verified tree.

Nothing was left half-applied: every changed file is committed, every service is in a known state, and every documented number comes from a run whose log is on disk.

## 2. Verified state (do not re-derive)

| Fact | Value |
|---|---|
| Branch / commit | `feature/production-hardening` @ `85d9c57` |
| Working tree | only 4 pre-existing untracked `scripts/qa_*`/`route_diff.py` files from the previous execution; `tmp/` is now git-ignored |
| Backend pytest | **153 passed, 4 skipped, 0 failed** (`tmp/logs/pytest_run2.log`, exit 0) |
| PostgreSQL pytest (`jobpilot_ci`) | **12 passed, 0 failed** (`tmp/logs/pytest_pg_final.log`, exit 0) |
| PostgreSQL persistence harness | **45 seed + 18 post-restart passed** (`tmp/pg_verify/harness_summary.json`) |
| Chrome E2E | **32/32 passed** (`tmp/e2e/2026-12-08T07-59-46-022Z/results.json`) |
| Frontend build / lint / typecheck | PASS (`tmp/logs/frontend_build3.log`, `frontend_lint.log`) |
| Extension build | PASS (`tmp/logs/apps_extension_build.log`; `tsc` exit 0, `build.mjs` exit 0) |
| Dependency audits | npm 0 vulns; pip-audit clean; pip check clean |
| Alembic | head `e3f7a9c1b204`; fresh-DB upgrade reproduces 39 tables |
| Release artifacts | see §5 |

## 3. Live environment at checkpoint

| Component | State | Notes |
|---|---|---|
| PostgreSQL 17.12 | running | service `postgresql-x64-17`; DB `jobpilot_e2e` at head |
| Backend | running on `127.0.0.1:8000` | started with `ENVIRONMENT=development`, `.env` → `jobpilot_e2e`; **`echo=True` in dev, must not be used for perf claims** |
| Frontend | running on `127.0.0.1:3000` | `next start` of the production build with `NEXT_PUBLIC_API_URL=http://127.0.0.1:8000` |
| Temp backend on 8001 | stopped | used only for deployment-like perf measurement |

To stop cleanly:

```powershell
powershell -File scripts\stop_jobpilot.ps1
# or kill only the uvicorn/next processes if the script is unavailable
```

## 4. Exact next actions (in priority order)

1. **Deploy to staging and re-run the gate there.** No hosted deployment was performed. Use the source archive, set `ENVIRONMENT` to a non-dev value, provide explicit `BACKEND_CORS_ORIGINS`, a 32+ char `SECRET_KEY`, resume/OAuth encryption keys, and run `alembic upgrade head` before starting the API. Then re-run `node scripts/e2e_release_gate.mjs` with `JOBPILOT_WEB_URL`/`JOBPILOT_API_URL` pointing at staging.
2. **Configure Redis** in any multi-worker deployment, then confirm `/api/v1/health` reports `rate_limit_backend: "redis"`.
3. **Validate live AI (optional, authorization required).** With a local Ollama model running, set `RUN_AI_LIVE=1` and run `pytest app/tests/test_ai_live.py`. Do **not** use a paid AI API without explicit authorization.
4. **Add a search index** before the job registry grows: `pg_trgm` GIN on `jobs.title`, `jobs.job_description`, `companies.name` (or a `tsvector` full-text index). Re-measure `POST /jobs/search` afterwards.
5. **Lazy-load `recharts`** on the dashboard to remove ~400 KB from the shared chunk.
6. **Delete the legacy `extension/` scaffold** (v0.1.0) so only `apps/extension` (v3.1.0) remains; then remove it from any docs that mention the old path.
7. **Tidy the working tree**: the four untracked `scripts/qa_*` / `route_diff.py` files are leftovers from the previous execution. Decide whether to keep `route_diff.py` (useful for hosted-vs-local route comparison) and delete the rest.

## 5. Release artifacts (already produced)

| File | SHA-256 |
|---|---|
| `releases/jobpilot-pro-3.1.0-85d9c57-source.zip` | `acd50c29728c5603ec86f280810654b61a1d2bd43f31012ed4fd8f7194001c65` |
| `releases/ai-jobpilot-pro-v3.1.0-extension-85d9c57.zip` | `fcb37e6a1bc24adebade301525643d942896e3e8a191886f8d6327a906c91277` |

Regenerate identically with:

```powershell
git archive --format=zip --prefix="jobpilot-pro-85d9c57/" -o releases\jobpilot-pro-3.1.0-85d9c57-source.zip 85d9c57
Compress-Archive -Path apps\extension\dist\* -DestinationPath releases\ai-jobpilot-pro-v3.1.0-extension-85d9c57.zip -Force
```

## 6. Gotchas discovered (save the next session the pain)

- **Do not trust `npm run build`'s exit code through a PowerShell pipeline.** `npm run build | Select-Object` reported exit 1 for a successful build; verify with `cmd /c "npm run build & echo %ERRORLEVEL%"`. The extension's `tsc` and `build.mjs` both exit 0.
- **Local production build needs `ALLOW_INSECURE_LOCAL_API=true`** when `NEXT_PUBLIC_API_URL` is loopback HTTP; otherwise `next.config.js` correctly aborts the build.
- **`@example.test` / `.test` addresses are rejected** by email validation (422). E2E fixtures must use `@example.com`.
- **The PG test module drops every table** — run it only against `jobpilot_ci`, never `jobpilot` or `jobpilot_e2e`.
- **The applications page has an interview `<select>` containing every job title**, so `section:has-text(title)` matches the wrong card. Use the `applicationCard()` helper in `scripts/e2e_release_gate.mjs`.
- **`jobpilot_e2e` must stay at Alembic head**; a schema drift silently breaks registration with a 500.
- **Killing a background job wrapper can kill its child servers.** If the backend disappears after cancelling a job, restart it with `scripts/start_jobpilot.ps1` and re-check `/api/v1/health`.
- **`/health` is not a backend route.** The backend contract is `/api/v1/health` (plus `/api/v1/ready`); `/health` belongs to the optional Ollama companion on port 11435. Do not add an alias.

## 7. How to re-verify from scratch

```powershell
# database
cd backend; .\.venv\Scripts\python.exe -m alembic upgrade head
# backend + frontend
cd ..; powershell -File scripts\start_jobpilot.ps1
# wait for http://127.0.0.1:8000/api/v1/health -> database=ok
# gates
cd backend; .\.venv\Scripts\python.exe -m pytest -q
$env:RUN_POSTGRES_TESTS=1; $env:DATABASE_URL="postgresql+psycopg2://jobpilot_test:jobpilot_test@127.0.0.1:5432/jobpilot_ci"
.\.venv\Scripts\python.exe -m pytest app/tests/test_postgres_integration.py -q
cd ..; powershell -File scripts\run_pg_e2e_harness.ps1
node scripts\e2e_release_gate.mjs
```

Expected: `153 passed / 4 skipped`, `12 passed`, `45 + 18 passed`, `32 passed`. Any deviation is a regression — start with `reports/E2E_ROOT_CAUSE_REPORT.md` §1.
