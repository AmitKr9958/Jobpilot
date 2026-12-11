# E2E TEST REPORT — JobPilot Pro 3.5.0

**Date:** 2026-12-11
**Environment:** local Windows · Python 3.14.9 venv · Node 26 · Next.js 16.5
(production build served by `server.js` on `127.0.0.1:3002`) · FastAPI/uvicorn on
`127.0.0.1:8010` · isolated SQLite database (`backend/data/final_verify350.db`)
· local mock OpenAI-compatible provider on `127.0.0.1:8097` · Google Chrome
(headless Playwright).
**Zero-cost / safety:** no paid API, no external AI call, no production database,
no real job application, no real email, no auto-submission.

---

## 1. Evidence summary

| Suite | Result | Evidence file |
|---|---|---|
| Live HTTP user workflows A–H (`scripts/e2e_3_5_0_workflows.py`) | **100 / 100 PASS** | `tmp/final_e2e_api.txt`, `tmp/e2e-3.5.0-results.json` |
| Real Chrome UI (`scripts/browser_e2e_3_5_0.mjs`) | **22 / 22 PASS**, 0 console errors | `tmp/final_browser_e2e.txt`, `tmp/e2e-3.5.0-browser/results.json` |
| Real Chrome résumé review (`scripts/browser_resume_review_350.mjs`) | **11 / 11 PASS** | `tmp/final_resume_review_ui.txt` |
| Chrome MV3 extension (`apps/extension/tests/run-chrome-cdp.mjs`) | **19 PASS / 0 FAIL / 1 BLOCKED / 20** | `tmp/ext_cdp_verify.txt`, `apps/extension/tests/results/playwright-functional.json` |
| Backend pytest (twice) | **320 passed, 6 skipped** then **320 passed, 6 skipped** | `tmp/final_pytest_run1.txt`, `tmp/final_pytest_run2.txt` |
| TypeScript / ESLint / production build | `tsc` exit 0 · `eslint --max-warnings=0` exit 0 · build exit 0, 25 HTML pages / 72 CSP hashes | `tmp/fe_build_final.txt` |
| Alembic migration chain (disposable PostgreSQL) | single head `e1a2b3c4d5e6`, 41 tables, new columns + indexes present | §6 |

The 6 skips are pre-existing opt-in groups (live provider/Postgres/Ollama).
No assertion was removed or weakened to obtain a green run; where product
behaviour deliberately changed (honest empty preferences, fixed mask), the test
was **strengthened** and the old expectation explained in place.

---

## 2. Workflow A — AI provider configuration — PASS (23 checks)

- Registered a user, opened AI Settings.
- Created **two providers with independent API keys and models** (`Mock A` /
  `mock-model-a` / `sk-mock-a-secret-111`; `Mock B` / `mock-model-b` /
  `sk-mock-b-secret-222`).
- Every response body scanned: **no raw key appears**; masks are a fixed
  ******** run (no secret suffix).
- Pre-save **Test Connection** against the mock returns a real model reply.
- **Model discovery** returns both mock models.
- Per-task routing saved: résumé tailoring → provider A; cover letters →
  provider B with provider A as an explicit fallback.
- Default provider switched, then restored.
- Usage/request history returns provider + model + status per request.

---

## 3. Workflow A2 — fallback behaviour — PASS (5 checks)

