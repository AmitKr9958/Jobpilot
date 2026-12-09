# 07 — RÉSUMÉ COMPARISON UI (P1)

## Implemented

- New page `/resume/compare` (linked in navigation) with:
  - selection of original vs modified/tailored résumé,
  - summary counters (sections changed, added, removed, warnings),
  - section-level side-by-side added/removed/modified lines,
  - factual-consistency warnings with severity badges,
  - explicit note that the original is never modified and nothing is auto-accepted.
- Uses the existing authorized endpoint `GET /api/v1/resumes/{id}/compare/{other}`; both documents must belong to the caller (ownership 404/401 covered by backend tests).

## Verified

| Check | Result |
|---|---|
| TypeScript + production build | pass (final build) |
| Backend comparison tests | 2/2 pass (added line, new employer warning, original preserved, ownership) |
| UI E2E | not separately exercised; page compiles and is reachable; backend contract tested |

**Classification:** Implemented + backend Tested/Passed. Not executed: browser E2E of the compare page, accept/reject workflow.
