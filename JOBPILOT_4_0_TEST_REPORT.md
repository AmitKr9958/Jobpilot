# JobPilot Pro 4.0 — Test Report

**Date:** 2026-12-16 · **Environment:** Windows 11 desktop, Python 3.14.9 venv,
Node 26, Google Chrome **158.0.8127.108**, Playwright (bundled Chromium fallback),
Ollama **qwen2.5:3b / qwen3.5:2b** (local), isolated SQLite databases.
**Zero cost / safety:** no paid API, no external AI credit, no cloud deployment,
**no real job application was submitted**, no real email sent.

---

## 1. Baseline vs final

| Suite | Baseline (3.5.0 `fa3afec`) | Final (4.0.0) |
|---|---|---|
| Backend pytest | 320 passed, 6 skipped | **442 passed, 7 skipped** (twice, identical) |
| TypeScript | 0 | **0** |
| ESLint (`--max-warnings=0`) | 0 | **0** |
| Next.js production build | 25 pages / 72 CSP hashes | **26 pages / 74 CSP hashes** |
| Chrome UI regression (3.5.0 suite) | 22/22 | **22/22** |
| Résumé review UI | 11/11 | **11/11** |
| Chrome MV3 extension | 19 pass / 1 blocked / 20 | **19 pass / 1 blocked / 20** (unchanged source) |
| Alembic migration (disposable PostgreSQL) | head `e1a2b3c4d5e6` | head **`f2b3c4d5e6f7`**, 53 tables |
| Agent browser service (new) | — | **42/42** |
| Autonomous agent E2E (new) | — | **41/41** |
| Agent dashboard UI (new) | — | **27/27** |

Commands:

```powershell
cd backend; .\.venv\Scripts\python.exe -m pytest app/tests -q -p no:cacheprovider   # twice
cd frontend; npx tsc --noEmit; npx eslint src --max-warnings=0; npm run build
node agent\tests\browser-service.test.mjs
backend\.venv\Scripts\python.exe scripts\agent_e2e_4_0.py
node scripts\browser_agent_dashboard_4_0.mjs
node scripts\browser_e2e_3_5_0.mjs
node scripts\browser_resume_review_350.mjs
```

Evidence: `tmp/pytest_4_0_run1.txt`, `tmp/pytest_4_0_run2.txt`,
`tmp/agent_browser_test_run1.txt`, `tmp/agent_e2e_run6.txt`,
`tmp/agent_dashboard_test2.txt`, `tmp/regression_browser_4_0.txt`,
`tmp/regression_resume_4_0.txt`, `tmp/agent-browser/results.json`,
`tmp/agent-e2e-4.0-results.json`, `tmp/agent-dashboard-4.0/results.json`.

---

## 2. New automated tests (backend)

| File | Checks | Covers |
|---|---|---|
| `test_agent_knowledge.py` | 21 | seeding, provenance, statuses, conflicts, expiry, approval precedence, per-user isolation |
| `test_agent_screening.py` | 25 | 17-category classification, experience from dates, PL-300 truthfulness, salary/notice/authorization, select options, invented-value rejection, legal declarations, AI path + hallucination rejection, character limits |
| `test_agent_sheets.py` | 32 | signed OAuth state, token encryption, headers, row mapping, pending filter, idempotent updates, retries/backoff, 401 refresh, bounded errors, isolation |
| `test_agent_orchestrator.py` | 19 | dedupe/claim, eligibility, validation policy, submit-once, auto-submit off, CAPTCHA block, missing fact block, duplicate guard, stale recovery, emergency stop, browser-down backoff, API surface |

All 7 skips are pre-existing opt-in groups (live provider / PostgreSQL / Ollama /
Chromium). No assertion was deleted or weakened; two 3.5.0 tests that asserted
fabricated preference defaults were updated to assert the honest empty default and
a real round-trip.

---

## 3. Controlled browser tests (mock ATS)

`node agent/tests/browser-service.test.mjs` → **42/42 PASS**

| Area | Result |
|---|---|
| Health + Chrome detection | PASS |
| Single-page form: analysis, labels, required flags, upload detection | PASS |
| Fill text/email/tel/textarea/file, per-field verification | PASS |
| Authorized submit → confirmation text + reference `APP-2026-0001` + evidence file | PASS |
| Unauthorized submit refused | PASS |
| Multi-step: submit refused until complete; Next/Continue only; submit at step 3 → `APP-2026-0042` | PASS |
| Dynamic form: fields added after load, select/radio/checkbox | PASS |
| CAPTCHA detected and never solved/submitted | PASS |
| Login wall detected and refused | PASS |
| Validation-error page: click without false confirmation | PASS |
| Duplicate-application notice surfaces existing reference `APP-2025-0999` | PASS |
| Network failure on submit: no false confirmation | PASS |
| ATS detection: Workday / Greenhouse / Lever (fixture markers) | PASS |
| Unknown session → 404 JSON; `file://` refused; click refuses submit-like controls | PASS |

