# Master Architecture — JobPilot Pro 5.0

**Branch:** `feature/links-and-mcp` · **Stack:** FastAPI · SQLAlchemy/Alembic · Next.js 16 · Chrome MV3 · Node/Playwright · Ollama

---

## 1. System shape

```
Chrome MV3 extension ──HTTP/JWT──► FastAPI backend ──SQLAlchemy──► SQLite (default) / PostgreSQL
        │                              │
        │                              ├─ httpx ─► public job APIs (Arbeitnow, Remotive, Adzuna,
        │                              │           Greenhouse/Lever/Ashby board APIs)
        │                              ├─ httpx ─► Ollama 127.0.0.1:11434 (or opted-in provider)
        │                              └─ httpx ─► browser service 127.0.0.1:8791 ──CDP──► Chrome
        │
        └─ chrome.storage (profile cache, settings, last job)

MCP client (DSH/Claude/Cursor) ──stdio JSON-RPC──► mcp/jobpilot_mcp.py ──HTTP/JWT──► same backend
```

Two independent processes touch a browser: the **extension** (in the user's normal Chrome) and the
**browser service** (Playwright, isolated context, used by the agent/queue). They share no cookies.

## 2. Components

| Layer | Path | Responsibility |
|---|---|---|
| API | `backend/app/api/*_router.py` (25 routers) | auth, users, jobs, applications, resumes, cover letters, screening, interview, automation, agent, assisted, links, analytics, audit, AI config/proxy/usage, notifications, tasks, subscriptions, search history, health |
| Domain | `backend/app/services/` | job sources, dedupe, matching, resume parsing/encryption, AI gateway, agent queue/eligibility/knowledge/screening/submission/worker |
| Data | `backend/app/db/` | 41 model modules, 16 Alembic migrations; additive-only policy |
| Web | `frontend/src/app/` | 30 route files / 32 built pages; AppShell + ui primitives; server-rendered shell, client data |
| Extension | `apps/extension/src/` | 34 lib modules: ATS adapters, form engine, field classifier, tracker, answer library, AI router, job detection |
| Agent browser | `agent/browser-service.mjs` | Playwright HTTP service: `/sessions`, `/analyze`, `/fill`, `/click`, `/submit` (guarded), `/screenshot` |
| MCP | `mcp/jobpilot_mcp.py` | stdio JSON-RPC, 24 tools, stdlib only |
| Ops | `scripts/` | backups, ATS matrix, accuracy harness, release builders |

## 3. Request and data flow

1. **Ingestion:** public APIs → normalise → canonical URL → dedupe → registry row (source + attribution
   retained). No scraping, no LinkedIn.
2. **Matching:** profile/skills/preferences × job → deterministic weighted score with `subscores`
   (skills matched/missing, experience, location, seniority, salary) → stored per `(user, job)`.
3. **Resume:** upload → validate type/size → AES-256-GCM at rest → parse → sections → versioning.
4. **Application:** job → assisted queue (portal classification, blocking state) → browser open →
   field analysis → prepared answers → human review → validated submit → registry + evidence hash.
5. **MCP:** tool call → JWT from token file → existing REST endpoint → JSON content. No direct DB
   access, no submit tool.

## 4. Trust boundaries

| Boundary | Control |
|---|---|
| Browser ↔ backend | JWT (HS256, 30 min), explicit CORS origins, localhost binding |
| Backend ↔ Chrome | local HTTP browser service; no inbound auth (loopback only) |
| Extension ↔ page | content-script isolation; explicit `authorized` for submit; sensitive-field gates |
| MCP ↔ backend | per-request JWT read from a file; stdio only; no public endpoint |
| Backend ↔ AI | user-configured provider; local default; paid providers opt-in only |

## 5. State machines

- **Assisted item:** `ready → paused_human | blocked_human | awaiting_input → prepared → submitted →
  verified` (append-only registry; uncertain outcomes never auto-retried).
- **Agent job:** `pending → matched → filled → validated → ready_to_submit → submitted/unconfirmed →
  verified`; submission branch requires `auto_submit` **and** `auto_submit_confirmed_at`.

## 6. Deployment modes

| Mode | Status |
|---|---|
| Local desktop (SQLite or local Postgres, Ollama) | **supported**, validated |
| Single-host LAN | possible; must keep `127.0.0.1` binding unless a TLS/auth design is added |
| Public cloud | **not supported** — no public MCP, no hosted auth review, no multi-tenant hardening |

## 7. Known architectural constraints

- CPU-only inference: model calls are minutes, so AI is asynchronous with deterministic fallbacks.
- One browser context per session; concurrent sessions capped (`MAX_SESSIONS=3`).
- Extension `host_permissions: <all_urls>` is required for arbitrary career pages.
- No OCR for scanned resumes (deliberate: never invent text).
- SQLite is the default local store; PostgreSQL is supported and used for the live test DB.

## 8. Where to change what

| Change | Touch |
|---|---|
| New API surface | `backend/app/api/*_router.py` + `schemas/` + migration if data changes |
| New job source | `backend/app/services/job_sources.py` + `supported_sources()` |
| New ATS adapter | `apps/extension/src/lib/ats-adapters.ts` (+ browser-service ATS rules if agent-side) |
| New MCP tool | `mcp/jobpilot_mcp.py` `TOOLS` + `HANDLERS` + shape test |
| New page | `frontend/src/app/<route>/page.tsx` + nav entry in `app-shell.tsx` |
