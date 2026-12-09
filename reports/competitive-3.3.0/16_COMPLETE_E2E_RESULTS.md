# 16 — COMPLETE E2E RESULTS (3.3.0)

## Acceptance requirement: critical suites twice consecutively

| Suite | Run 1 | Run 2 | Consecutive | Exit |
|---|---|---|---|---|
| Backend pytest | 172 passed | n/a (single run) | n/a | 0 |
| Web E2E | 32/32 | 32/32 | **YES** | 0/0 |
| Extension E2E | 23/23 | 23/23 | **YES** | 0/0 |
| New pages (3.2.0 suite) | not re-run this phase | — | — | — |

Final clean windows: web 11:33:12-11:35:49; extension 11:35:49-11:36:58.

## Full user journey preserved

Register -> login -> profile -> résumé -> discovery -> matching -> save -> track -> confirm/submit gate -> status -> analytics -> persistence, plus extension detect/match/autofill/approval/restart.

## Evidence files

`tmp/33-web-attempt-{1,2}.log`, `tmp/33-ext-attempt-{1,2}.log`, `tmp/33-backend-pytest3.log`, `tmp/e2e/<run>/`.

## Skips / not executed

- 5 backend skips (opt-in PostgreSQL + live AI; executed separately in prior phases).
- Real ATS pages, live providers, hosted staging: blocked.

## Classification

**Passed:** final consecutive runs. **Disclosed:** earlier flaky attempts (see 14/15); no weakening.
