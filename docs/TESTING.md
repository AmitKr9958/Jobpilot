# Testing Guide & Verified Results

Last full run: **2026-12-05** (after all code edits on branch `feature/production-hardening`).

---

## 1. Backend Unit & Security Tests

```powershell
cd D:\jobpilot-pro\backend
.\.venv\Scripts\python.exe -m pytest app/tests -q
```

- **Observed Result:** `122 passed, 4 skipped` (`79.39s`).
- The 4 skipped tests correspond to opt-in live external suites (`test_ai_live.py` + `test_postgres_integration.py` when run without flags).
- Security hardening subset (`app/tests/test_security_hardening.py`): `9 passed` (`46.47s`).

---

## 2. PostgreSQL 17 Integration & Clean Migration Drills

```powershell
cd D:\jobpilot-pro\backend
$env:RUN_POSTGRES_TESTS="1"
# Set DATABASE_URL to local *_test PostgreSQL instance
.\.venv\Scripts\python.exe -m pytest app/tests/test_postgres_integration.py -q
```

- **Observed Result:** `11 passed` (`14.17s`).
- **Alembic `<base>` -> `f4b8d2e6c910 (head)` Drill:**
  - Disposable PostgreSQL DB (`jobpilot_mig_verify`): `POSTGRES_MIGRATION_OK` (`35` tables, `138` indexes, `uq_saved_jobs_user_job` and `applications_user_id_job_id_key` verified; disposable DB dropped cleanly afterward).
  - Fresh SQLite DB: `SQLITE_MIGRATION_OK` (`35` tables, `101` indexes).

---

## 3. Live Ollama & Local Companion Bridge Tests

```powershell
cd D:\jobpilot-pro\backend
$env:RUN_AI_LIVE="1"
$env:AI_TIMEOUT_SECONDS="180"
.\.venv\Scripts\python.exe -m pytest app/tests/test_ai_live.py -v -s
```

- **Observed Result (`qwen2.5:3b`):** `3 passed` (`144.67s`) — provider health (`0.918s`), live chat (`PONG`, `81.4s`), live cover letter (`1283` chars, `62.2s`).
- **Companion Bridge (`127.0.0.1:11435`):** Health `200`, Chrome PNA `OPTIONS` `204` (`Access-Control-Allow-Private-Network: true`), untrusted origin `403`, live `qwen2.5:3b` `PONG` `200` (`71.27s`).

---

## 4. Frontend & Chrome Extension Verification

```powershell
cd D:\jobpilot-pro\frontend
npm.cmd run lint
npm.cmd run build
npm.cmd audit --audit-level=high
```

- **Observed Frontend:** `tsc --noEmit` exit `0`, `next build` (`10` routes with Tailwind v4 PostCSS active), `npm audit` `0` vulnerabilities.

```powershell
cd D:\jobpilot-pro\apps\extension
npm.cmd run build
..\..\node_modules\.bin\tsc.cmd --noEmit
npm.cmd audit --audit-level=high
node tests/unit.mjs
node tests/unit-ai-config.mjs
node tests/unit-job-matching.mjs
node tests/unit-job-discovery.mjs
node tests/unit-saved-search.mjs
node tests/unit-career-assistant.mjs
node tests/unit-company-intel.mjs
node tests/unit-v3-milestone1.mjs
```

- **Observed Extension Unit & Build:** `6` MV3 bundles built, `tsc` `0` errors, `104/104` Node assertions passed across 8 unit suites, `npm audit` `0` vulnerabilities.
- **Observed Chromium Playwright ATS E2E (`apps/extension/dist` via `launchPersistentContext`):**
  - UI pages rendered (`0` console/page errors): `popup.html`, `side_panel.html`, `ai-settings.html`, `dashboard.html`.
  - ATS fixtures autofilled without form submission (`submitted=false` on all 10): `greenhouse.html` (`7/7`), `lever.html` (`3/3`), `workday.html` (`9/9`), `generic.html` (`7/7`), `iframe_app.html` (`2/2`), `vanilla.html` (`5/7`), `vue_form.html` (`1/2`). Known fixture limits: `shadow_dom.html` (`0` scanned), `react_form.html` (`0/5`), `angular_form.html` fixture `<script>` contains uncompiled TypeScript `fb: FormBuilder` syntax.

---

## 5. Full-Stack 21-Step Playwright & Browser Agent Verification

- **Playwright Full Journey (`http://127.0.0.1:3000` + `127.0.0.1:8000` + Postgres + Ollama):**
  - Signup -> Overview -> Profile/Skills -> TXT Resume upload & download (`200`) -> live Arbeitnow discovery -> Match (`83%`) -> live Ollama Cover Letter (`1709` chars, `200`) -> Application `Saved` -> `Interview` -> Dashboard real metrics (`total_jobs: 63`, `saved_jobs: 1`, `by_status: {"Interview": 1}`) -> Logout & UI Relogin -> Cross-user isolation (`404` / `404`), **`0` console errors**, **`0` 5xx responses**.
- **Antigravity Browser Agent Live Audit:** Independently exercised `/signup`, `/overview`, `/resume`, `/jobs` (`50` live Arbeitnow records fetched), `/applications`, `/settings`, and `/login` sign-out with zero HTTP `>= 400` responses.
