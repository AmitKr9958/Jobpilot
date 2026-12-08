# RELEASE NOTES — JobPilot Pro v3.1.0

**Release date:** 2026-12-08
**Branch:** `feature/production-hardening`
**Commit:** `85d9c5701ce4eb0476bf5a6ed3e585661fccddb7`
**Extension manifest version:** **3.1.0** (Manifest V3)
**Supported browser:** **Google Chrome only** (verified on Chrome 158.0.8127.108). Microsoft Edge is not a supported target for this release.

---

## Artifacts

| File | Size | SHA-256 |
|---|---|---|
| `releases/ai-jobpilot-pro-v3.1.0-extension-85d9c57.zip` | 369,997 B | `fcb37e6a1bc24adebade301525643d942896e3e8a191886f8d6327a906c91277` |
| `releases/jobpilot-pro-3.1.0-85d9c57-source.zip` | 2,524,805 B | `acd50c29728c5603ec86f280810654b61a1d2bd43f31012ed4fd8f7194001c65` |

The `.sha256` sidecars sit next to each archive. The source archive is `git archive HEAD` at the commit above (620 entries, no `.env`, no `node_modules`, no test evidence).

### Extension manifest (verified)

```json
{
  "manifest_version": 3,
  "version": "3.1.0",
  "permissions": ["storage","tabs","activeTab","scripting","sidePanel","contextMenus","notifications","unlimitedStorage"],
  "host_permissions": ["<all_urls>"],
  "background": { "service_worker": "background.js", "type": "module" },
  "content_scripts": [{ "matches": ["<all_urls>"], "js": ["content.js"], "run_at": "document_end" }]
}
```

Permission rationale: `storage`/`unlimitedStorage` keep local settings and cached profile data; `tabs`/`activeTab` identify the job page the user is on; `scripting` injects autofill only on user action; `sidePanel` hosts the companion UI; `contextMenus` adds explicit user-invoked actions; `notifications` reports background task completion. Host access is broad because users visit arbitrary ATS domains (Greenhouse, Lever, Workday, …) — every action still requires explicit user interaction.

## What this release fixes

This release resolves the release-blocking defects that prevented the previous gate from passing.

### Critical

- **Stale PostgreSQL schema caused every registration and login to fail with HTTP 500.** The isolated E2E database was at Alembic `f4b8d2e6c910` while the code expected `e3f7a9c1b204`; `users.token_version` did not exist. The database is migrated, and the harness now asserts the revision so the drift cannot silently return.
- **The backend could not authenticate to PostgreSQL** because the local `DATABASE_URL` named a role that did not exist. Health had been reporting `database: unavailable` / `readiness: degraded`; it now reports `ok` / `ready`.

### Application

- **`GET /api/v1/users/me/preferences` no longer returns 404** for a brand-new account. It provisions and persists the documented default set on first read, returning 200 with the same row on every subsequent read. Regression-tested on both SQLite and PostgreSQL.
- **Expired sessions now explain themselves.** A JWT that expired while the tab was closed redirects to `/login?reason=expired` instead of a generic sign-in page.
- **`/favicon.ico` 404 removed** by declaring the existing app icon.

### Hardening retained from the previous execution

- Batch job matching uses canonical ID ordering plus a bounded retry to avoid lock-order deadlocks under concurrent page loads.
- The 500 handler returns readable CORS headers for allowed origins without weakening CORS.
- `Record submission` requires **both** a reviewed record **and** a ticked human-confirmation checkbox; the server independently requires `reviewed=true` and `confirm=true`.

## Verification summary

| Gate | Result |
|---|---|
| Backend pytest | 153 passed / 0 failed / 4 skipped |
| PostgreSQL integration pytest | 12 passed / 0 failed |
| PostgreSQL persistence (incl. backend restart) | 45 + 18 checks passed |
| Chrome Playwright E2E | 32 passed / 0 failed |
| Frontend production build + ESLint + TypeScript | PASS |
| Extension build (`tsc && build.mjs`) | PASS |
| npm audit / pip-audit / pip check | 0 vulnerabilities / clean |

Full detail: `reports/PRODUCTION_READINESS.md`, `reports/E2E_ROOT_CAUSE_REPORT.md`, `reports/POSTGRESQL_VERIFICATION.md`, `reports/SECURITY_AUDIT.md`, `reports/PERFORMANCE_REPORT.md`, `reports/FRONTEND_BACKEND_INTEGRATION.md`.

## Installation

### Extension

1. Unzip `ai-jobpilot-pro-v3.1.0-extension-85d9c57.zip` into a directory.
2. Open `chrome://extensions`, enable **Developer mode**.
3. **Load unpacked** → select the unzipped directory (the folder containing `manifest.json`).
4. Open the side panel and sign in with the account created on the web app.

### Full stack (local / staging)

1. Unzip the source archive.
2. Backend: create `backend/.env` from `backend/.env.example`, point `DATABASE_URL` at PostgreSQL 17, set a 32+ character `SECRET_KEY`, then:
   ```powershell
   cd backend
   .\.venv\Scripts\pip install -r requirements.txt
   .\.venv\Scripts\python.exe -m alembic upgrade head
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```
3. Frontend:
   ```powershell
   cd frontend
   npm ci
   $env:NEXT_PUBLIC_API_URL="https://your-api-host"; npm run build; npm start
   ```
   `NEXT_PUBLIC_API_URL` must be HTTPS in any deployed environment; loopback HTTP additionally requires `ALLOW_INSECURE_LOCAL_API=true`.

## Upgrade notes

- **Run `alembic upgrade head` before starting the new backend.** The revision is `e3f7a9c1b204`.
- No breaking API changes. The only contract change is `/users/me/preferences` returning 200 instead of 404 for accounts without stored preferences.
- Existing JWTs remain valid. Changing a password still invalidates all sessions via `token_version`.
- Configure Redis in any multi-worker deployment; otherwise rate limiting is per-process (health reports which mode is active).

## Known limitations

- **Live AI inference was not verified in this release gate** (requires a local Ollama provider; no paid AI service was used). AI-assisted tailoring should be validated by the operator against their own provider.
- **Job search uses `ILIKE` scans** and will need a trigram/full-text index as the registry grows.
- **The dashboard's charting bundle is ~400 KB** and should be lazy-loaded.
- **CSP allows `'unsafe-inline'`** for Next.js styles/scripts.
- The repository contains a **legacy `extension/` scaffold** (v0.1.0) in addition to the released `apps/extension` (v3.1.0); only the latter is shipped. Deleting the scaffold is recommended in a future cleanup.
- No hosted deployment was performed for this release.
