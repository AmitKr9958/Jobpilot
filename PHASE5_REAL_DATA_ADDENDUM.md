# Phase 5 — Real Data Import & Reconciliation (Addendum)

**Date:** 2026-12-17 · **Feature:** Phase 5 human-assisted queue from the real tracker
**Database:** `jobpilot_e2e` (the DB in `backend/.env`), **real account:** user 107
(`amit.kr9958@gmail.com`) · **Tracker:** `C:\Users\amitk\Downloads\New Job Post (4).xlsx`

---

## 1. What the earlier Phase 5 report said vs what was actually found

The first Phase 5 report said the workbook / registry / 1,306-record reconciliation
were absent. That was **incomplete**: a broader search found both the 1,306-record
tracker and the real account. This addendum corrects it.

| Item | Found |
|---|---|
| 1,306-record tracker | `C:\Users\amitk\Downloads\New Job Post (4).xlsx`, sheet **Job Tracker**: **1,306 rows** with real job URLs embedded as Excel `HYPERLINK(...)` formulas; 1,287 unique URLs, 19 duplicate URLs |
| Portal split in the tracker | Greenhouse **62**, SmartRecruiters **52**, enterprise-login **417**, direct **775** (399 companies; match scores 0.85–0.98) |
| Real account | **User 107** — `amit.kr9958@gmail.com`, `AMIT KUMAR`, Senior Power BI Developer / BI Team Lead, 10 yrs, 1 résumé, 6 skills, profile + preferences present |
| Real DB | `jobpilot_e2e` (PostgreSQL, `backend/.env`); was at Alembic `a6d3f8c04e21`, 41 tables, 126 users, 72 applications, 75 résumés |
| 1,306-record reconciliation registry | Still **not** present as a standalone artifact. The 1,306 records are the **tracker rows**; there is no separate submission-registry file with per-record outcomes |
| Other data | `C:\Users\amitk\job-agent` (separate project): `applications.xlsx` empty (headers only), `job_history.db` 0 jobs / 0 applications / 565 run rows all zeros — no application history to preserve from there |

---

## 2. Safety before touching real data

- **Full PostgreSQL backup** before migrating: `jobpilot-pro-backups\phase5-real-20261217\jobpilot_e2e.dump` (`pg_dump -Fc`, 317 KB).
- User 107's preference row matched the 3.5.0 placeholder defaults; saved to
  `user107_preferences_before_migration.json` before migration, then **restored exactly**
  after the 3.5.0 data-clean migration cleared them. Verified:
  `preferred_locations = Delhi, Gurugram, Noida, Delhi NCR, Remote`, employment types and required skills unchanged.
- Migration `a6d3f8c04e21 → g3c4d5e6f7a8` applied: **55 tables**, all 14 `agent_*` tables present.
- Existing rows verified intact after import: **126 users, 72 applications, 75 résumés**;
  user 107 profile untouched.
- **Submission registry rows: 0.** Nothing was submitted; no real employer was contacted.

---

## 3. Tracker import (new code)

| File | Purpose |
|---|---|
| `backend/app/services/agent/tracker_import.py` | Read-only xlsx reader (stdlib zipfile + ElementTree — no openpyxl), `HYPERLINK` URL extraction, portal classification, deterministic 30/22/61/9/11 plan, idempotent import, reconciliation, **path-safety guard** |
| `backend/app/api/assisted_router.py` | `POST /agent/assisted/tracker/import` and `POST /agent/assisted/tracker/reconcile` |
| `scripts/import_tracker_phase5.py` | CLI: import + seed facts/knowledge + reconciliation report |
| `backend/app/tests/test_agent_tracker_import.py` | 9 tests: formula reading, portal classification, exact split, shortfalls (never padded), idempotency, status mapping, reconciliation, duplicate URLs, path guard |

**Selection rule:** highest match score first, each URL used once. Only URLs in the
tracker are used — never invented rows. If a bucket cannot be filled, the plan reports
a shortfall instead of padding.

**Path safety:** the API reads only `.xlsx/.xlsm` under `JOBPILOT_TRACKER_DIRS`,
the user's `Downloads`, or the repo `tmp`; anything else → 403.

---

## 4. Real import result — exactly the requested split

```
Tracker rows: 1,306  |  unique URLs: 1,287  |  duplicate URLs: 19
Plan selected:  greenhouse 30 · smartrecruiters 22 · enterprise_login 61 · prepared 9 · missing_information 11  = 133
Shortfalls:     none
```

Imported for **user 107** (`created: 133`, `errors: 0`). Re-running the import:
**`created: 0, updated: 133`** — idempotent, no duplicates.

