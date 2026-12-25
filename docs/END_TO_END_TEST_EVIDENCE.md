# JOBPILOT PRO — END-TO-END TEST EVIDENCE

**Snapshot:** 2026-12-25 19:22 IST / 13:52 UTC  
**Working branch:** `remediation/production-final-20261225`  
**Environment:** Windows; backend venv Python 3.14.9; Node 26.13.1; Playwright 1.66.1; installed Google Chrome 159.0.8154.113 for a negative launch probe; Playwright bundled Chromium 1260 for extension evidence; local PostgreSQL 17.12; local Ollama with `qwen2.5:3b`.  
**No real application was submitted. All forms/resumes/candidate profiles used for testing were synthetic fixtures.**

## 1. Results at a glance

| Suite | Command | Result |
|---|---|---|
| Backend collection | `python -m pytest --collect-only -q -p no:warnings` | **557 collected node IDs** |
| Backend default run | `python -m pytest -q -p no:warnings --tb=short` | **536 passed, 23 skipped, 0 failed** |
| Backend JUnit | same run with `--junitxml=backend/tmp/pytest-final.xml` | **559 test cases: 536 passed, 23 skipped, 0 errors/failures** |
| Focused changed-area tests | see §2 | **20 passed, 0 failed** |
| PostgreSQL API integration | `RUN_POSTGRES_TESTS=1 ... test_postgres_integration.py` | **12 passed** |
| PostgreSQL schema readiness | `RUN_POSTGRES_TESTS=1 ... test_schema_readiness.py` | **8 passed** |
| Live local AI | `RUN_AI_LIVE=1 ... test_ai_live.py -q -s` | **3 passed** |
| Frontend typecheck | `npm run typecheck` | **PASS** |
| Frontend lint | `npm run lint` | **PASS, 0 warnings** |
| Frontend production build | `NEXT_PUBLIC_API_URL=... npm run build` | **PASS; 34 static routes** |
| Extension offline units | nine `node tests/unit*.mjs` suites | **110/110 checks PASS** |
| Extension Chromium MV3 functional | `node tests/run-chrome-cdp.mjs` | **19 PASS, 0 FAIL, 1 BLOCKED, 0 SKIPPED, 20 total** |
| Live discovery acceptance | `python scripts/live_discovery_evidence.py ...` | **PASS for one genuine Greenhouse job** |

### Reconciling 557 collected vs 559 JUnit cases

`pytest --collect-only -q` reports 557 test node IDs. The full execution and JUnit include **two additional module-level skip placeholders** for `test_postgres_integration.py` and `test_schema_readiness.py` when their opt-in environment flag is absent. Those two modules are run separately with PostgreSQL below. Thus the final default execution is 536 passed + 23 skipped = 559 reported cases, not a contradiction and not 559 unique collected tests.

The 23 skips include opt-in PostgreSQL/live-provider cases and environment-gated tests. **No skipped test is counted as passed.** Coverage percentage was not measured in this pass; do not quote an inferred coverage number.

## 2. Backend tests executed

### Full suite
- Baseline before edits: **518 passed, 23 skipped, 0 failed** (collection 539 regular node IDs; the two module-level skip placeholders explain the same +2 difference).
- Final after changes: **536 passed, 23 skipped, 0 failed**; +18 newly added tests, still 0 failures.
- Changes covered by new tests:
  - `backend/app/tests/test_saved_search_lifecycle.py` — timestamps on PATCH/DELETE, persistent soft delete, ownership isolation, restore idempotency.
  - `backend/app/tests/test_discovery_canonical.py` — Himalayas pagination/normalisation, invalid-host rejection, expiry exclusion, retry, facade delegation, default source, country mapping, token/title relevance.
  - `backend/app/tests/test_job_search_tokens.py` — whole-token `BI`, required multi-term `Power BI`, company phrase search.
  - `backend/app/tests/test_scheduler_safety.py` — per-user isolation and task failure reporting.
  - `backend/app/tests/test_cost_safety_config.py` — no paid AI default in Render blueprint; local Ollama remains local default.

### Focused changed-area run
Command (from `backend/`):

