# 09 — BACKEND REGRESSION (3.4.0)

Command: `cd backend; ENVIRONMENT=development .\.venv\Scripts\python.exe -m pytest -q`

| Metric | Value |
|---|---|
| Passed | **174** |
| Failed | **0** |
| Skipped | **5** |
| Exit | **0** |

Baseline 3.3.0 was 172 passed; 3.4.0 adds 2 mock-interview tests (full workflow + ownership/validation). Scheduler/digest tests (`test_scheduler_tasks.py`, 9 tests) also passed, confirming alert-digest idempotency.

Skipped: 2 opt-in PostgreSQL modules (executed in earlier phases) and 3 live-AI tests (executed 3/3 previously; AI code unchanged).

Hydration-related test fix is web-only and documented in `10`.
