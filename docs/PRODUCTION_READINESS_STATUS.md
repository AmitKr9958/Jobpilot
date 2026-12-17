# Production readiness — status and evidence

**Date:** 2026-12-18 · **Branch:** `feature/links-and-mcp` · **Commit:** see `git log -1`
**Scope:** free, local-first replacement for the paid Jobright/Simplify surface, without scraping and
without unattended submission.

---

## 1. Acceptance run (this session)

| Area | Command | Result |
|---|---|---|
| Backend | `python -m pytest app/tests -q` | **500 passed, 7 skipped** (3m36s) |
| Frontend types | `npx tsc --noEmit` | clean |
| Frontend lint | `npx eslint src --max-warnings=0` | clean |
| Frontend build | `npm run build` | **30 pages**, 86 CSP hashes |
| Extension units | `unit.mjs` / `unit-universal-engine.mjs` / `unit-job-matching.mjs` | 9/9 · 6/6 · 9/9 |
| Extension CDP | `run-chrome-cdp.mjs` on real Chrome | **19 pass · 0 fail · 1 opt-in blocked** |
| MCP protocol | `test_mcp_server.py` (subprocess + shapes) | 12 passed |
| Links API | `test_links.py` | 17 passed |
| Backup/restore | `scripts/backup_drill.py` | **PASS** — 54 tables, 1 user survived delete + restore |

The single extension block is the live screening-AI test, gated behind `JOBPILOT_AI_TEST_ENABLED=true`
plus a reachable provider. It is an opt-in gate, not a failure.

## 2. Live proof points (not just unit tests)

- **Real application page opened**: queue a public Ashby posting → browser service reads it →
  `Data Architect @ Techtorch`, no CAPTCHA, no login. Nothing filled, nothing submitted.
- **Bulk queue end to end**: 4 pasted URLs → 3 unique items, portal classified, Greenhouse/Workday
  start paused for a human, a direct career link starts ready.
- **MCP connected to DeepSeek Harness**: the session lists `jobpilot` alongside `simplify`; 15 tools
  exposed; the JWT is read per request from `tmp\mcp-token.txt`.
- **ATS reachability probe** (`scripts/ats_matrix.py`): three hosts reached, titles read, no walls;
  two URLs turned out to be board pages, documented honestly rather than counted as form wins.

## 3. Feature matrix against the supplied Jobright scaffold

| Jobright scaffold | Here | Notes |
|---|---|---|
| Landing page | ✅ `/` | hero, workflow, guarantees, CTAs |
| Recommend feed + match % + missing skills | ✅ `/recommended` | deterministic scorer with matched/missing skills |
| Job detail panel ("why you match") | ✅ | score breakdown + evidence |
| Resume upload + parse | ✅ | PDF/DOCX/TXT; scanned PDFs stay empty |
| Resume tailoring | ✅ | per-job version via local model |
| Cover letters | ✅ | existing module |
| Chrome extension autofill | ✅ | 19/20 CDP, manual submit |
| Application tracking | ✅ | tracker, statuses, evidence, duplicate guard |
| Admin/ops | ✅ `/ops` | health, sources, queue, provider, funnel |
| MCP tools | ✅ 15 tools | stdio, local, no public endpoint |
| Bulk-link queue | ✅ `/queue` | paste → preview → queue → open |
| AI matcher | ✅ | deterministic + optional local LLM |
| Job ingestor | ✅ | Arbeitnow, Remotive, Adzuna, Greenhouse/Lever/Ashby |
| Stripe / pricing / paid tiers | ❌ deliberately absent | no paid tier, no card, no keys |
| Public MCP URL + API keys | ❌ deliberately absent | would need hosting and a key store |
| LinkedIn/Indeed scraping | ❌ deliberately absent | ToS violation; public APIs only |
| `demo-user-id` everywhere | ❌ not adopted | real JWT on every route |

## 4. Cost

$0. Ollama on 127.0.0.1, SQLite on disk, no hosted component, no metered API. Paid providers exist in
the gateway but are flagged `paid: true` and never selected automatically.

## 5. Honest gaps that remain

1. **No LICENSE file.** The repository is "all rights reserved" by default. This is a decision, not a
   defect — proprietary, MIT, or Apache-2.0.
2. **GitHub is behind local.** Remote `pushed_at` is 2026-12-07; this branch is 2026-12-18. Pushing
   needs an explicit go-ahead (no force-push, no history rewrite).
3. **Live form-filling accuracy** is still fixture-proven. The reachability probe reached real pages
   but two of three URLs were board pages, so the meaningful next measurement needs URLs captured
   *after* clicking Apply. The matrix states this rather than overclaiming.

## 6. How to run

```powershell
# backend
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
# frontend
cd ..\frontend
$env:NEXT_PUBLIC_API_URL="http://127.0.0.1:8000"; $env:ALLOW_INSECURE_LOCAL_API="true"
npm run dev
# MCP (already installed in the DSH profile)
backend\.venv\Scripts\python.exe mcp\jobpilot_mcp.py
```

Ops scripts from 4.0 (`Start-JobPilot.ps1`, `Status-JobPilot.ps1`, `Install-JobPilotTask.ps1`) are
unchanged and still apply.
