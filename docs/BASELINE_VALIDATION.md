# Baseline Validation — JobPilot Pro 5.0

**Captured:** 2026-12-18 · **Branch:** `feature/links-and-mcp` · **HEAD at capture:** `1354178`
**Purpose:** the "before" snapshot for the 5.0 work, re-measured rather than assumed.

---

## 1. Repository

| Item | Value |
|---|---|
| Branch | `feature/links-and-mcp` |
| HEAD | `1354178` (safety guard) after `5044561` (audited baseline) |
| Working tree | clean at capture |
| Remote | untouched — nothing pushed in this workstream |
| Licence | unchanged (none added) |

## 2. Test baseline

| Suite | Command | Result |
|---|---|---|
| Backend | `python -m pytest app/tests -q` | **503 passed, 7 skipped** (3m16s) |
| MCP protocol/shape | `pytest app/tests/test_mcp_server.py` | 16 passed |
| Links API | `pytest app/tests/test_links.py` | 17 passed |
| Frontend types | `npx tsc --noEmit` | clean |
| Frontend lint | `npx eslint src --max-warnings=0` | clean |
| Frontend build | `npm run build` | **30 pages**, 86 CSP hashes |
| Extension units | `unit.mjs` / `unit-universal-engine.mjs` / `unit-job-matching.mjs` | 9/9 · 6/6 · 9/9 |
| Extension CDP (real Chrome) | `run-chrome-cdp.mjs` | **19 pass / 0 fail / 1 opt-in blocked** |
| Browser service | `agent/tests/browser-service.test.mjs` | **42/42** |

Skipped groups: PostgreSQL integration ×2 (opt-in), live AI ×5 without `RUN_AI_LIVE=1`.
With `RUN_AI_LIVE=1`, screening + AI-live ran **71 passed** against local Ollama.

## 3. Database

| Check | Value |
|---|---|
| Engine | local PostgreSQL (`jobpilot_e2e`), read-only inspection |
| Tables | 55 (54 app + alembic) |
| Integrity | `PRAGMA/psql` checks clean; 0 FK violations (SQLite drill) |
| `agent_settings` rows | **0** |
| `auto_submit=true` rows | **0** |
| Migrations | head `h4d5e6f7a8b9` (auto-submit confirmation) |
| Backup before migration | `backups\5.0-20261218-093255\*.dump` (0.38 MB), restore-verified into an isolated DB, then dropped |

## 4. Performance baseline (this machine: ~12 GB RAM, Intel HD 5500, CPU inference)

| Metric | Measured |
|---|---|
| Backend cold start (SQLite create_all) | ~19.5 s |
| Backend RSS | **134.4 MB** |
| Browser service start | ~4.3 s |
| Open + analyse (real Ashby page) | ~2.2 s before hydration fix |
| Ollama `qwen2.5:3b` cold call, 2 tokens | **147.6 s** |
| Chrome memory | **not isolable** — the user's own Chrome (35 processes, ~3.5 GB) was live |

## 5. Known defects at baseline

| Severity | Defect | Status |
|---|---|---|
| P0 | `auto_submit` defaulted to True; restored backups could auto-submit | **Fixed** in `1354178` (confirmation marker, fail-closed) |
| P1 | ATS analysis ran before client-rendered forms mounted (Ashby 0 vs 10 fields) | **Fixed** earlier (settle wait; measured 0 → 10) |
| P2 | CAPTCHA heuristic can flag pages with *invisible* reCAPTCHA as walls | Open (conservative) |
| P2 | Auto-submit toggle and assisted Submit are single-click, no confirm dialog | Open |
| Measurement gap | Live ATS classification precision/recall never measured | Open — 5.0 harness work |

## 6. What this baseline does NOT establish

- It does not show live ATS **classification** accuracy, only reachability and field presence.
- It does not isolate Chrome's memory from the user session.
- It does not prove the 24-page UI surface; several required pages do not exist yet
  (skills gap, admin, activity history, MCP settings).
