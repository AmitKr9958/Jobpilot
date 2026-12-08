# JobPilot Pro — Local Run Guide (Windows / DeepSeek Harness)

This guide starts the verified local stack (web app + backend + PostgreSQL), builds and loads the
Chrome extension, and runs the automated verification suites. It does **not** deploy anything.

## Prerequisites

| Component | Required | Verified here |
|---|---|---|
| Windows | 10/11 | Windows 10.0.19045 |
| PowerShell | 5.1+ | 5.1.19041 |
| Node.js | 20+ (22 recommended) | v26.13.1 |
| npm | 10+ | 11.20.0 |
| Python | 3.12+ | 3.14.9 (`backend\.venv`) |
| PostgreSQL | 17 running locally | 17.12 service `postgresql-x64-17` |
| Google Chrome | stable (only supported browser) | 158.0.8127.108 |
| Docker | not required | absent |

## 1. Start

```powershell
cd C:\Users\amitk\jobpilot-pro
powershell -ExecutionPolicy Bypass -File scripts\start_jobpilot.ps1
# optional clean rebuild of the frontend first:
powershell -ExecutionPolicy Bypass -File scripts\start_jobpilot.ps1 -Build
```

The script is idempotent: it detects healthy running services, avoids duplicate processes, waits for
the database-backed health check, and reports failures. If PostgreSQL is not running it stops with a
clear message.

## 2. Verify

```powershell
powershell -ExecutionPolicy Bypass -File scripts\check_jobpilot.ps1
powershell -ExecutionPolicy Bypass -File scripts\check_jobpilot.ps1 -IncludeOptional   # + Ollama / mock site
```

Exits non-zero when the core stack is unhealthy.

| Endpoint | URL |
|---|---|
| Frontend | http://127.0.0.1:3000 |
| Backend | http://127.0.0.1:8000 |
| Health | http://127.0.0.1:8000/api/v1/health |
| Readiness | http://127.0.0.1:8000/api/v1/ready |
| Version | http://127.0.0.1:8000/api/v1/version |

## 3. Chrome extension

The extension is MV3 and Chrome-only.

```powershell
cd apps\extension
npm.cmd ci        # first time only
npm.cmd run build # produces dist\
```

Then in Google Chrome:

1. Open `chrome://extensions`
2. Enable **Developer mode**
3. Click **Load unpacked**
4. Select `C:\Users\amitk\jobpilot-pro\apps\extension\dist`
5. Open the side panel/popup and confirm version **3.1.0**

The extension talks to `http://localhost:8000`. To connect it to your account: open the extension's
**AI & Privacy Settings** page and save your backend session token (the JWT from login). Sync pulls
jobs, profile and application records from the same backend the web app uses.

## 4. Test accounts (synthetic only)

The automated suites create their own throwaway accounts such as `e2e.<timestamp>@example.com` with
generated passwords; nothing is hardcoded for real users. For manual testing, register through
http://127.0.0.1:3000/signup with any `@example.com` address and a strong password. **Never use real
employer credentials.**

## 5. Automated verification

```powershell
# Web application E2E (Chrome only, 32 checks)
node scripts\e2e_release_gate.mjs

# Chrome extension E2E (loads the real unpacked extension)
# prerequisite: mock career site on :8099
cd tmp\extension-e2e\site
..\..\..\backend\.venv\Scripts\python.exe -m http.server 8099 --bind 127.0.0.1
# then, from the repo root:
$env:E2E_RUN="1"; $env:CDP_PORT="9334"; node scripts\extension_e2e.mjs
```

Backend tests:

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q
```

## 6. Stop

```powershell
powershell -ExecutionPolicy Bypass -File scripts\stop_jobpilot.ps1              # backend + frontend
powershell -ExecutionPolicy Bypass -File scripts\stop_jobpilot.ps1 -IncludeMockSite
```

Only processes owned by this repository (verified by command line) are stopped.

## 7. Logs

| Log | Path |
|---|---|
| Backend stdout/stderr | `tmp\logs\backend.out.log`, `tmp\logs\backend.err.log` |
| Frontend stdout/stderr | `tmp\logs\frontend.out.log`, `tmp\logs\frontend.err.log` |
| Web E2E | `tmp\e2e\<run-id>\results.json` (+ trace/screenshots) |
| Extension E2E | `tmp\extension-e2e\results-run-<n>.json`, `artifacts-<n>\*.png` |
| Mock site | `tmp\extension-e2e\server.log` |

## 8. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| Startup says PostgreSQL not running | Start the `postgresql-x64-17` service, then rerun start. |
| Port 8000/3000 in use but unhealthy | Run `stop_jobpilot.ps1`; it only kills repo-owned processes. |
| Frontend 502/blank | `frontend\.next` missing/stale — rerun with `-Build`. |
| Backend `/ready` returns 503 | Database schema missing/behind — run `cd backend; .\.venv\Scripts\python.exe -m alembic upgrade head` locally. |
| Extension not detecting a page | Only job-like pages are detected; unsupported pages show an honest message. Reload the page after installing the extension. |
| Extension sync fails | Save a fresh backend session token in AI & Privacy Settings; the local backend must run on `localhost:8000`. |
| Autofill skips fields | Low-confidence or sensitive fields require explicit approval in the side panel; this is intentional. |
| AI features show unavailable | No local Ollama model is running; AI is optional and stays disabled rather than falling back to a paid provider. |
| Chrome ignores `--load-extension` | Expected on stable Chrome; load unpacked manually via `chrome://extensions` (automation uses CDP `Extensions.loadUnpacked`). |

## 9. Safety

- Synthetic data only; no real job applications are submitted.
- Final application submission always requires explicit user approval in the extension.
- Never commit `.env`, tokens, or API keys.
- Cloud deployment is out of scope for this guide; the staging audit remains authoritative.