```powershell
.\.venv\Scripts\python.exe -m pytest -q -p no:warnings `
  app/tests/test_discovery_canonical.py app/tests/test_job_search_tokens.py `
  app/tests/test_saved_search_lifecycle.py app/tests/test_scheduler_safety.py `
  app/tests/test_cost_safety_config.py app/tests/test_saved_search_alert_e2e.py
```

Result: **20 passed** in 5.51 s.

### PostgreSQL 17.12 (disposable local `jobpilot_test` database)

```powershell
$env:ENVIRONMENT='test'
$env:DATABASE_URL='postgresql+psycopg2://jobpilot_test:jobpilot_test@127.0.0.1:5432/jobpilot_test'
$env:RUN_POSTGRES_TESTS='1'
.\.venv\Scripts\python.exe -m pytest -q -p no:warnings app/tests/test_postgres_integration.py
.\.venv\Scripts\python.exe -m pytest -q -p no:warnings app/tests/test_schema_readiness.py
```

- Integration: **12 passed** (auth/profile/jobs/profile persistence flows on real PostgreSQL).
- Schema readiness: **8 passed** after the migration fix (empty DB, missing alembic_version, behind head, at head, missing table, missing column, multiple heads, DB unavailable).
- Before the fix, the schema matrix failed 6/8 cases at setup because `agent_settings.auto_submit_confirmed_at` already existed when migration `h4d5e6f7a8b9` tried to add it. The clean install failure is now fixed and verified from an empty database.
- `alembic heads` is a single head: **`i5e6f7a8b9c0`**.
- No production database, Neon branch, or destructive operation was touched.

### Real local AI (Ollama)

```powershell
$env:RUN_AI_LIVE='1'
.\.venv\Scripts\python.exe -m pytest -q -s -p no:warnings app/tests/test_ai_live.py
```

Result: **3 passed** in 59.84 s:
1. Configured model `qwen2.5:3b` available (health latency reported 0.544 s).
2. Real chat returned `PONG`.
3. Real cover letter generated, **1046 chars**, took 57.7 s.

Hosted paid providers were not called. `render.yaml` now leaves hosted AI off unless explicitly configured.

## 3. Frontend build and lint

Run from `frontend/` after `npm ci --no-audit --no-fund` (lockfile install) with `NEXT_PUBLIC_API_URL=https://jobpilot-pro-api-staging.onrender.com` and `NEXT_TELEMETRY_DISABLED=1`:

| Command | Result |
|---|---|
| `npm run typecheck` | exit 0 |
| `npm run lint` | exit 0, 0 warnings |
| `npm run build` | exit 0; 34 static routes; 92 inline-script CSP hashes across 33 HTML files |

The build is a local build-level proof only. The staging API was unhealthy during this pass, so no hosted functional browser journey is claimed.

## 4. Chrome-compatible MV3 extension evidence

### Offline unit suites

Ran every `apps/extension/tests/unit*.mjs` script:

| Suite | Checks |
|---|---:|
| `unit.mjs` | 9/9 |
| `unit-ai-config.mjs` | 10/10 |
| `unit-career-assistant.mjs` | 21/21 |
| `unit-company-intel.mjs` | 16/16 |
| `unit-job-discovery.mjs` | 17/17 |
| `unit-job-matching.mjs` | 9/9 |
| `unit-saved-search.mjs` | 7/7 |
| `unit-universal-engine.mjs` | 6/6 |
| `unit-v3-milestone1.mjs` | 15/15 |
| **Total** | **110/110** |

### Playwright Chromium functional run

```powershell
cd apps/extension
node tests/run-chrome-cdp.mjs
```

The harness loaded the **built unpacked MV3 extension** in Playwright bundled Chromium via Playwright’s persistent-context extension loading, attached over CDP, and verified the correct extension by its runtime manifest name (`AI JobPilot Pro`) before running assertions. Extension ID in that profile: `gdhdpdnbglgeohcmbdeiegicmallefpj`. This is Chromium evidence, not a claim about branded Google Chrome.

**Result: 19 PASS / 0 FAIL / 1 BLOCKED / 0 SKIPPED / 20 total.**

