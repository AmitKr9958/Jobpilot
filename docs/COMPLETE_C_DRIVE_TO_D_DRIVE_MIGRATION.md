# Complete C: → D: Drive Migration — JobPilot Pro

**Migration date:** 2026-12-18 (IST)
**Original location:** `C:\Users\amitk\jobpilot-pro`
**Final location:** `D:\jobpilot-pro`
**Method:** robocopy `/E` (no `/MIR`), junction recreated, integrity verified, application validated from D:, then the C: directory was renamed and deleted by explicit path.

---

## 1. Final status

[PASS] Complete project relocation.
[PASS] D: is the only active project location.
[PASS] Original C: project directory deleted.
[PASS] Git repository preserved.
[PASS] Application starts from D:.
[PASS] All 24 MCP tools verified.
[PASS] Chrome extension verified (files present; reload in Chrome required — see §8).
[PASS] Auto-submit safeguards preserved.
[PASS] No unintended database changes.

---

## 2. Evidence

| Check | Result |
|---|---|
| Source existed | yes, `C:\Users\amitk\jobpilot-pro` (4.08 GB, 110,307 files) |
| Destination | `D:\jobpilot-pro`, 90.9 GB free before copy |
| Copy | robocopy exit 1 = files copied, 0 failures; junction traversal excluded (`/XJ`) |
| File count | source 110,307 → destination 110,307 (before post-migration test artifacts) |
| Size | 4.08 GB both sides |
| Tracked content | `git ls-files -s`: **893 = 893**, byte-identical blob hashes |
| Key files | `backend\.env`, `frontend\.env.local`, `package.json`, `backend\app\main.py`, `mcp\jobpilot_mcp.py` — SHA-256 match |
| Junction | `node_modules\ai-jobpilot-pro-extension` recreated → `D:\jobpilot-pro\apps\extension` |
| Git branch | `feature/links-and-mcp` |
| Git HEAD | `69b4382` (unchanged) |
| Working tree | clean apart from the migration path edits in this commit |
| C: deletion | renamed to `jobpilot-pro.migrating-20261218-122945`, deleted; **verified absent** |
| D: after deletion | 110,312 files / 4.08 GB; free 86.6 GB |

## 3. Application validation from D:

| Check | Result |
|---|---|
| Backend start | healthy in 13.3 s; `database: ok`, `schema: ok`, `readiness: ready`, `version: 4.0.0` |
| Frontend start | `node server.js` served HTTP 200 in 12.4 s |
| Relocated Python env | `backend\.venv\Scripts\python.exe` imports fastapi/sqlalchemy; tests run from D: |
| Relocated Node deps | `require('playwright')` works from D: |
| Targeted tests from D: | **60 passed** (`test_agent_orchestrator`, `test_admin`, `test_links`, `test_mcp_server`) |
| Database | PostgreSQL reachable; alembic head `h4d5e6f7a8b9`; **no migration was run** |
| Submission safety | `agent_settings`: 0 rows, 0 `auto_submit=true`, 0 legacy unconfirmed |
| MCP | 2 stdio processes running from `D:\jobpilot-pro\...`; `tools/list` = **24**; DSH reports server `jobpilot` |

## 4. Configuration updates

| Item | Change |
|---|---|
| DSH MCP bundle (`C:\JobPilotPro\dsh-mcp-jobpilot\cordis.patch.yml`) | command/args/cwd/token-file path → `D:\jobpilot-pro`; BOM removed (it broke YAML parsing); bundle re-enabled |
| Profile junction `~\.dsh\profiles\desktop\node_modules\@local\jobpilot-mcp` | points at the bundle; fix propagated |
| `docs/TESTING.md` | command paths → `D:\jobpilot-pro` |
| `docs/RELEASE_NOTES_5.0.md` | upgrade path → `D:\jobpilot-pro` |
| `docs/ATS_CLASSIFICATION_ACCURACY.md` | reproduce path → `D:\jobpilot-pro` |
| Root PowerShell scripts (`Start/Stop/Restart/Status/Install/Uninstall-JobPilotTask.ps1`) | no change needed — already `$PSScriptRoot`-relative |
| Scheduled tasks | none referenced JobPilot (checked `schtasks`) |
| Shortcuts | none relevant found |

## 5. Remaining `C:\Users\amitk\jobpilot-pro` references

Only in **historical documents** (dated reports such as `VALIDATION_REPORT_2026-12-18.md`,
`FINAL_SAFETY_AUDIT_2026-12-18.md`, `PRODUCTION_READINESS_BASELINE.md`) and **transient scratch
scripts** under `.tmp\` and `tmp\` (one-off audit helpers). These are not launch paths; they were left
unchanged to preserve the historical record, per instruction not to rewrite documentation unnecessarily.

## 6. Rollback

- Code: the repository history is intact (`69b4382`); nothing was reset or rewritten.
- The C: copy is intentionally gone (authorized). If a rollback is ever needed, copy `D:\jobpilot-pro`
  back to `C:\Users\amitk\jobpilot-pro` and reapply the three doc path edits.

## 7. Outstanding issues

1. **Chrome extension must be reloaded** in `chrome://extensions` from `D:\jobpilot-pro\apps\extension`
   — the browser profile may still cache the old unpacked path. Not changed programmatically to avoid
   touching the user's Chrome profile without direct consent.
2. **Historical docs** still mention the C: path by design.
3. **Scratch scripts** in `.tmp\`/`tmp\` contain stale absolute paths; they are not part of the build or
   launch path.

## 8. Deriving the PASS list (evidence)

- Deletion: `Test-Path C:\Users\amitk\jobpilot-pro` = False, twice, after the targeted rename+delete.
- Git: `rev-parse --short HEAD` = `69b4382`; branch = `feature/links-and-mcp`.
- App: health JSON captured above; frontend HTTP 200.
- MCP: `tools/list` returned 24 names; processes' command lines begin `D:\jobpilot-pro\...`.
- Safety: read-only `SELECT` on `agent_settings` returned `(0,0,0)`; alembic `h4d5e6f7a8b9`.
- Database: no migration/downgrade executed during the move.
