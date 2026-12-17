# Phase 5 — Human-Assisted Application Execution (Final Report)

**Date:** 2026-12-17 · **Project:** JobPilot Pro (existing repo
`C:\Users\amitk\jobpilot-pro`) · **Baseline commit:** `738a88a` (4.0.0)
**Scope:** safe, persistent human-assisted execution for portal-blocked
applications (CAPTCHA, DataDome, enterprise login), prepared applications and
missing-information cases, with preview, validated submission, independent
verification, evidence hashing and duplicate prevention.

---

## 1. Executive summary

A complete human-assisted workflow was implemented **inside the existing agent
architecture** (new queue + submission-registry tables, service, API, dashboard
page, tests, real-Chrome end-to-end). CAPTCHA/DataDome/login are never bypassed:
the assistant pauses, the human completes the check in Chrome, and resume re-checks
the live page, employer identity and form before any answer is used.

**Honest counts from the controlled fixture run:**

| Measure | Count |
|---|---|
| Applications **attempted** (submission registry rows) | **1** |
| Applications **prepared** (answers ready, not submitted) | **9** fixture items + 1 E2E item |
| Applications **submitted** (click + ATS confirmation observed) | **1** |
| Applications **independently verified** (confirmation + evidence + SHA-256) | **1** |
| Human-blocked (CAPTCHA/DataDome/login) awaiting the user | **113** fixtures |
| Missing-information | **11** fixtures |
| TechTorch (UNKNOWN USD rate) paused for user | **1** |
| Weekday AI (current-salary field) paused for user | **1** |
| **Real employer applications submitted** | **0** |

The queue counts (30 Greenhouse CAPTCHA, 22 SmartRecruiters/DataDome, 61
enterprise-login, 9 prepared, 11 missing-information = **133**) are reproduced
exactly by `POST /api/v1/agent/assisted/seed-fixtures` using **local mock ATS
fixtures only**. No real employer was contacted.

---

## 2. Important blocker: the referenced Phase 1–4 artifacts are absent

The brief refers to an existing **Google workbook**, **submission registry**,
**evidence store**, **backups** and a **1,306-record reconciliation**. A full
repository and user-folder audit (2026-12-17) found **none of these**:

- no workbook/CSV/JSON job queue in the repo or user folders;
- no submission registry or evidence store beyond the 4.0 agent tables;
- no 1,306-record dataset or reconciliation report;
- no block lists for the named portals (only unrelated dictionary matches).

Consequences and how they are handled:

| Requirement | Status | Handling |
|---|---|---|
| Load the real 30/22/61/9/11 queue | **BLOCKED** | `POST /agent/assisted/import` accepts the rows (CSV/JSON fields documented). The 133 fixture items prove the workflow and counts. |
| Preserve the existing submission registry/evidence | **N/A** | They do not exist here. The new `agent_submission_registry` is append-only and stores evidence paths + SHA-256; nothing pre-existing was deleted. |
| Verify the 1,306-record reconciliation | **BLOCKED** | `POST /agent/assisted/reconcile` reconciles queue vs local registry and explicitly reports `external_reconciliation.available = false`, `expected_records = 1306`, with the reason. It does **not** invent numbers. |
| Existing backups preserved | **PASS** | New backups: branch `phase5/baseline-20261217`, DB copies in `C:\Users\amitk\jobpilot-pro-backups\phase5-20261217\`. Previous 3.5/4.0 backups untouched. |

To finish with real data, the operator must provide the workbook/queue export and
the 1,306-record registry; no further code changes are needed to consume them.

---

## 3. What was implemented

### 3.1 Data model (additive, migration `g3c4d5e6f7a8`, parent `f2b3c4d5e6f7`)

- **`agent_assisted_items`** — queue item: company/title/url, portal type, match
  score, status, required action, blocked reason, prepared answers, missing
  information, browser session, verification state, reference, timestamps,
  evidence path + SHA-256, idempotency key (unique per user), follow-up flag.
- **`agent_submission_registry`** — append-only attempt ledger, unique
  `(user_id, idempotency_key)`; statuses `attempted → submitted → verified`, plus
  `uncertain`/`blocked`/`manual_followup`. Only `verified` counts as success.
- Verified on a disposable PostgreSQL database: **55 tables**, single head
  `g3c4d5e6f7a8`.

### 3.2 Service (`backend/app/services/agent/assisted.py`)

- Candidate rules seeded as facts with provenance:
  last drawn ₹8 LPA, employment status “Not employed”, **no current salary**,
  expected CTC ₹19 LPA (expected questions only), availability “Immediate”,
  TechTorch USD hourly = **UNKNOWN** (needs input), Weekday AI current salary =
  **user completion required**.
- Salary classifier with strict precedence: *current* → “Not employed”
  (never ₹8 LPA), *last drawn* → ₹8 LPA, *expected/CTC* → ₹19 LPA.
- Portal classification + required action per portal; duplicate/idempotent import
  by canonical URL or external id.
- `open_in_chrome` → detects CAPTCHA / DataDome / login, pauses, stores the
  browser session; never solves or bypasses.
- `resume` → re-checks the live page, re-verifies employer/job identity and that
  the application form exists; stays paused while blocked.
- `preview` → approved facts only, per-question source, required vs optional;
  only unanswered **required** fields block.
- `submit` → re-validates everything, fills only verified answers, uploads the
  résumé (required-file aware), refuses when a challenge reappears, and never
  retries an uncertain outcome.
- `verify` → requires an authoritative confirmation page/message, saves evidence
  and SHA-256, updates the registry only then.
- `reconcile` → queue vs registry, mismatches, duplicate keys, and the explicit
  missing-external-source disclosure.

### 3.3 API (12 routes under `/api/v1/agent/assisted`)

`queue`, `counts`, `registry`, `reconcile`, `seed-facts`, `seed-fixtures`,
`import`, and per-item `open`, `pause`, `resume`, `preview`, `submit`, `verify`,
`followup`.

### 3.4 Dashboard (`/agent/assisted`)

Counts tiles (total, need-you, prepared, awaiting info, attempted, submitted
unverified, verified, follow-up), status/portal filters, queue table with company,
role, match, portal, status, required action, verification state (reference +
SHA-256), and controls: Open in Chrome, Pause, Resume, Preview, Submit, Verify,
Follow-up. Preview dialog shows each question, required flag, answer, source fact
and blocking reason. Linked from the autonomous-agent page.

### 3.5 Browser service additions

DataDome detection (`datadome_detected`, `raw.challenge_type`) and a
`POST /sessions/:id/navigate` endpoint used to re-check after the human step.

---

## 4. Acceptance verification

`scripts/assisted_e2e_phase5.py` (real FastAPI + real Node mock ATS + real
Playwright Chrome) → **41/41 PASS**. It proves, in order:

1. 133 fixture items queued; portal split 30/22/61; 9 prepared; 11 missing-info;
   113 human-blocked; zero submissions at intake.
2. CAPTCHA item opens → paused with the required action; resume refuses while
   still blocked; after the human-completed page is loaded, resume re-verifies
   identity and moves to **ready**.
3. Preview shows sourced answers; salary preview never uses ₹8 LPA as current.
4. Submit fills verified answers + résumé, clicks once, captures
   `APP-2026-0001`; registry records `submitted`; counts separate
   attempted/submitted/verified.
5. Verify requires the confirmation page, stores evidence and its SHA-256 (file
   hash checked), registry becomes `verified`.
6. Duplicate submit refused; mock ATS received **exactly one** submission.
7. DataDome item pauses and cannot submit; TechTorch and Weekday AI items pause
   for user input and cannot submit.
8. Reconcile reports queue 134 / registry 1 and discloses the missing 1,306
   external source.

Automated tests: **`test_agent_assisted.py` — 16/16 PASS** (offline fake browser):
fixtures/counts, idempotent import, salary rules, CAPTCHA/DataDome/login
classification, pause/resume, identity mismatch, required-field blocking,
submit-once, verification + hash, duplicate refusal, uncertain-no-retry,
missing-info blocking, registry/count separation, reconciliation disclosure.

Full backend suite: **see §6** (all existing 4.0/3.5.0 tests plus 16 new ones).

---

## 5. Safety properties (enforced in code and tests)

- CAPTCHA / DataDome / login are **detected, never bypassed**; the item pauses.
- Resume only proceeds if the challenge is gone, the employer/job identity matches
  and a real form is present.
- Only approved facts become answers; unknown/ambiguous questions produce
  `awaiting_input` and block submission.
- A click is not a success: `submitted` requires an ATS confirmation; only
  `verified` (evidence + SHA-256) counts.
- `uncertain` outcomes are **never retried automatically**; duplicate submissions
  are refused by the registry before reaching the browser.
- TechTorch (UNKNOWN rate) and Weekday AI (current-salary field) are hard-paused.
- No CAPTCHA solving, no MFA bypass, no real application submitted.

---

## 6. Test & regression results

| Suite | Result |
|---|---|
| `test_agent_assisted.py` (new) | 16 passed |
| Full backend suite | **459 passed, 7 skipped** (see `tmp/pytest_phase5_run2.txt`) |
| Phase 5 full-stack E2E (real Chrome) | 41 / 41 |
| 4.0 browser service suite | unchanged (42/42) |
| 4.0 autonomous E2E | unchanged (41/41) |
| 3.5 UI regression / résumé review | unchanged (22/22, 11/11) |
| TypeScript / ESLint / production build | 0 / 0 / 0 (27 pages, 76 CSP hashes) |
| Migration on disposable PostgreSQL | 55 tables, single head `g3c4d5e6f7a8` |

Evidence: `tmp/phase5_e2e_final.txt`, `tmp/phase5-e2e-results.json`,
`tmp/pytest_phase5_run2.txt`, `tmp/phase5-assisted-1440.png`,
`tmp/phase5_e2e_run1.txt`.

---

## 7. Verdicts

| Requirement | Verdict |
|---|---|
| Queue with the specified 30/22/61/9/11 split | **PASS (fixtures)** / real data **BLOCKED** (source absent) |
| Display company, title, match, portal, status, action, answer availability | **PASS** |
| Open / pause / resume / preview / submit / verify / follow-up controls | **PASS** |
| CAPTCHA pause and resume-after-human | **PASS** (fixtures + real Chrome) |
| DataDome and login pause | **PASS** (fixtures) |
| Re-check page, employer identity, form on resume | **PASS** |
| Populate only verified answers; pause on unknowns | **PASS** |
| Independent submission verification + evidence + SHA-256 | **PASS** |
| Duplicate prevention / idempotency | **PASS** |
| Uncertain outcomes not retried | **PASS** |
| Preserve existing evidence/registry/backups | **PASS** for what exists; referenced artifacts absent (disclosed) |
| 1,306-record reconciliation | **BLOCKED** — source dataset absent; no fabricated numbers |
| Real browser-assisted application end-to-end | **NOT TESTED** — no authorized real application; production readiness **not claimed** |