Confirmed by actual DOM checks:
- Manifest + service worker startup.
- Content script on a synthetic Greenhouse fixture.
- Field detection (fullName, email, phone, location, totalExperience).
- Profile mapping.
- Autofill read back from the DOM: `first_name`, `last_name`, `email`, `phone`, `address` were populated with symmetric fixture values.
- Dynamic fields after DOM mutation, multi-step navigation/state, Shadow DOM scanning/autofill, same-origin iframe and cross-origin boundary notice, ARIA combobox post-write verification, sensitive-field approval/manual-submit safety, safe cancellation, tracker persistence, AI settings persistence, invalid-key handling and backend-unavailable behavior.
- Extended ATS fixture detection/scan for iCIMS, SmartRecruiters, Taleo, Workable, BambooHR, Jobvite, SAP SuccessFactors and Oracle.

The one **BLOCKED** check is screening-answer AI generation/insertion, which requires the explicit opt-in test AI endpoint (`JOBPILOT_AI_TEST_ENABLED=true`); it is not a PASS. Resume input existence PASSes, but actual file selection was not verified. No real application was submitted.

### Actual Google Chrome Developer Mode

Not verified. The runner was pointed at installed Google Chrome 159 with the CLI extension load; the extension was not exposed (`BLOCKED: Could not find the AI JobPilot Pro extension among loaded extensions`, exit 2). CLI flags are not a substitute for Developer Mode. A manual `chrome://extensions` → Developer mode → Load unpacked run using `apps/extension/dist` remains an operator action.

## 5. Live discovery acceptance evidence

Machine-readable artifact: **[docs/evidence/live-discovery-2026-12-25.json](evidence/live-discovery-2026-12-25.json)**.

The probe uses a temp SQLite database and a clearly synthetic candidate (not the developer/production database, not a real applicant):

```powershell
cd D:\jobpilot-pro
backend\.venv\Scripts\python.exe scripts\live_discovery_evidence.py `
  --output docs\evidence\live-discovery-2026-12-25.json
```

Observed result:
- Provider: `greenhouse:mongodb` public API; unavailable list empty.
- Title: **Director, Analytics**
- Company: **MongoDB**
- Location: **Gurugram**; remote: false
- Posted: **2026-12-22**
- Original URL: `https://www.mongodb.com/careers/job/?gh_jid=8466524`
- Direct URL check: **HTTP 200**; final URL `https://www.mongodb.com/careers/jobs/8466524`
- First import: 1 created / 0 existing; repeated import: **0 created / 1 existing** (no duplicate).
- DB after probe: 1 job, 1 match score; source `greenhouse:mongodb`.
- Match: **45.5/100**, recommendation `review`; skills matched `SQL`; missing `aws, azure, google cloud, python`; location compatible (1.0); responsibilities 0.8; career growth 0.2; experience/education/industry/compensation unknown or neutral.
- `/api/v1/jobs/recommended` contained the job; registry search `Director Analytics` + `Gurugram` found it.

**Limits of this proof:** the candidate fixture is synthetic and has no real work history; this is an analytics-leadership role, not a Power BI-titled one. The opt-in Himalayas adapter is implemented and unit-tested, but its public job pages returned Cloudflare 403 to automated Chrome, so that URL was not included in the PASS artifact.

## 6. What was not verified (do not infer PASS)

- Full product journey `register → login → upload/parse resume → live search → match → shortlist → tailored resume → cover letter → screening answers → Chrome ATS autofill → save application → follow-up → dashboard` with persisted checkpoints.
- A fresh resume tailoring/PDF/DOCX/fact-gate acceptance.
- Actual Google Chrome Developer Mode installation and operation.
- Live employer ATS portals; only synthetic HTML fixtures and synthetic account data were used.
- Hosted Render/Vercel/Neon operation; see [DEPLOYMENT_VERIFICATION.md](DEPLOYMENT_VERIFICATION.md).
- GitHub Actions scheduler execution against a live API (missing repository secrets; run `51726206132` failed at verification).
- Backup/restore, rollback, dependency CVE and full secret-history re-audit.
- Coverage measurement. It was not run; no coverage figure is reported.

The authoritative readiness verdict is **NOT READY**.
