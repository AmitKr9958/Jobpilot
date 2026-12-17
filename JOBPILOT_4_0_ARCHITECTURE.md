# JobPilot Pro 4.0 — Architecture

**Version:** 4.0.0 · **Date:** 2026-12-16 · **Baseline:** 3.5.0 (`fa3afec`)
**Scope:** an autonomous, local, human-supervised job-application agent built on
the existing JobPilot Pro stack. No cloud component, no paid service.

---

## 1. Design in one page

```
                 ┌──────────────────────────── Windows desktop ────────────────────────────┐
                 │                                                                        │
  Google Sheets  │   ┌──────────────┐        HTTPS (OAuth2)      ┌───────────────────┐   │
  (queue + report)◄──►│  FastAPI     │◄───────────────────────────►│ Google Sheets API │   │
                 │   │  backend     │                             └───────────────────┘   │
                 │   │  :8000       │                                                     │
                 │   │              │   SQLAlchemy/Alembic                                │
                 │   │  agent API   │──────────────► SQLite/PostgreSQL (authoritative)    │
                 │   │  worker ctrl │                                                     │
                 │   └──────┬───────┘                                                     │
                 │          │ HTTP 127.0.0.1:8791 (JSON)                                  │
                 │   ┌──────▼────────┐        ┌──────────────────┐                       │
                 │   │ browser       │───────►│ Google Chrome 158│──── https ──► company │
                 │   │ service (Node)│ CDP    │ (isolated ctx)   │      career sites      │
                 │   │ Playwright    │        └──────────────────┘                       │
                 │   └──────▲────────┘                                                    │
                 │          │                                                             │
                 │   ┌──────┴────────┐   Ollama 127.0.0.1:11434 (local LLM, optional)      │
                 │   │ agent worker  │───────► deterministic first, AI phrasing second     │
                 │   │ (Python loop) │                                                        │
                 │   └───────────────┘                                                    │
                 │   ┌───────────────┐                                                    │
                 │   │ Next.js UI    │  /agent dashboard (status, queue, inbox, knowledge) │
                 │   └───────────────┘                                                    │
                 └────────────────────────────────────────────────────────────────────────┘
```

**Why this split.** The existing Playwright automation is Node-based (the repo's
browser tests already are), while the authoritative data model, AI-provider
configuration and API are Python/FastAPI. The browser service is therefore a
small local HTTP process; the Python worker owns policy, persistence and
validation. Either half can crash without corrupting the other, and the Python
side is fully testable with a fake browser.

---

## 2. Component inventory

| Component | Path | Responsibility |
|---|---|---|
| Agent API | `backend/app/api/agent_router.py` (24 routes under `/api/v1/agent`) | dashboard control plane; auth-scoped per user |
| Façade | `backend/app/services/agent/service.py` | status, settings, DTOs, worker process control |
| Queue | `backend/app/services/agent/queue.py` | Sheets→local mirror, canonical-URL dedupe, atomic claim, stats, retry/skip |
| Eligibility | `backend/app/services/agent/eligibility.py` | explainable 0–100 score + hard eligibility gate |
| Knowledge | `backend/app/services/agent/knowledge.py` | provenance-tracked facts; only VERIFIED/USER_APPROVED are usable |
| Screening | `backend/app/services/agent/screening.py` | question classification, deterministic answers, AI phrasing, validation |
| Browser client | `backend/app/services/agent/browser_client.py` | typed HTTP client for the Node service (injectable for tests) |
| Submission policy | `backend/app/services/agent/submission.py` | pre-submit validation, duplicate prevention, daily limit, evidence, activity |
| Worker state machine | `backend/app/services/agent/worker.py` | one job at a time; recovery; pause/stop; confirmation handling |
| Sheets | `backend/app/services/agent/sheets.py` | OAuth2 + Sheets REST via httpx; mock mode for tests |
| AI wrapper | `backend/app/services/agent/aiclient.py` | local Ollama call only; deterministic fallback |
| Worker entrypoint | `backend/_agent_worker.py` | detached loop, heartbeat, browser-service bootstrap |
| Browser service | `agent/browser-service.mjs` | Playwright session API (`/health`, `/sessions`, `/fill`, `/click`, `/submit`) |
| Mock ATS | `agent/mock-ats-server.mjs` + `agent/mock-ats/*.html` | controlled local career sites for tests |
| Dashboard | `frontend/src/app/agent/page.tsx` | status, controls, queue, inbox, knowledge, activity |
| Ops scripts | `Start-JobPilot.ps1` … `Uninstall-JobPilotTask.ps1` | start/stop/restart/status + Task Scheduler |

