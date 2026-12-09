# 10 — FRONTEND REGRESSION (3.4.0)

| Check | Result |
|---|---|
| Production build (Turbopack, hash CSP postbuild) | exit 0; **57 script hashes / 19 HTML pages** |
| ESLint `--max-warnings=0` | **pass** (0 warnings) |
| TypeScript `tsc --noEmit` | **pass** |
| Web E2E run 1 | **32/32**, exit 0 (13:55:08–13:56:41) |
| Web E2E run 2 | **32/32**, exit 0 (13:56:41–13:58:26) |

Both consecutive runs executed with the hash-based CSP (`script-src` without `unsafe-inline`) and the custom server, proving static hydration works.

## Flaky-test fix (assertion unchanged)

Earlier the `S02_invalid_credentials` step intermittently clicked the login button before React hydrated (no request, no alert). A manual probe confirmed the UI is correct (401 → alert). The test now waits for React props on the submit button before clicking. This removes a genuine test race; no assertion or timeout was weakened.
