# 12 — COMPLETE E2E RESULTS (3.4.0)

| Suite | Run 1 | Run 2 | Consecutive | Exit |
|---|---|---|---|---|
| Web E2E (hash CSP) | 32/32 | 32/32 | **YES** | 0/0 |
| Extension E2E (3.4.0) | 23/23 | 23/23 | **YES** | 0/0 |
| Backend pytest | 174 passed / 5 skipped | n/a | single full run | 0 |

Window: web 13:55:08–13:58:26; extension 13:46:56–13:48:26 (both after the final backend and frontend restart).

Evidence: `tmp/34-web-e2e-{1,2}.log`, `tmp/34-ext-e2e-{1,2}.log`, `tmp/34-backend-pytest.log`, `tmp/e2e/<run>/`.

Not executed: real ATS pages, live job providers, hosted staging (blocked).
