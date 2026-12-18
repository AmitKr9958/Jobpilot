# Final Safety Audit — JobPilot Pro 4.0.1

**Status:** INTERIM — Phases 1–2 complete (read-only). Phases 3–9 not started, awaiting approval.
**Date:** 2026-12-18 · **Branch:** `feature/links-and-mcp` · **HEAD:** `5044561` (confirmed)
**Rule applied:** no database writes, no remediation, no code changes in this pass.

---

## 1. Repository baseline (Phase 1)

| Item | Value |
|---|---|
| Branch | `feature/links-and-mcp` |
| HEAD | `5044561` — `test(extension): refresh CDP evidence…` (matches expected) |
| Working tree | clean before the audit |
| Fix commits present | `95eb5de` (P0 default + P1 settle), `5044561` (evidence refresh) |
| Validation report | `docs/VALIDATION_REPORT_2026-12-18.md` present (9,247 bytes) |
| Backups | `C:\Users\amitk\jobpilot-pro-backups\phase5-20261217\` (SQLite copies + `backend.env.bak`, `HEAD.txt`) |
| Extra backup | `tmp\backup-drill\backup_drill.db.bak` (from the earlier restore drill) |

## 2. Persisted-settings audit (Phase 2)

### 2.1 Code path

| Question | Evidence | Verdict |
|---|---|---|
| New settings default | `backend/app/db/models/agent.py:59` → `default=False`, `nullable=False` | **False** |
| DB-level default | `information_schema`: `is_nullable=NO`, `column_default=NULL` | FAIL CLOSED (no silent default) |
| Settings creation | `queue.get_settings()` inserts `AgentSettings(user_id=…)` → ORM default `False` | Safe |
| Missing setting | Row is created on first read with `False` | Safe |
| NULL setting | Column is `NOT NULL`; if a legacy NULL ever existed, `if not settings_row.auto_submit` is `True` → worker stops | Safe |
| Worker submission gate | `worker.py:732` — `if not settings_row.auto_submit:` → release job, record activity, **return before submit** | Enforced independently |
| Browser-level guard | `agent/browser-service.mjs:631` — `/submit` refuses unless body `authorized === true`; returns `not_authorized` | Enforced independently |
| API update path | `service.py:134` allows `auto_submit` in `allowed_bools`; schema field is `Optional[bool]`; JWT-scoped user only | Explicit user action |
| Retry / restart | Worker re-reads settings each run; retry path returns to READY when disabled | Safe |
| Duplicate prevention | `submission.find_previous_application` blocker + job status blockers | Safe |
| Emergency stop | Checked at `worker.py:726` before the submit branch | Safe |
| MCP | Tool list has 15 tools, **no submit tool**; queue tools call the authenticated API | Safe |
| Assisted manual submit | `assisted.py:850` calls `browser.submit(authorized=True)`, reachable only via authenticated `POST /agent/assisted/items/{id}/submit` | Explicit user action |

### 2.2 Database inspection (read-only)

Runtime target from `backend/.env`: local PostgreSQL (host redacted, database `jobpilot_e2e`), reached
with a **read-only transaction**.

| Metric | Value |
|---|---|
| `agent_settings` total rows | **0** |
| `auto_submit = true` | **0** |
| `auto_submit = false` | **0** |
| `auto_submit IS NULL` | **0** |
| Users with multiple settings rows | **0** (column is `UNIQUE`) |

**Live database contains no persisted submission settings at all.** No unsafe live record exists, so no
remediation is required for the running configuration.

### 2.3 Restorable artifacts — where unsafe values DO exist

Read-only scan of every SQLite file in the backup folder and validation scratch space:

| File | Total | `auto_submit=true` | Provenance |
|---|---|---|---|
| `jobpilot-pro-backups\phase5-20261217\agent_runtime.db` | 3 | **3** | 4.0 baseline (pre-fix) |
| `jobpilot-pro-backups\phase5-20261217\e2e_agent4.db` | 1 | **1** | 4.0 E2E (pre-fix) |
| `backend\tmp\resilience.db` | 1 | **1** | this validation run, created before the fix |
| other scanned `.db` files | 0 | 0 | — |

These are **historical backups and scratch databases**, not the live store. They were deliberately not
modified (rule: do not overwrite backups). **Restoring any of them would reintroduce `auto_submit=true`
rows.** That is the concrete residual risk, and it is a restore-time risk, not a running-system risk.

### 2.4 Frontend consistency

`agent-dashboard.tsx` renders `status.settings.auto_submit` and toggles it via `PUT /api/v1/agent/settings`.
The control is labelled **“Automatic submission”** and carries the warning *“a submitted application
cannot be undone”*. Display matches persistence. **Observation (P2):** the toggle has no confirmation
step — one click enables automatic submission. The assisted **Submit** button is likewise a single
click, with no “are you sure” gate, on an irreversible action.

## 3. Invariant assessment

> **No explicit user authorisation = No application submission.**

- **Worker:** holds. Submission is unreachable unless `agent_settings.auto_submit` is true *and* every
  validation blocker passes. With the corrected default, a fresh profile is manual-only.
- **Browser service:** holds independently. `/submit` rejects anything without `authorized: true`.
- **MCP:** holds. No submit capability is exposed.
- **Manual path:** holds by definition (authenticated user POST), but the UI lacks a confirmation step.
- **Restored legacy database:** **does not hold automatically** — a pre-fix backup carries `true`.
  If such a DB is restored, the worker would auto-submit without a fresh opt-in.

## 4. What was NOT done (by instruction)

- No database writes, no migration, no `UPDATE agent_settings`.
- No code changes, no commits.
- No Chrome processes terminated, no broad process cleanup.
- No application submitted; MCP/RECAPTCHA untouched.

## 5. Proposed remediation (needs approval before execution)

Live DB: **nothing to remediate (0 rows).**

For restored pre-fix databases, the safe, minimal change would be:

```sql
-- run only against a freshly restored pre-fix database, inside a transaction
BEGIN;
UPDATE agent_settings SET auto_submit = false WHERE auto_submit IS TRUE;
COMMIT;
-- verify
SELECT count(*) FILTER (WHERE auto_submit) AS still_true FROM agent_settings;
```

Affected rows if applied to `agent_runtime.db` + `e2e_agent4.db`: **4** (3 + 1). Backup plan: copy each
file to `<name>.pre-remediation-2026-12-18.bak` before opening it for write; rollback = restore that
copy. Alternative (preferred, no DB write): add a **fail-closed startup guard** that forces
`auto_submit=false` unless the user toggles it in the current session — a code change requiring its own
approval and tests.

## 6. Interim verdict

- **Safe to start the worker on the current database: YES** (0 settings rows; new rows default false).
- **Release candidate: NOT YET** — Phases 3–9 (submission regression matrix, ATS classification harness,
  AI screening, resilience, performance, final report) are still outstanding.
- **Residual risk: restoring a pre-fix backup** would reintroduce automatic submission until the
  remediation above (or the startup guard) is applied.
