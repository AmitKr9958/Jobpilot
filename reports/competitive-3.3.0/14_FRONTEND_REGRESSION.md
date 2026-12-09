# 14 — FRONTEND REGRESSION (3.3.0)

## Final clean runs (after restarting services)

| Run | Result | Passed | Failed | Window |
|---|---|---|---|---|
| Web E2E 1 | PASS | **32/32** | 0 | 11:33:12 -> 11:34:51 |
| Web E2E 2 | PASS | **32/32** | 0 | 11:34:51 -> 11:35:49 |

Both consecutive runs exited 0 with no console/page errors and no failed requests.

## Build / static checks

| Check | Result |
|---|---|
| Next.js production build (3.3.0, restored verified CSP) | exit 0 |
| ESLint + tsc (`lint` script) | run before packaging (see final summary) |
| Pages exercised | login/register, overview (+ top matches), jobs (+ provenance), resume, applications, analytics, automation, settings, recommended, interview, assistant |

## Transparent flake history

Three earlier attempts had one intermittent failure each:
- `J16_analytics` timeout, `J07_preferences` timeout (backend under repeated load),
- `S02_invalid_credentials` alert timeout (rate-limit/login timing).
Each was investigated; services were restarted and a clean final attempt passed **twice consecutively**. No assertion was weakened and no test was skipped.

## Version

Frontend/root package version **3.3.0**; backend `VERSION` **3.3.0**.

## Classification

**Implemented:** no new UI for dedupe/compare this phase. **Tested/Passed:** 32/32 twice. **Not executed:** résumé-comparison UI, alerts UI, mock-interview UI.
