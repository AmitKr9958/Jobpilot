# 06 — REGRESSION TEST RESULTS

All results below were produced in this remediation session on Windows, PostgreSQL 17.12, Chrome 158.0.8127.108, backend on `127.0.0.1:8000`, production frontend on `127.0.0.1:3000`. Logs are under `tmp/remediation/`.

---

## 1. Backend

```powershell
cd backend; $env:ENVIRONMENT="development"
.\.venv\Scripts\python.exe -m pytest -q
```

| Metric | Result |
|---|---|
| Passed | **153** |
| Failed | **0** |
| Skipped | **5** |
| Exit code | **0** |
| Duration | 143.88 s (16:51:09 → 16:53:47) |
| Log | `tmp/remediation/backend_pytest.log` |

Skip accounting (none counted as passes):

| Skip | Reason |
|---|---|
| `test_postgres_integration.py` (1) | opt-in; executed separately (12/12) |
| `test_schema_readiness.py` (1) | opt-in PostgreSQL matrix; executed separately (8/8) |
| `test_ai_live.py` (3) | **BLOCKED** — no local Ollama provider; paid AI prohibited |

## 2. PostgreSQL 17

| Suite | Result | Exit | Log |
|---|---|---|---|
| Integration (`jobpilot_validation_test`) | **12 passed / 0 failed** (17.88 s) | 0 | `pg_integration.log` |
| Schema-readiness matrix (disposable `*_test` DBs) | **8 passed / 0 failed** (139.17 s) | 0 | `schema_matrix.log` |
| Persistence harness (seed → restart → verify) | **45 + 18 passed / 0 failed** | 0 | `pg_harness.log` |

The persistence harness restarted the backend between phases and re-verified user, profile, preferences, résumé, job, saved job, application, status, submission date, reviewed flag, events, analytics and the Alembic revision.

## 3. Frontend

| Check | Result | Exit | Log |
|---|---|---|---|
| Production build (`next build`) | 14 routes emitted | **0** | `frontend_build.log` |
| ESLint `--max-warnings=0` | 0 warnings | **0** | `frontend_lint.log` |
| TypeScript `tsc --noEmit` | 0 errors | **0** | `frontend_lint.log` |

## 4. Chrome 158 — expired-session acceptance

| Test | Result |
|---|---|
| Isolated expired-session probe, 20 consecutive iterations | **20/20**, exit 0 (`s04_20x.json`) |
| Authentication lifecycle suite (10 cases) | **10/10**, exit 0 (`auth_lifecycle.json`) |

## 5. Chrome 158 — three consecutive full E2E suites

```powershell
node scripts\e2e_release_gate.mjs   # run 1..3, sequentially
```

| Run | Passed | Failed | Exit | Started | Ended | Artifacts |
|---|---:|---:|---:|---|---|---|
| 1 | **32** | 0 | **0** | 16:44:42 | 16:45:53 | `tmp/e2e/2026-12-08T11-14-43-698Z` |
| 2 | **32** | 0 | **0** | 16:45:54 | 16:47:17 | `tmp/e2e/2026-12-08T11-15-55-474Z` |
| 3 | **32** | 0 | **0** | 16:47:17 | 16:48:43 | `tmp/e2e/2026-12-08T11-17-18-764Z` |

Zero skipped critical checks, zero unexpected failures, each run fixed at 32/32 including `S04`. Logs: `tmp/remediation/e2e_run_{1,2,3}.log`; summary: `e2e_3x_summary.json`.

Coverage in each run: Chrome-only enforcement, registration, dashboard, résumé upload/parse/sections, profile, preferences, job search, job match, save, saved-only view, application creation, confirmation gate (disabled before review **and** while unticked), authorized submission, status update, analytics, refresh persistence, logout, re-login persistence, responsive viewport, invalid credentials, unauthorized redirect, expired-token redirect, network-failure error state, duplicate application, duplicate submission, and the diagnostic checks (0 unexpected console/page/server errors, no unexpected failed requests).

## 6. Security

| Check | Result |
|---|---|
| Automated HTTP security probe | **23/23 passed**, exit 0 (`security_probe.log`) |
| Supplementary probes | résumé upload 201; cross-user résumé read/download 404; fake PDF magic 400; >10 MB 413; bcrypt `$2b$` 60 chars (`security_extra.log`) |
| Production fail-closed guards | short secret, wildcard CORS, missing encryption keys → all abort (exit 1) |
| npm audit (`--omit=dev`) | 0 vulnerabilities |
| pip-audit | 0 known vulnerabilities (85 deps) |
| `pip check` | clean |

## 7. Extension

| Check | Result |
|---|---|
| Build (`tsc && build.mjs`) | exit **0** |
| Rebuild reproducibility | **0 of 15** dist files changed |
| Version | 3.1.0 (unchanged) |

Chrome load verification of the new artifact is recorded in `05_RELEASE_ARCHIVE_VALIDATION.md`.

## 8. Not tested / blocked / not applicable

| Item | Classification |
|---|---|
| Live AI inference (3 tests) | **BLOCKED** — no Ollama; paid AI prohibited |
| Live third-party job discovery | Not tested this session (external dependency) |
| Hosted deployment | Not performed; no hosted environment contacted |
| Multi-tab cross-browser | Chrome only (two tabs covered); other browsers not applicable to this release |
| Frontend component unit tests | Not available in the repository (build + lint + tsc + E2E only) |

## 9. Acceptance against the phase gates

| Gate | Result |
|---|---|
| Expired session 20/20 | **PASS** |
| Three consecutive full E2E | **PASS** (32/32 × 3, exit 0) |
| Database readiness 200/503 | **PASS** (8/8 matrix) |
| PostgreSQL migration + persistence | **PASS** |
| Backend tests | **PASS** |
| Frontend build / ESLint / TypeScript | **PASS** |
| Security no critical/high | **PASS** |
| Extension Chrome load | pending final artifact check (Phase 4) |
