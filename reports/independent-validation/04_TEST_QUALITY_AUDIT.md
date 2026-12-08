# 04 — TEST QUALITY AND ANTI-BYPASS AUDIT

**Question:** could the reported green results have been produced without exercising real behaviour? **Answer: no for the backend/PostgreSQL suites; the Chrome suite is genuine but not deterministic.**

---

## 1. Static audit of test code

| Pattern searched | Result |
|---|---|
| `pytest.mark.xfail` / `xfail` | **none** |
| `pytest.mark.skip` / `pytest.skip` | 2 locations only (see §2) |
| `assert True`, `assert 1`, empty assertions | **none found** |
| Bare `except Exception: pass` around assertions | **none found** |
| Disabled/broad assertions | none found |
| Conditional test execution | only the two legitimate opt-ins |
| Tests that always return success | none found |
| Playwright `route.fulfill` (fake responses) | **none** — only one deliberate `route.abort` to test the error state |
| Playwright direct HTTP/DB access | **none** — the suite never calls the API directly and never touches PostgreSQL |
| Hardcoded expected responses in E2E | none; every assertion reads rendered DOM or a real response |

## 2. The two skip mechanisms — individual investigation (as required)

1. **`backend/app/tests/test_ai_live.py`** — `pytestmark = pytest.mark.skipif(...)` when `RUN_AI_LIVE` is unset or Ollama is unreachable. **BLOCKED**, correctly skipped; not counted as passing. Three tests.
2. **`backend/app/tests/test_postgres_integration.py`** — module-level `pytest.skip` unless `RUN_POSTGRES_TESTS=1` **and** the target database name is `jobpilot_test`, `jobpilot_ci`, or `*_test`. **Was executed separately** (12 passed) against a disposable database. The guard also fired during this audit when I pointed it at `jobpilot_audit_pg`; it refused to run (exit 5) — protective behaviour, not a bypass.

No other skip, xfail, or conditional execution exists in the backend suite.

## 3. Mocking analysis

| Area | Mocked? | Assessment |
|---|---|---|
| Database in the default suite | Dependency-overridden to **in-memory SQLite** (`conftest.py`) | Legitimate unit isolation; **not** counted as PostgreSQL integration. The PG module and harness provide the real-database evidence. |
| Database in `test_postgres_integration.py` | Overridden to a **real PostgreSQL engine** (`jobpilot_*_test`) | Real SQL, real constraints, real transactions. Caveat: it injects its own engine rather than the app's configured engine, so connection-pool configuration of the running app is not what is tested. |
| AI provider | `monkeypatch` of `_chat` / `_log_usage` in `test_ai_contract.py` | Declared contract tests of parsing/fallback. They are **not** live AI tests and must not be read as such. |
| Extension tests | `tests/mock_backend.py` used by several extension scripts | Extension suite is **not part of the release gate** and was not run in this audit. |
| Everything else | No mocks | — |

## 4. Does the E2E suite represent real browser interactions?

**Yes.** Static instrumentation of `scripts/e2e_release_gate.mjs`:

| Interaction | Count |
|---|---:|
| `.click()` | 19 |
| `.fill()` | 18 |
| `.check()` (confirmation checkbox) | 1 |
| `.selectOption()` (status change) | 1 |
| `setInputFiles()` (real résumé upload) | 1 |
| `waitForURL()` | 5 |
| `getByRole()` locators | 32 |

The suite launches an explicit Google Chrome binary, drives the production Next.js build, and every assertion is against rendered DOM state, navigation, or the browser's own network/console signals. Database effects are then independently proven by the PostgreSQL harness (direct SQL), not by the browser test.

It also genuinely verifies the security-critical gate by asserting the button is **disabled** before review and **disabled again** while the confirmation checkbox is unticked, then enabled only after both.

## 5. Where the suite can mislead (real findings)

