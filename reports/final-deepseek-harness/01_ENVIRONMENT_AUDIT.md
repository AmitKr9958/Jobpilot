# 01 - ENVIRONMENT AUDIT

**Phase A.** Local Windows / DeepSeek Harness environment inspection. No cloud resources were touched.

---

## 1. Harness capabilities used

| Capability | Available | Used for |
|---|---|---|
| PowerShell terminal | Yes (Windows PowerShell 5.1.19041) | service control, probes, test orchestration |
| File editing | Yes | implementation, test harnesses, reports |
| Playwright + Google Chrome | Yes (`playwright` 1.65.1; Chrome 158.0.8127.108) | web and extension E2E |
| Raw CDP | Yes (Node 26 global WebSocket) | loading the unpacked MV3 extension, browser-level probes |
| PostgreSQL client/binary | Yes (psql 17.12 via `C:\Program Files\PostgreSQL\17\bin`) | schema/readiness verification |
| Subagents / background jobs | Yes | not required for this phase |
| Cloud APIs (Render/Neon/Vercel) | **No credentials** | out of scope; staging remains blocked |

## 2. Host and runtimes

| Item | Observed |
|---|---|
| OS | Microsoft Windows NT 10.0.19045 (Windows 10) |
| Shell | PowerShell 5.1.19041.6456 |
| Node.js | v26.13.1 |
| npm | 11.20.0 |
| Python (project venv) | 3.14.9 |
| Google Chrome | 158.0.8127.108 |
| PostgreSQL | 17.12, service `postgresql-x64-17` running on :5432 |
| Docker | absent (not required) |
| Playwright | 1.65.1 (project `node_modules`) |

## 3. Repository state (inspected, not assumed)

| Item | Value |
|---|---|
| Branch | `remediation/v3.1.1` |
| HEAD at phase start | `017cb3e` (docs only after the release) |
| Release commit / tag | `5460cc0…` / annotated `v3.1.1` |
| Migration head | `e3f7a9c1b204` |
| App version | 3.1.1 |
| Existing services at start | backend :8000, frontend :3000, PostgreSQL :5432 (no duplicates started) |
| Existing extension build | `apps/extension/dist`, MV3 v3.1.0 |

## 4. Services and ports

| Service | Port | Health |
|---|---|---|
| Frontend (Next.js production server) | 3000 | HTTP 200 `/login` |
| Backend (uvicorn/FastAPI) | 8000 | `/health` 200 `db=ok schema=ok`; `/ready` 200 |
| PostgreSQL 17 | 5432 | running |
| Local Ollama (optional) | 11434 | reachable; models include `qwen2.5:3b` |
| Mock career site (test fixture) | 8099 | served from `tmp/extension-e2e/site` |

## 5. AI provider architecture found

- Backend: provider abstraction with `AI_PROVIDER` (default `ollama`), `AI_BASE_URL`, `AI_MODEL`, allowlists, fallback mode, usage logging, and an authenticated proxy (`/api/v1/ai/*`).
- Extension: independent provider registry (Ollama, custom OpenAI-compatible endpoints), encrypted credential vault in IndexedDB, connection tests, model discovery via the backend gateway, usage summaries.
- No paid provider key exists in this environment; no paid call was made.
- DeepSeek Harness is **not** used as an application AI endpoint.

## 6. Dependencies checked

- `backend/requirements.txt` installed in `backend/.venv` (`pip check` clean).
- `frontend/node_modules` present; production build exists.
- `apps/extension/node_modules` present; `dist` built and rebuilt byte-identically during this phase.

## 7. Initial findings / constraints

1. Real ATS/browser automation: no authorized sandbox; testing uses a **local mock career site** (explicitly allowed by the task).
2. Live third-party job discovery: depends on external providers; not exercised against remote services.
3. Chrome stable no longer honours `--load-extension`; automation uses CDP `Extensions.loadUnpacked`, and the manual instructions use `chrome://extensions` → Load unpacked.
4. Ollama is bound to loopback; it is reachable locally but **must never be exposed** publicly.
5. Cloud staging remains blocked (no credentials, Render unresponsive); excluded from this phase.

## 8. Environment verdict

**PASS** - the environment supports the complete local stack, real Chrome extension loading, and real database/AI integrations. No blocker prevents local validation.
