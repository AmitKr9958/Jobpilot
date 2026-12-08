# 07 - LOCAL STARTUP AND SHUTDOWN

**Phase G.** Repeatable Windows workflow created/verified this phase.

---

## 1. Exact commands

| Action | Command |
|---|---|
| Start (idempotent) | `powershell -ExecutionPolicy Bypass -File scripts\start_jobpilot.ps1` |
| Start + rebuild frontend | `powershell -ExecutionPolicy Bypass -File scripts\start_jobpilot.ps1 -Build` |
| Health check | `powershell -ExecutionPolicy Bypass -File scripts\check_jobpilot.ps1 -IncludeOptional` |
| Stop backend+frontend | `powershell -ExecutionPolicy Bypass -File scripts\stop_jobpilot.ps1` |
| Stop + mock site | `powershell -ExecutionPolicy Bypass -File scripts\stop_jobpilot.ps1 -IncludeMockSite` |
| Backend only (manual) | `cd backend; .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000` |
| Frontend only (manual) | `cd frontend; npm run start -- --port 3000 --hostname 127.0.0.1` |

## 2. What the start script guarantees

- Verifies the PostgreSQL service is running **before** starting the API.
- Detects a healthy backend/frontend and **does not start duplicates**.
- Refuses to start when the port is occupied by an unhealthy/unrelated process (tells the operator to stop or inspect).
- Waits for the database-backed health endpoint, not just a listening socket.
- Captures logs to `tmp\logs\{backend,frontend}.{out,err}.log` and writes PID files.
- Reports the frontend/backend URLs and the exact extension folder to load.
- Never kills or restarts unrelated applications.

## 3. What the stop script guarantees

- Stops processes recorded in PID files only after verifying their command line belongs to this repository.
- Falls back to the project ports (8000/3000) and again verifies ownership by command line.
- Optionally stops the mock career site on :8099 when its command line matches `http.server 8099`.
- Never terminates unrelated user applications.

## 4. Check script output (executed this phase)

```
[ OK ] PostgreSQL     postgresql-x64-17 running
[ OK ] Backend        v3.1.1 db=ok schema=ok readiness=ready
[ OK ] Frontend       HTTP 200 on port 3000
[ OK ] Extension      MV3 v3.1.0 dist complete
[ OK ] Ollama         reachable (optional)
[ OK ] Mock site      http://127.0.0.1:8099 (test only)
RESULT: HEALTHY        (exit 0)
```

The first version of the script failed to parse under PowerShell 5.1 due to non-ASCII punctuation; it was rewritten ASCII-only. This is recorded as a fixed implementation issue, not a hidden failure.

## 5. First-run setup (after a Windows restart)

```powershell
# 1. Start PostgreSQL service if not running
Get-Service postgresql* | Start-Service

# 2. Start the stack (builds the frontend if needed)
cd C:\Users\amitk\jobpilot-pro
powershell -File scripts\start_jobpilot.ps1 -Build

# 3. Build the extension if dist is missing
cd apps\extension; npm.cmd ci; npm.cmd run build

# 4. Load unpacked in Chrome: chrome://extensions -> Developer mode
#    -> Load unpacked -> C:\Users\amitk\jobpilot-pro\apps\extension\dist
```

## 6. URLs and paths

| Item | Value |
|---|---|
| Frontend | http://127.0.0.1:3000 |
| Backend | http://127.0.0.1:8000 |
| Health / readiness / version | `/api/v1/health`, `/api/v1/ready`, `/api/v1/version` |
| Extension folder to load | `C:\Users\amitk\jobpilot-pro\apps\extension\dist` |
| Logs | `C:\Users\amitk\jobpilot-pro\tmp\logs` |
| Mock career site (tests) | http://127.0.0.1:8099 (start from `tmp\extension-e2e\site`) |

## 7. Documentation

`README_LOCAL_RUN.md` at the repository root covers prerequisites, startup/shutdown, extension loading, test-account creation with synthetic credentials, automated verification commands, log locations, and troubleshooting (ports, schema readiness, extension sync, autofill approval, AI availability, Chrome load-extension policy).

## 8. Verdict

**PASS** - the stack can be started, verified and stopped repeatably on Windows without duplicating services or touching unrelated processes.