## 4. Full-stack autonomous E2E

`scripts/agent_e2e_4_0.py` → **41/41 PASS**. Real backend + real worker + real
Chrome + mock ATS + mock Google Sheets:

1. Register, profile, 3 jobs, skills, certification, résumé upload.
2. Knowledge seed → 45 facts, **29 approved**, all with provenance.
3. Approve consequential facts (expected salary, notice, authorization,
   availability, Power BI/DAX/SQL years) via the knowledge API.
4. Sheets link + OAuth (mock) + sync → 2 queued jobs.
5. Run 1 → eligible job **submitted**, confirmed reference `APP-2026-0001`, ATS
   recorded, attempts open/fill/submit, answers persisted, evidence downloadable,
   mock ATS received **exactly one** submission, sheet updated with status and
   reference.
6. Run 2 → CAPTCHA job **awaiting_input**, inbox populated, **no submission**.
7. Resolve inbox → approved answer + fact stored.
8. Duplicate queue entry → `duplicate`, still exactly one submission.
9. Emergency stop → `run-once` processes 0; resume clears it.
10. Settings round-trip, activity log (`submitted`, `human_required`,
    `duplicate_skipped`), knowledge create via API.

## 5. Agent dashboard (real Chrome, production build) → 27/27 PASS

Navigation entry; every section renders; honest empty states (no fabricated data);
Start worker → live heartbeat via API; Pause; Resume; Run-once on an empty queue;
Emergency stop persisted; no horizontal overflow at 390 px; no uncaught console
errors. Screenshots: `tmp/agent-dashboard-4.0/agent-dashboard-1440.png`, `…-390.png`.

## 6. AI verification (local Ollama)

| Check | Result |
|---|---|
| `ollama_available()` | True (local `127.0.0.1:11434`) |
| AI-phrased answer from approved facts | `approved`, model `qwen2.5:3b`, 64 s cold start |
| Hallucination guard | AI draft inventing “15 years / PL-300 certified” → **rejected**, marked needs-user-input with the reason |
| Deterministic-only path | Used throughout the E2E (no AI call needed); still submitted correctly |
| Paid providers contacted | **none** |

## 7. Reliability tests

| Scenario | Result |
|---|---|
| Duplicate worker start | Second start refused (`A worker is already running`), first worker continues → PASS |
| Browser service killed mid-run | `run-once` returned `retry`, job re-queued `pending` with exponential backoff, activity `browser_unavailable`, no false submission → PASS |
| Worker crash / interrupted job | Stale `processing` jobs recovered to `pending`; stale `submitting` applications marked `unconfirmed` (never auto-retried) → PASS (pytest) |
| Emergency stop | Blocks processing before any submit → PASS (API + UI) |
| Pause / resume | Verified via API and dashboard → PASS |
| Ollama unavailable | Deterministic path is the default; browser + submission unaffected. **Not exercised by stopping Ollama** (code path covered by tests) → PARTIAL |
| Google API unavailable | `sheets.record_error` + retry/backoff; agent continues → PASS (tests) |
| Windows restart / logon autostart | Startup-folder entry created and removed; Task Scheduler requires elevation (BLOCKED) → PARTIAL |
| Database interruption | SQLAlchemy session per step; failed step retries; migration rollback documented → PARTIAL (no fault-injection test) |

## 8. Migration verification (disposable PostgreSQL)

```
alembic heads            -> f2b3c4d5e6f7 (single head)
alembic upgrade head     -> exit 0
tables                   -> 53 (41 existing + 12 agent_*)
agent app columns/indexes -> present
```

## 9. Per-feature verdicts

| Requirement | Verdict |
|---|---|
| Existing project preserved, app builds, extension works | PASS |
| Chrome automation | PASS |
| Google Sheets read/update | PASS (mock end-to-end); real account **BLOCKED** — requires user's OAuth client |
| Persistent professional knowledge + provenance | PASS |
| AI screening answers correct/validated | PASS |
| Missing information detected and resumable | PASS |
| Correct résumé uploaded | PASS |
| Eligible applications automatically submitted | PASS (controlled mock) |
| Submission confirmation independently verified | PASS |
| Duplicate submission prevented | PASS |
| Progress saved / crash recovery | PASS |
| Dashboard reflects actual execution | PASS |
| Credentials protected | PASS (see security report) |
| Emergency stop | PASS |
| Existing regressions | PASS |
| End-to-end controlled workflow | PASS |
| Real employer auto-submission | **NOT TESTED** (no authorized real site) |
| Real ATS compatibility | **NOT TESTED** (fixtures only) |
| 24/7 operation | **PARTIAL** — runs while the PC is on/awake/online; not cloud availability |
