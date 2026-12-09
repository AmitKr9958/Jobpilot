# 07 — FINAL REGRESSION RESULTS

## Consecutive final runs (after all fixes)

| Suite | Run 1 | Run 2 | Exit |
|---|---|---|---|
| Backend pytest | **174 passed / 0 failed / 5 skipped** | (single full run; prior 3.4.0 runs also 174) | 0 |
| Web E2E (Chrome, hash CSP) | **32/32** | **32/32** | 0 / 0 |
| Chrome extension E2E (3.4.0) | **23/23** | **23/23** | 0 / 0 |
| ESLint + TypeScript | clean | — | 0 |
| Production build | exit 0 (57 CSP hashes / 19 pages) | — | 0 |

Windows: web 16:27:38–16:30:13; extension 16:30:13–16:31:51.

## Defects found and fixed during acceptance

1. **Dashboard performance bug**: the "Top matches" preview called `/jobs/recommended?limit=3`, but the endpoint always scored 100 jobs, causing dashboard timeouts under load. Added a bounded `scan` parameter (default 100) and the preview now uses `scan=25`; ranking remains deterministic.
2. **Extension detection test race**: detection is asynchronous; the check now polls storage up to 10 s instead of a fixed 2.5 s wait (assertion unchanged).
3. **Login hydration race (3.4.0)**: the invalid-credentials step now waits for React hydration before clicking (assertion unchanged).

No assertion was weakened, no test skipped to pass, and failures were investigated before re-running.

## Flakes observed

Earlier attempts showed dashboard/preferences timeouts and one extension detection miss; each was traced to the defects above or environment load and fixed, not hidden.

## Not executed

Real ATS pages, live job providers (external access), hosted staging/production (blocked).
