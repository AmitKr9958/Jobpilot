# Release Notes â€” JobPilot Pro 5.0

**Status:** local release candidate Â· **Recommended version:** `5.0.0` Â· **No tag, no push, no deployment**
**Date:** 2026-12-18 Â· **Base:** 4.0.0 (`fa3afec`) â†’ validated at `250f215`

---

## 1. Safety (upgrade-critical)

**Submission now requires proof of user consent, not just a flag.**
- New column `agent_settings.auto_submit_confirmed_at` (additive migration `h4d5e6f7a8b9`).
- The worker submits only when `auto_submit = true` **and** the confirmation timestamp is set.
- The timestamp is written only when a user enables the toggle through the authenticated API; disabling
  clears it. It is **never backfilled**.
- Restoring a pre-4.0.1 backup therefore cannot silently re-enable automatic submission: those rows are
  `true` + `NULL` and fail closed.

**Before upgrading:** take a database backup, inspect any `agent_settings` rows with
`auto_submit = true`, and re-enable auto-submit deliberately if you still want it.

## 2. New in 5.0

| Area | Change |
|---|---|
| MCP | 9 new tools â†’ **24 total**: job details, saved jobs, application status/history, skills gap, screening drafts, cover letter, profile-from-resume, system health |
| Web | new **/skills** (skills gap) and **/activity** (append-only activity feed) pages; landing, /queue, /mcp, /ops from the 5.0 workstream |
| Extension | field-label extraction fixed (no more duplicated labels); hydration settle added so client-rendered forms are detected (Ashby 0 â†’ 10 fields) |
| Testing | repeatable `scripts/ats_accuracy.mjs` with precision/recall/F1; `scripts/ats_matrix.py` reachability probe; `scripts/backup_drill.py` |
| Docs | architecture, competitive benchmark, ATS accuracy, AI screening, security, performance, release candidate, acceptance reports |

## 3. Fixes

- **P0:** `auto_submit` defaulted to `True`; restored backups could auto-submit. Fixed with the consent
  marker and a fail-closed worker gate.
- **P1:** the product analysed ATS pages before client-rendered forms mounted. Fixed with a bounded
  hydration wait.
- **P1:** duplicated field labels (`"First Name* First Name"`) reduced classification accuracy; fixed by
  keeping the shortest confident label. Measured F1 0.85 â†’ 0.933.

## 4. Verification at release candidate

| Check | Result |
|---|---|
| Backend | 511 passed, 7 skipped |
| Frontend | tsc + eslint clean; 32-page build |
| Extension units | 9/9 Â· 6/6 Â· 9/9 |
| Chrome CDP | 19 pass / 0 fail / 1 opt-in blocked |
| ATS accuracy | P/R/F1 0.933 |
| AI screening | 67 contract assertions (71 with `RUN_AI_LIVE=1`) |
| DB | migration head `h4d5e6f7a8b9`; pre-migration dump restore-verified |

## 5. Upgrade steps

```powershell
# 1. backup (do not skip)
cd C:\Users\amitk\jobpilot-pro
& "C:\Program Files\PostgreSQL\17\bin\pg_dump.exe" ... -Fc -f backups\pre-5.0.dump

# 2. migrate (additive, reversible)
cd backend
.\.venv\Scripts\python.exe -m alembic -c alembic.ini upgrade head

# 3. review submission settings
#    SELECT count(*) FROM agent_settings WHERE auto_submit;
#    rows with auto_submit=true and NULL confirmation will NOT submit.
```

## 6. Known issues

- CAPTCHA heuristic may pause on pages embedding invisible reCAPTCHA.
- Auto-submit toggle and assisted Submit are single-click (no confirmation dialog).
- Workday form unverified; its JS shell did not hydrate in testing.
- Admin UI and MCP credential UI are not implemented.
- No dependency CVE scan has been run.

## 7. Rollback

Code: `git switch -c rc-rollback 1354178` (keeps history).
Database: `alembic downgrade g3c4d5e6f7a8`, or restore the pre-upgrade dump into a fresh database.