### Queue state in the real database (user 107)

| Bucket | Count | Status |
|---|---|---|
| Greenhouse (CAPTCHA) | 30 | `paused_human` |
| SmartRecruiters (DataDome) | 22 | `paused_human` |
| Enterprise login | 61 | `paused_human` (59) + `awaiting_input` (2 Weekday AI, auto-paused by the salary rule) |
| Prepared | 9 | `ready` |
| Missing information | 11 | `awaiting_input` |
| **Total** | **133** | — |

| Measure | Count |
|---|---|
| Attempted (submission registry) | **0** |
| Prepared (answers ready, not submitted) | **9** |
| Submitted | **0** |
| Independently verified | **0** |

### Knowledge engine on the real profile

- 38 facts: 17 VERIFIED, 6 USER_APPROVED, 11 NEEDS_USER_INPUT, 4 INFERRED.
- Phase 5 rules as USER_APPROVED facts: last drawn ₹8 LPA, employment status
  “Not employed”, **current salary “Not employed - no current salary”**, expected CTC
  ₹19 LPA, availability immediate, notice period immediate.
- TechTorch USD hourly = **UNKNOWN** (NEEDS_USER_INPUT); Weekday AI current salary =
  **user completion required** (NEEDS_USER_INPUT).
- Real identity: `AMIT KUMAR`, `amit.kr9958@gmail.com`, `+91 9958622764`,
  10 years, certifications PL-300 / DP-700 correctly recorded as *not passed*.
- **Work authorization is NEEDS_USER_INPUT** — any form asking it will pause for the user
  rather than guess.

### Answer-preview spot check (first real prepared item: phData, Principal Analytics Consultant)

- Full name → `AMIT KUMAR` (source `personal.full_name`)
- Email → `amit.kr9958@gmail.com` (source `contact.email`)
- Phone → `+91 9958622764`
- Expected CTC → `INR 19 LPA expected` (source `preferences.expected_ctc`)
- Notice period → `Immediate`
- Current salary question → **“Not employed”**, never ₹8 LPA
- Last-drawn question → `INR 8 LPA (last drawn)`
- Expected-CTC question → `INR 19 LPA expected`

---

## 5. Reconciliation result

`POST /api/v1/agent/assisted/tracker/reconcile` on the real DB reports:

- tracker: **1,306 records / 1,287 unique URLs / 19 duplicate URLs**
- local queue: **133 items**, all **133 present in the tracker** (`in_tracker: 133`, `not_in_tracker: 0`)
- registry: **0 attempted / 0 submitted / 0 verified** (nothing has been submitted)
- plan: requested 30/22/61/9/11 = selected 30/22/61/9/11, shortfalls none

The "1,306-record reconciliation" is therefore answered against the **tracker**
(the only 1,306-record dataset that exists). There is no separate per-record
submission-outcome registry in the repo; if one exists elsewhere it must be supplied
to reconcile outcomes.

---

## 6. Tests

| Suite | Result |
|---|---|
| `test_agent_tracker_import.py` (new) | **9 passed** |
| `test_agent_assisted.py` | 16 passed |
| Full backend suite | **468 passed, 7 skipped** (`tmp/pytest_phase5_final.txt`) |
| Real-DB import re-run | `created: 0, updated: 133` (idempotent) |
| Tracker API (dry-run / import / reconcile) | 200 / 133 created / 200 |

---

## 7. Verdicts for the 30/22/61/9/11 queue requirement

| Requirement | Verdict |
|---|---|
| Build the 30/22/61/9/11 queue | **PASS** — from the real 1,306-record tracker, exact split, 133 items in the real DB |
| Display company/title/match/portal/status/action/answer availability | **PASS** — dashboard `/agent/assisted` + API |
| CAPTCHA/DataDome/login pause + resume after human | **PASS** (fixtures + real Chrome E2E; real items are paused awaiting the human) |
| Preview verified answers | **PASS** (spot-checked on a real prepared item) |
| 1,306-record reconciliation | **PASS for the tracker** (1,306 rows / 1,287 unique / 133 queued, all in tracker); **no separate outcome registry exists** to reconcile submissions against |
| Real application submitted + independently verified | **NOT TESTED** — 0 submitted; requires you to complete a verification in Chrome and approve submission |

**Nothing was submitted to any real employer.** The 133 real items are queued for
human-assisted completion; the 111 blocked ones wait for you to solve the
CAPTCHA/DataDome/login in Chrome, and the 9 prepared ones are ready for preview + submit.
