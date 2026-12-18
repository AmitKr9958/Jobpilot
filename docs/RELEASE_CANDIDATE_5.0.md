# Release Candidate â€” JobPilot Pro 5.0

**Assessed:** 2026-12-18 Â· **Branch:** `feature/links-and-mcp` Â· **No tag, no push, no deployment**
**Recommended version:** `5.0.0` â€” version files intentionally **unchanged** until you approve a release
(no tag, no publish, licence untouched).

---

## 1. Decision

**Local release candidate: READY, with named limitations.**
**Not ready for:** public hosting, multi-tenant use, or claims of parity with competitors' index scale.

The distinction matters: everything below is a measured local capability, not a marketing plan.

## 2. Release gates

| # | Gate | Result |
|---|---|---|
| 1 | No unintended automatic submission path | **PASS** â€” worker requires flag + user confirmation; browser service independently requires `authorized:true` |
| 2 | Unsafe settings identified/remediated | **PASS (with caveat)** â€” live DB has 0 `agent_settings` rows; 4 legacy `true` rows exist only in pre-fix backups and fail closed if restored |
| 3 | Manual submission is the default | **PASS** â€” `default=False`; regression test pins it |
| 4 | Explicit authorisation independently enforced | **PASS** â€” three layers: consent marker, worker gate, browser gate |
| 5 | Backend + frontend suites pass | **PASS** â€” 511 passed / 7 skipped; tsc+eslint clean; 32-page build |
| 6 | Extension tests pass | **PASS** â€” units 9/9, 6/6, 9/9; real Chrome CDP 19 pass / 0 fail / 1 opt-in blocked |
| 7 | MCP permission tests pass | **PASS** â€” 24 tools, no submit tool, JWT per request, stdio only |
| 8 | Database integrity | **PASS** â€” migration head `h4d5e6f7a8b9`; pre-migration dump restore-verified (55 tables) |
| 9 | No unresolved P0/P1 | **PASS** â€” both fixed with regression tests; three P2s remain (below) |
| 10 | Rollback and backup documented | **PASS** â€” section 6 |

## 3. Validation run (2026-12-18)

| Suite | Result |
|---|---|
| Backend (`pytest app/tests`) | **511 passed, 7 skipped** (3m26s) |
| MCP protocol/shape | included above â€” 16 tests, 24 tools listed |
| Frontend `tsc` / `eslint` | clean |
| Frontend build | **32 pages**, 90 CSP hashes |
| Extension units | 9/9 Â· 6/6 Â· 9/9 |
| Extension CDP (real Chrome) | **19 pass / 0 fail / 1 blocked** (live-AI opt-in) |
| ATS classification | **P 0.933 / R 0.933 / F1 0.933** (Lever 1.00, Greenhouse 0.90, Ashby 0.90) |
| AI screening | 67 contract assertions; 71 with `RUN_AI_LIVE=1` |
| Browser service | 42/42 |
| DB backup | restore-verified into an isolated DB, then dropped |

**Operational note:** running the CDP suite **concurrently** with the full backend suite fails on this
12 GB machine because Chrome cannot start under CPU contention. It passes standalone. Do not
parallelise those two suites.

## 4. Known defects at RC

| Severity | Defect | Impact |
|---|---|---|
| P2 | CAPTCHA heuristic can flag pages embedding *invisible* reCAPTCHA | unnecessary human pause; never bypasses |
| P2 | Auto-submit toggle and assisted Submit have no confirmation dialog | a misclick is possible; backend still validates and never retries uncertain submissions |
| P2 | Workday form unverified (JS shell did not hydrate) | Workday support is unproven |

## 5. Feature completeness against the 24-page brief

Implemented: dashboard, discover, recommended (with match breakdown), saved jobs, applications,
profile, preferences, rÃ©sumÃ© + compare, cover letters, interview + mock, assistant, automation, agent,
assisted queue, bulk queue, MCP, operations, analytics, skills gap, activity, landing, auth flows.

**Not implemented, and not faked:**
- **Admin user management** â€” a role-gated, read-only `/admin` overview now exists
  (`/api/v1/admin/overview`, counts only). Creating/editing users, resetting passwords or inspecting
  another account's data is deliberately absent.
- **MCP credential-management UI** â€” `/mcp` documents configuration; tokens live in a file by design.
- **Browser/extension settings page** â€” settings live in the extension popup.

## 6. Run and rollback

```powershell
# start (local)
cd backend
.\.venv\Scripts\python.exe -m alembic -c alembic.ini upgrade head   # already at h4d5e6f7a8b9
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
cd ..\frontend
$env:NEXT_PUBLIC_API_URL="http://127.0.0.1:8000"; $env:ALLOW_INSECURE_LOCAL_API="true"
node server.js            # or: npm run dev

# MCP (stdio, already installed in the DSH profile)
backend\.venv\Scripts\python.exe mcp\jobpilot_mcp.py
```

**Rollback (code):** `git switch -c rc-rollback 1354178` â€” this keeps history and does not reset the
branch. **Rollback (database):** stop the backend, `pg_restore` the dump from
`backups\5.0-20261218-093255\jobpilot_e2e-before-auto-submit-confirmation.dump` into a fresh database,
point `DATABASE_URL` at it. The migration is additive and reversible with
`alembic downgrade g3c4d5e6f7a8`.

## 7. What is *not* proven

- Live classification **meaning** (does the right value go in the right field) â€” only detection/typing.
- Workday, iCIMS, Taleo, SmartRecruiters live behaviour.
- AI accuracy on unseen questions (behavioural assertions only).
- Multi-user concurrency, sustained load, and hosted deployment.
- Dependency CVE status (no scanner run).

