# 13 — BACKEND REGRESSION (3.3.0)

## Commands

`cd backend; ENVIRONMENT=development .\.venv\Scripts\python.exe -m pytest -q`

## Final result

| Metric | Value |
|---|---|
| Passed | **172** |
| Failed | **0** |
| Skipped | **5** |
| Duration | ~109 s |
| Exit | **0** |

Baseline was 157 passed; 3.3.0 adds 15 tests:

| New tests | Count | Result |
|---|---|---|
| `test_security_33.py` (docs gating, fail-closed rate limit) | 5 | pass |
| `test_job_dedupe.py` (engine, labelled precision/recall) | 6 | pass |
| `test_job_dedupe_api.py` (endpoint evidence) | 2 | pass |
| `test_resume_compare.py` (diff + ownership) | 2 | pass |

## Fixture change (test isolation only)

The test suite generates many registrations from one IP; the shared 300 s limiter caused a false 429 between tests. Added `rate_limit.reset_state()` and an autouse fixture clearing memory state per test. Production behaviour is unchanged; Redis state is untouched.

## Skips (not counted as passes)

2 opt-in PostgreSQL modules (executed separately in prior phases) and 3 live-AI tests (executed 3/3 in the previous phase; unchanged code).

## Classification

**Implemented:** new tests. **Tested/Passed:** 172. **Not executed:** live AI re-run this phase.