| Check | Result |
|---|---|
| Selected provider fails (HTTP 401) and an explicit fallback answers | PASS — response reports `provider: Mock Provider A`, `model: mock-model-a`, and the note “The preferred provider failed, so the configured fallback answered.” |
| The selected provider was attempted **first** | PASS (mock saw `mock-model-b` then `mock-model-a`) |
| No fallback configured → no silent provider switch | PASS — `provider: "template"` with an explicit note (or a 503 when `AI_FALLBACK_MODE=none`) |
| No request sent to the fallback provider without configuration | PASS (only provider B's key was used) |

---

## 4. Workflow B — résumé parsing — PASS (30 checks)

DOCX and multi-page PDF generated in-test:

- DOCX: **3 employers** extracted with designations and dates —
  `Contoso Analytics Pvt Ltd / Senior Power BI Developer / 2022-03 → present`,
  `Northwind Data Solutions / BI Developer / 2019-01 → 2022-02`,
  `Adventure Works / Data Analyst / 2016-06 → 2018-12`; current-role flag,
  `Noida, India`, technologies `Power Query, Power BI, DAX`, metric `35%`.
- Skills, education, certifications, awards, languages, publications persisted as
  separate sections.
- PDF: same employers extracted; **education dates did not contaminate
  employment**.
- **Original file byte-for-byte identical** before/after parsing and after
  re-parse.
- Manual correction of two employment entries persisted; **and the corrected
  designation now appears in the Profile's work history** (new cross-store sync).
- Re-parse works and retires stale sections.
- Brand-new account shows **no fabricated preferences**.

---

## 5. Workflow C — Profile — PASS (14 checks)

Profile tab reachable from the sidebar; brand-new account gets a readable profile
(no 404); invalid email and impossible dates rejected with 422; save → reload →
logout → login persists profile, preferences, skills, education, certifications
and employment.

---

## 6. Workflow D — job discovery & matching — PASS (18 checks)

Seeded local fixture jobs via `backend/_seed_e2e.py` (dev/test only).

- `POST /jobs/search` keyword search returns relevant jobs; **every hit mentions
  Power BI**.
- Remote filter returns only remote jobs; freshness filter drops stale postings.
- Job detail exposes source, posted date, location and description.
- `POST /jobs/{id}/match/ai` returns a score with skill/experience/location
  sub-scores (AI router used provider A's key).
- Save job → appears in saved list.
- **Duplicate detection** finds the cross-source duplicate of the Contoso role
  with evidence and never auto-merges.
- Search history is recorded and readable.

---

## 7. Workflow E — tailored résumé — PASS (10 checks)

- Optimized with **provider A's own key/model**; the response carries
  `provider`/`model`/notes.
- No fabricated employer: every company in the tailored output exists in the
  master; every percentage metric exists in the master.
- The tailored output is **saved as a named version** and listed with its source
  job.
- **Master vs tailored comparison** (`GET /resumes/{id}/compare-version/{v_id}`)
  returns the section diff, advisory factual warnings and a summary — the gap
  that made “compare original with tailored” impossible in 3.4.0.
- The version is downloadable; the master is unchanged.

---

## 8. Workflow F — cover letters — PASS (17 checks)

Two **different** seeded jobs → two separate letters:

- each names **its own** company and job title;
- neither names the other employer;
- both persisted (editable, readable back);
- both routed through **provider B with its own key** (`mock-model-b`,
  `Bearer sk-mock-b-secret-222`), proving per-task provider/key selection at the
  wire.

---

## 9. Workflow G — Chrome extension — PASS (synthetic fixtures only)

The **real built MV3 extension** (`apps/extension/dist`, version 3.5.0) loaded
into Google Chrome via CDP:

| Verified | Result |
|---|---|
| Manifest + service worker startup | PASS (`feglofhbklohjbijgknnjplmefndeapk`) |
| Content script on fixture pages | PASS |
| DOM field detection (name, email, phone, location, experience) | PASS |
| Candidate data mapped to fields | PASS |
| Autofill applied to the page DOM | PASS |
| Dynamic field detection after DOM change | PASS |
| Final submission requires explicit authorization | PASS |
| Application tracker persistence | PASS |
| AI provider settings persistence + model switching | PASS |
| Invalid API key error handling | PASS |
| Backend-unavailable behaviour | PASS |
| Safe cancellation of automation | PASS |
| Multi-step navigation + state persistence | PASS |
| Shadow DOM scanning + verified autofill | PASS |
| Iframes (same-origin fill, cross-origin boundary notice) | PASS |
| ARIA combobox post-write verification | PASS |
| Sensitive-field approval gate / manual-submit safety | PASS |
| Extended ATS-style fixture detection (iCIMS, SmartRecruiters, Taleo, Workable, BambooHR, Jobvite, SAP, Oracle) | PASS |
| Screening-answer generation inside the extension | **BLOCKED** — needs `JOBPILOT_AI_TEST_ENABLED=true` with a reachable test AI endpoint; not enabled to keep the run zero-cost |
| Résumé file input presence | PASS (a real OS file picker cannot be scripted) |

**Honesty boundary:** these are local synthetic fixtures, **not real employer
sites**. No real ATS compatibility is claimed. No CAPTCHA, authentication or
anti-bot control was bypassed; **no application was submitted**.

---

## 10. Workflow H — complete application (API + UI) — PASS

Registration → login → profile → preferences → résumé upload → parsing → review →
correction → job discovery → AI matching → save job → tailor résumé → compare with
master → cover letter → extension autofill on a local fixture → human review →
application tracking. All steps returned the expected status and persisted.
**There is no submit endpoint**: human review is enforced by design.

---

## 11. Real Chrome UI results (22/22)

| Check | Result |
|---|---|
| Registration signs the user in | PASS |
| AI Settings page opens | PASS |
| Two providers visible with independent masked keys | PASS |
| Pre-save Test Connection succeeds | PASS |
| Per-task routing saved | PASS |
| Profile navigation visible & opens | PASS |
| All required profile sections present | PASS |
| Profile saves with success feedback | PASS |
| Profile persists after refresh | PASS |
| Skill added | PASS |
| Résumé studio renders (no blank page) | PASS |
| `/saved-jobs`, `/cover-letters`, `/analytics`, `/notifications`, `/settings/preferences`, `/applications`, `/overview` render with navigation | PASS |
| Sign out returns to login | PASS |
| Profile persists after logout/login | PASS |
| All required navigation entries present | PASS |
| No uncaught console errors | PASS |

## 12. Résumé review UI (11/11)

Review panel opens automatically after upload; employment history, dates, current
role, location, duration calculation, technologies, metrics, awards/languages/
publications render; a manual correction saves and persists after re-open; the
original remains downloadable; no console errors.

---

## 13. Database migration verification

Executed against a **disposable PostgreSQL database** (`jobpilot_mig350_verify`,
created for this run; the user's databases were never touched):

```
alembic heads                -> e1a2b3c4d5e6 (single head)
alembic upgrade head         -> exit 0
alembic_version              -> e1a2b3c4d5e6
tables                       -> 41
ai_usage_logs                -> status, error present
ai_provider_configs indexes  -> uq_ai_provider_user_provider_live (partial unique)
ai_routing_rules constraint  -> uq_ai_routing_user_task
```

Also verified on SQLite via the test suite (`create_all` mirrors the new indexes).

---

## 14. Explicitly NOT tested (and why)

- **Real paid providers** (OpenAI, DeepSeek, OpenRouter, Gemini, Anthropic):
  zero-cost constraint. Adapters are implemented and unit-tested with mock
  transports; a user with their own key tests them from AI Settings.
- **Real job boards / real ATS forms / real email delivery**: no paid or
  unauthorized integration was contacted; the extension ran on local fixtures.
- **Production PostgreSQL migration on the user's own database**: only a
  disposable copy was migrated. The operator should back up and run
  `alembic upgrade head` themselves.
- **Load/performance testing** beyond the existing `perf_audit.py` baseline.
- **Scanned/image-only PDFs** (no OCR dependency bundled).