| ID | Severity | Issue |
|---|---|---|
| Q-1 | **High** | `S04` (expired-session redirect) is flaky: 1 failure in a full run, and 1 in 10 isolated iterations. A green run does not prove the expired-session flow works, and a red run may be dismissed as flake. Root cause is a timing race between bootstrap expiry handling and in-flight 401 handling; the session is always cleared, but the `reason=expired` marker is sometimes lost. |
| Q-2 | Medium | `J08_job_search` asserts `0 < reported < 25`. It silently depends on the seed dataset having fewer than 25 matches and more than 0. On a small or differently seeded database the assertion is meaningless or fails spuriously. |
| Q-3 | Medium | `S06` (duplicate application) assumes the tracked job is still present on the first page of the "newest" registry. Dataset changes can make it click the wrong job. |
| Q-4 | Low | `D05_only_expected_noise` asserts that at least one expected noise entry exists. It cannot produce a false pass, but it fails if the optional companion happens to be running or fewer navigations occur. |
| Q-5 | Low | No frontend unit/component tests exist (`package.json` has no test script). "Frontend tests" means build + ESLint + `tsc` only; UI logic is covered solely by E2E. |
| Q-6 | Informational | One extension check is hardcoded to report "extension id not found; skipping page tests" (`apps/extension/tests/integration.mjs:181`). It is outside the release gate, but it is the kind of skip-as-result pattern to avoid. |
| Q-7 | Informational | `test_postgres_integration.py` inserts a `SavedJob` directly through the ORM (line ~317) to prove user isolation. That is legitimate for a DB-isolation assertion, but it is not an API workflow test; the API-level coverage comes from the harness. |
| Q-8 | Informational | The PG harness and the PG pytest module promote a fixture user to `admin` via direct SQL. Necessary to exercise admin-only ingestion; clearly scoped to a disposable database. |

## 6. Feature → layer coverage matrix

Legend: **PASS** = independently exercised in this audit; **BLOCKED** = cannot run without an external service; **NOT TESTED** = no coverage in the executed suites.

| Feature | Frontend | Backend | PostgreSQL | Browser E2E |
|---|---|---|---|---|
| Registration | PASS (`J02`) | PASS (pytest + probe) | PASS (`sql_user_row`) | PASS |
| Login | PASS (`J19`, `S02`) | PASS (pytest) | PASS (`login_after_restart`) | PASS |
| Preferences | PASS (`J07`) | PASS (pytest) | PASS (`sql_preferences_row`) | PASS |
| Resume upload/parse | PASS (`J04`, `J06`) | PASS (`test_resume_upload`) | PASS (`sql_resume_row`, sections) | PASS |
| Resume AI tailoring | — | BLOCKED (no Ollama) | — | NOT TESTED |
| Job search (registry) | PASS (`J08`) | PASS (`test_job_discovery`) | PASS (`job_search_*`) | PASS |
| Live job discovery | — | NOT TESTED (third-party feeds) | — | NOT TESTED |
| Job matching | PASS (`J09`) | PASS (`test_match`) | PASS (`sql_match_score_row`) | PASS |
| Saved jobs | PASS (`J10`, `J11`) | PASS (pytest) | PASS (create/list/unique) | PASS |
| Applications | PASS (`J12`–`J15`) | PASS (`test_product_workflow`) | PASS (create/review/submit/status/events) | PASS |
| Human-confirmation gate | PASS (`J13`, `S07`) | PASS (409/403 probes) | PASS (`authorized_submission`) | PASS |
| Analytics | PASS (`J03`, `J16`) | PASS (`test_analytics`) | PASS (survives restart) | PASS |
| Notifications | **NOT TESTED** (no dedicated UI page) | PASS (`notifications_read`) | — | **NOT TESTED** |
| Extension | PASS (load + SW) | — | — | NOT TESTED (functional suite not run) |

## 7. Anti-bypass verdict

- The backend, PostgreSQL and harness results **cannot** be false positives: they assert on HTTP status, persisted rows, constraints and post-restart reads.
- The Chrome suite **is** a real end-to-end suite, but its result is currently **non-deterministic** (`Q-1`), so a single green run is not reliable evidence for the expired-session requirement.
- No test was weakened, skipped, or mocked in a way that inflates the reported pass counts — with the single caveat that the previously reported `32/32` was an unreproducible green.
