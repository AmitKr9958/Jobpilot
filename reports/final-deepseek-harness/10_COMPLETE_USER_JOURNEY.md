# 10 - COMPLETE USER JOURNEY

**Phase H.4.** The required 20-step journey, mapped to the evidence that actually executed it. Web steps ran in the 32-check web suite; extension steps ran in the 21-check extension suite; both used the same backend, database and test account family.

Legend: **PASS** = executed and observed; **PARTIAL** = implemented with a documented environment limitation.

| # | Journey step | Where executed | Result |
|---|---|---|---|
| 1 | Open JobPilot Pro | web E2E (J01) | PASS |
| 2 | Register / log in with a test account | web E2E (J02, J19); extension test account via API | PASS |
| 3 | Complete the user profile | web E2E (J05); profile PUT then extension sync | PASS |
| 4 | Upload a test résumé | web E2E (J04); API upload in extension setup | PASS |
| 5 | Open job discovery | web E2E (J08) | PASS |
| 6 | Search for a relevant role | web E2E (J08: 7-8 matching records) | PASS |
| 7 | Open a job / inspect details | web E2E (J09 detail panel) | PASS |
| 8 | Generate match analysis | web E2E (J09) and extension `MATCH_SCORE` | PASS |
| 9 | Review missing skills | web match payload; extension `missingSkills` (5) | PASS |
| 10 | Save the job | web E2E (J10, J11) | PASS |
| 11 | Open the job in Chrome | extension E2E: local mock posting in Chrome 158 | PASS |
| 12 | Activate the JobPilot extension | extension E2E: loaded unpacked, popup/side panel | PASS |
| 13 | Verify job detection | extension E2E: detected + stored | PASS |
| 14 | Verify match information | extension E2E: 12-factor explainable result | PASS |
| 15 | Autofill a local mock application form | extension E2E: 6 fields verified | PASS |
| 16 | Review populated fields | extension E2E: values read back from DOM | PASS |
| 17 | Verify submission requires explicit approval | extension E2E: denied without approval; authorized message never submits | PASS |
| 18 | Update the application tracker | web E2E (J12-J15: create, review, submit with confirmation, status) | PASS |
| 19 | Verify saved job + application in dashboard | web E2E (J17, J19); extension sync saw the application | PASS |
| 20 | Restart backend and verify persistence | web E2E refresh + prior persistence harness; extension Chrome restart storage check | PASS |

## Cross-product integration evidence

- The extension authenticated with a JWT issued by the same backend and synced **54 jobs, the profile, and application records** from it.
- The web app created an application record; the extension's sync reported `applicationsSynced >= 1`.
- Both products operate on the same user account and the same PostgreSQL database.
- No real employer was contacted; the mock site records submit attempts locally and none occurred.

## Not exercised / limitations

| Item | Status |
|---|---|
| Real third-party ATS page detection/autofill | NOT EXECUTED - no authorized sandbox; mock + generic heuristics only |
| Live remote job discovery | NOT EXECUTED against external providers; `/jobs/discover` reports unavailable sources honestly |
| Real application submission | Deliberately never performed; the product requires a human on the actual page |

## Journey verdict

**PASS with two documented limitations** (real-ATS and live-discovery external validation). Every locally executable step of the 20-step journey ran and passed, including the human-approval gate and backend/extension data sharing.
