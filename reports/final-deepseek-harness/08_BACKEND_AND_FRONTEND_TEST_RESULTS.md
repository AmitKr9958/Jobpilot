# 08 - BACKEND AND FRONTEND TEST RESULTS

**Phase H.1/H.2.** All results from commands executed in this phase; logs under `tmp/`.

---

## 1. Backend

| Suite | Total | Passed | Failed | Skipped | Exit | Duration |
|---|---:|---:|---:|---:|---:|---|
| Backend pytest (`backend`) | 158 items | **153** | **0** | **5** | **0** | 199 s |

Log: `tmp/final-backend-pytest.log`.

Skip accounting (none counted as pass):
- 2 PostgreSQL opt-in modules, executed separately (12/12 integration and 8/8 readiness matrix).
- 3 live-AI tests gated by `RUN_AI_LIVE`; **executed separately with local Ollama: 3 passed, 0 failed, exit 0, 159 s** (`tmp/final-ai-live.log`).

## 2. PostgreSQL

| Suite | Result | Exit |
|---|---|---|
| Integration tests on disposable `jobpilot_validation_test` | **12 passed / 0 failed** | 0 |
| Persistence harness (seed → restart → verify) | **45 + 18 passed / 0 failed** | 0 |
| Schema-readiness matrix (8 cases, same code) | **8/8 passed** | 0 |

## 3. Frontend

| Check | Result | Exit | Duration |
|---|---|---|---|
| Production build (`next build`, 14 routes) | compiled successfully | **0** | 84 s (20:43:43 → 20:45:07) |
| ESLint `--max-warnings=0` | 0 warnings | **0** | - |
| TypeScript `tsc --noEmit` | 0 errors | **0** | - |
| Built bundle secret scan | no API keys/private keys | - | - |
| Localhost references in bundle | 1 (expected: local build targets `127.0.0.1:8000`) | - | - |

Logs: `tmp/final-frontend-build.log`, `tmp/final-frontend-lint.log`.

## 4. Web E2E (Google Chrome)

| Run | Total | Passed | Failed | Skipped | Exit | Window |
|---|---:|---:|---:|---:|---:|---|
| 1 | 32 | **32** | 0 | 0 | **0** | 20:25:04 → 20:26:19 |
| 2 | 32 | **32** | 0 | 0 | **0** | 20:26:20 → 20:27:05 |

Coverage: Chrome-only enforcement, registration/login/logout, dashboard, résumé upload/parse/sections, profile, preferences, job search, match, save/saved-only, application creation, confirmation gate (disabled twice), authorized submission, status update, analytics, refresh persistence, re-login persistence, responsive viewport, invalid credentials, unauthorized redirect, expired-token redirect, network-failure state, duplicate application, duplicate submission, and zero unexpected console/page/server errors.

Logs: `tmp/extension-e2e/web-e2e-run-{1,2}.log`; artifacts under `tmp/e2e/<run-id>/`.

## 5. Extension E2E

Two consecutive runs: **21/21 each, exit 0** (details in `09_CHROME_EXTENSION_E2E_RESULTS.md`).

## 6. Build/static checks

| Check | Result |
|---|---|
| Frontend production build | **PASS** (exit 0) |
| Extension build (`tsc && build.mjs`) | **PASS** (exit 0; 0/15 files changed on rebuild) |
| Dependency audits (unchanged lockfiles) | npm 0 vulnerabilities (60 prod deps); pip-audit 0 (85 deps); pip check clean |
| Local health script | `RESULT: HEALTHY`, exit 0 |

## 7. Not executed / blocked

| Item | Status |
|---|---|
| Real third-party ATS detection/autofill | **NOT EXECUTED** (no authorized sandbox) |
| Live remote job provider discovery | **NOT EXECUTED** (external providers not authorized/available) |
| Real application submission | **NEVER** (by policy; human approval required) |
| Hosted/staging tests | **BLOCKED** (staging not deployed) |

## 8. Verdict

**PASS** on every locally executable suite; two consecutive full web runs and two consecutive extension runs, no failures and no skipped critical checks.
