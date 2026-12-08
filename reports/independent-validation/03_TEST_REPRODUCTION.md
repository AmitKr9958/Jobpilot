# 03 — INDEPENDENT TEST REPRODUCTION

**Principle:** every number below comes from a command executed in this audit, with its exit code and log path. Reported figures are compared, not trusted.

Environment: PostgreSQL 17.12 (`postgresql-x64-17`), backend `uvicorn` on `127.0.0.1:8000`, frontend production server on `127.0.0.1:3000`, Google Chrome 158.0.8127.108.

---

## 1. Backend test suite

```powershell
cd backend
$env:ENVIRONMENT="development"
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

| Metric | Independently observed |
|---|---|
| Start / end | 2026-12-08 14:32:00 → 14:35:31 |
| Duration | 172.72 s |
| Outcome | **153 passed, 4 skipped, 0 failed** |
| Exit code | **0** |
| Log | `tmp/audit-independent/backend_pytest.log` |

**Claim reproduced exactly.** Collection accounting:

- `--collect-only` reports **156 tests**.
- 3 of those are `test_ai_live.py` cases that skip (no Ollama) → 153 passed + 3 skipped.
- 1 additional module-level skip (`test_postgres_integration.py`) is reported by pytest as one skipped item, because the module is excluded at collection when `RUN_POSTGRES_TESTS` is unset.
- Therefore 153 + 3 + 1 = the reported **4 skipped**.

Coverage areas confirmed present in the suite (by file): authentication, authorization/security hardening, users/profile/preferences, jobs/discovery, matching, résumé upload, analytics, product workflow, regressions, scheduler tasks, production-hardening P0, AI proxy/contract/resilience/parsing.

## 2. PostgreSQL integration suite — including a failed first attempt worth recording

**Attempt 1 (rejected by the test's own safety guard):**

```powershell
createdb jobpilot_audit_pg
$env:DATABASE_URL="…/jobpilot_audit_pg"; $env:RUN_POSTGRES_TESTS="1"
pytest app/tests/test_postgres_integration.py -q
```
Result: **1 skipped, exit 5** — the module refuses to run because the database name is neither `jobpilot_test`/`jobpilot_ci` nor `*_test`. This is correct, protective behaviour (it protects developer databases) and is recorded so the skip cannot be mistaken for a pass.

**Attempt 2 (compliant disposable database):**

```powershell
createdb jobpilot_validation_test
$env:DATABASE_URL="postgresql+psycopg2://jobpilot_test:***@127.0.0.1:5432/jobpilot_validation_test"
$env:RUN_POSTGRES_TESTS="1"; $env:ENVIRONMENT="test"
pytest app/tests/test_postgres_integration.py -q
```

| Metric | Independently observed |
|---|---|
| Start / end | 14:35:59 → 14:36:27 |
| Duration | 17.06 s |
| Outcome | **12 passed, 0 failed** |
| Exit code | **0** |
| Log | `tmp/audit-independent/pg_integration.log` |

**Claim reproduced exactly.** Note the module drops and recreates all tables in the target database — it ran only against a disposable database created for this audit. The developer database `jobpilot` was never touched.

## 3. PostgreSQL persistence harness (seed + backend restart + verify)

```powershell
powershell -File scripts\run_pg_e2e_harness.ps1
```

| Metric | Independently observed |
|---|---|
| Outcome | **45 seed passed / 0 failed; 18 verify passed / 0 failed** |
| Exit code | **0** (both phase exits 0) |
| Alembic at run | `e3f7a9c1b204` (head) |
| Log | `tmp/audit-independent/pg_harness_repro.log` |
| Summary | `tmp/pg_verify/harness_summary.json` (generated 2026-12-08T09:20:01Z) |

The harness genuinely restarts the backend process between phases; the log records `stopped PID …`, `started backend PID …`, then all 18 post-restart assertions passing (user, profile, preferences, résumé, job, saved job, application, status, submission date, reviewed flag, events, analytics, SQL rows, Alembic revision).

**Claim reproduced exactly.**

## 4. Frontend production build

```powershell
cd frontend
$env:NEXT_PUBLIC_API_URL="http://127.0.0.1:8000"
$env:ALLOW_INSECURE_LOCAL_API="true"; $env:NEXT_TELEMETRY_DISABLED="1"
npm run build
```

| Metric | Independently observed |
|---|---|
| Start / end | 14:45:35 → 14:47:48 |
| Duration | 133 s |
| Outcome | compiled successfully, 14 routes emitted |
| Exit code | **0** |
| Log | `tmp/audit-independent/frontend_build.log` |

## 5. Frontend ESLint + TypeScript

```powershell
cd frontend
npm run lint          # eslint . --max-warnings=0 && tsc --noEmit
```

| Metric | Independently observed |
|---|---|
| Start / end | 14:49:15 → 14:51:03 |
| Duration | 108 s |
| Outcome | **0 errors, 0 warnings** |
| Exit code | **0** |
| Log | `tmp/audit-independent/frontend_lint.log` |

## 6. Chrome 158 E2E — claim **not** reproduced

```powershell
node scripts\e2e_release_gate.mjs
```

| Metric | Reported | Independently observed |
|---|---|---|
| Checks passed | 32 | **31** |
| Checks failed | 0 | **1** |
| Exit code | 0 | **1** |
| Start / end | — | 14:37:03 → 14:38:42 (99 s) |
| Log / artifacts | — | `tmp/audit-independent/e2e_reproduction.log`, `tmp/e2e/2026-12-08T09-07-05-899Z/` |

Failing check:

```
[FAIL] S04_expired_token_redirects :: expected reason=expired, got
        http://127.0.0.1:3000/login?next=%2Foverview