---

## 3. Data model (12 additive tables, migration `f2b3c4d5e6f7`)

| Table | Purpose |
|---|---|
| `agent_settings` | per-user policy: auto_submit, pause/emergency, limits, model, Sheets id/tab |
| `agent_jobs` | local authoritative queue; `UNIQUE(user_id, dedupe_key)` prevents duplicates |
| `agent_applications` | one execution record per job: status, ATS, snapshot, validation, confirmation, evidence |
| `agent_attempts` | append-only audit of every open/analyze/fill/submit/confirm action |
| `agent_questions` | normalized form questions (type, options, required, category) |
| `agent_answers` | answer + status + source facts + model/confidence + user approval |
| `agent_missing_info` | inbox of questions that could not be answered from approved facts |
| `agent_knowledge_facts` | `UNIQUE(user_id,category,key)`, provenance + one of six statuses |
| `agent_sessions` | browser session state for crash recovery (no cookies/tokens stored) |
| `agent_worker_runs` | heartbeat/lease; only one active worker per user |
| `agent_activity` | human-readable event stream for the dashboard |
| `agent_ats_profiles` | adapter metadata + verification status (never claims untested support) |

Existing tables are untouched. The agent deliberately does **not** write into the
old `applications` table unless a registry job exists, because a queued sheet job
may not be in the local job registry; `agent_applications` is the authoritative
record.

---

## 4. Execution flow (one job)

1. **Intake** — Sheets sync mirrors pending rows into `agent_jobs`
   (`dedupe_key` = external Job_ID or SHA-256 of the canonical URL).
2. **Claim** — conditional `UPDATE … WHERE status='pending'` → `processing`
   (exclusive; second worker cannot claim it).
3. **Eligibility** — explainable score; hard blockers (title outside target roles,
   location outside preferences) → `skipped`, nothing is submitted.
4. **Duplicate guard** — same canonical URL already pending/submitted → `duplicate`.
5. **Facts** — `approved_fact_map()` returns only VERIFIED/USER_APPROVED values.
6. **Open** — browser service creates an isolated Chrome context and returns a
   `PageAnalysis` (fields, ATS guess, login/CAPTCHA/multi-step detection).
7. **CAPTCHA/login** → job `awaiting_input` + missing-info row; **never bypassed**.
8. **Questions** — normalized, classified; deterministic answers first; AI may only
   *phrase* approved facts; every generated answer is validated (invented years or
   amounts are rejected) and marked approved or needs-input.
9. **Fill** — values are applied field-by-field with per-field verification;
   résumé is decrypted from the encrypted store into a private temp file, uploaded,
   then deleted. Multi-step forms advance through **Next/Continue** only.
10. **Validate** — required fields, consequential categories (salary, notice,
    work authorization, certifications, legal declarations), duplicate check,
    daily limit, emergency stop. Any blocker → `awaiting_input`, nothing submitted.
11. **Submit** — only when `auto_submit` is on, the run is not paused/stopped and
    validation passed. The browser service requires `authorized:true`.
12. **Confirm** — success requires independent evidence (confirmation URL/text or
    reference). Otherwise `unconfirmed` and **never auto-retried**.
13. **Record** — attempt rows, activity, sheet update, evidence file.
14. **Next** — loop polls; one application at a time.

---

## 5. Safety model

- **No CAPTCHA/MFA/anti-bot bypass.** Detection stops the job and asks the human.
- **No legal declarations without an explicit user-approved answer.**
- **No fabricated facts**: only approved facts can back an approved answer; the
  AI cannot introduce new facts and its output is validated against them.
- **Duplicate prevention**: canonical URL at queue level and application level;
  resubmission is refused when a prior submission exists.
- **Timeout safety**: a submit that may have happened is marked `unconfirmed` and
  never automatically retried.
- **Emergency stop**: flag checked before every submission; `Stop-JobPilot.ps1
  -Emergency` sets it.
- **Untrusted web pages**: the browser service only reads DOM/form data; it does
  not execute page-provided code and never follows instructions found on the page.
- **Credentials**: OAuth tokens in the existing AES-256-GCM envelope; no keys in
  logs/responses/git; secrets redacted in error text.

---

## 6. Constraints and non-claims

- Runs only while the Windows machine is on, awake and online. **Not** cloud
  availability.
- ATS adapters were verified against **local synthetic fixtures only**. No real
  employer site is claimed as supported.
- Google Sheets requires a one-time OAuth client setup (documented separately).
- Real automatic submission to a live employer site is **not** exercised in this
  release; the controlled submission tests use local mock sites. Enabling it for
  real is a user decision after reading the operations guide.