```

Everything else passed, including registration, login, dashboard, résumé upload/parse/sections, preferences, job search, match scoring, saved jobs, application creation, the confirmation gate, authorized submission, status update, analytics, refresh persistence, logout, re-login persistence, responsive viewport, invalid credentials, unauthorized redirect, network-failure handling, duplicate application and duplicate submission, and the zero-unexpected-console/page/server-error checks.

### 6.1 Is `S04` flaky? Isolated reproduction, 10 iterations

```powershell
node tmp\audit-independent\s04_probe.mjs     # fresh context per iteration
```

| Outcome | Count |
|---|---:|
| `/login?reason=expired&next=%2Foverview` | **9** |
| `/login?next=%2Foverview` (reason lost) | **1** |

Token was cleared from `sessionStorage` in **10/10** iterations, including the failing one.

**Conclusion:** the expired-session redirect is **non-deterministic** (~10% failure). The security property (session cleared, access denied) holds every time; the *reason marker / user messaging* is racy. The previously reported `32/32` is therefore **not reliably reproducible**, and the release gate has a real flake that must be fixed before it can be trusted as a pass/fail signal.

Evidence: `tmp/audit-independent/s04_probe.json`.

## 7. Chrome extension build reproducibility

```powershell
cd apps\extension
npm run build      # tsc && node build.mjs
```

| Metric | Independently observed |
|---|---|
| Exit code | **0** (`tsc` 0, `build.mjs` 0) |
| Files changed in `dist/` after rebuild | **0 of 15** (byte-identical) |
| Manifest version in rebuilt dist | 3.1.0 |

## 8. Chrome extension loadability

Verified with Chrome 158 through `Extensions.loadUnpacked` (see `02_RELEASE_ARCHIVE_INTEGRITY.md` §6): extension loaded, `background.js` MV3 service worker running.

## 9. Dependency and supply-chain audits

| Command | Result | Exit |
|---|---|---|
| `npm audit --omit=dev` (frontend) | **0** vulnerabilities across 60 prod deps (0 critical/high/moderate/low) | 0 |
| `python -m pip_audit` | **85 dependencies, 0 with known vulnerabilities** | 0 |
| `python -m pip check` | No broken requirements | 0 |

## 10. Independent security probe (HTTP)

23 checks executed against the running stack; **23 passed / 0 failed**. Detail in `06_SECURITY_REASSESSMENT.md`; raw evidence `tmp/audit-independent/security_probe.json`.

## 11. Production guard checks (fail-closed)

| Scenario | Result |
|---|---|
| `ENVIRONMENT=production` + short `SECRET_KEY` | Import aborts (ValidationError), exit 1 |
| `ENVIRONMENT=production` + strong key + wildcard CORS | Import aborts (RuntimeError), exit 1 |
| `ENVIRONMENT=production` + explicit CORS, missing encryption keys | Import aborts (EncryptionConfigError), exit 1 |

## 12. Reproduction summary

| Suite | Reported | Reproduced | Verdict |
|---|---|---|---|
| Backend pytest | 153 passed / 4 skipped | 153 / 4, exit 0 | **PASS** |
| PostgreSQL integration | 12 passed | 12, exit 0 | **PASS** |
| PostgreSQL persistence | 45 + 18 | 45 + 18, exit 0 | **PASS** |
| Frontend build | Passed | exit 0 | **PASS** |
| ESLint | Passed | 0 warnings, exit 0 | **PASS** |
| TypeScript | Passed | exit 0 | **PASS** |
| Chrome E2E | 32/32 | **31/32, exit 1** | **FAIL (flaky S04)** |
| Extension MV3 build | Passed | exit 0, byte-identical | **PASS** |
| npm / pip audits | 0 / 0 | 0 / 0 | **PASS** |

Nine of ten claims reproduce. The E2E claim does not, and the failure is a genuine product-level non-determinism rather than a test-environment artefact.
