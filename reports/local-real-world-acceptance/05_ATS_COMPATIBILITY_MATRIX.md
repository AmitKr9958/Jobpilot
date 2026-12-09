# 05 — ATS COMPATIBILITY MATRIX

**Real third-party ATS forms were NOT tested.** Automating live employer application forms requires explicit authorization and appropriate test tenants; public ATS hosts returned 403/308/404 on their root endpoints and no authorized demo forms were available. No CAPTCHA/anti-bot control was bypassed, and no real application was submitted.

| Platform | Real form tested | Result |
|---|---|---|
| Local mock career page (`127.0.0.1:8099`) | YES | **PASS** — detection, extraction, 6 fields autofilled and verified, sensitive fields withheld, 0 submissions |
| Greenhouse | NO | **NOT TESTED** (no authorized test tenant) |
| Lever | NO | **NOT TESTED** |
| Ashby | NO | **NOT TESTED** |
| Workday | NO | **NOT TESTED** |
| SmartRecruiters | NO | **NOT TESTED** |
| iCIMS | NO | **NOT TESTED** |
| Taleo | NO | **NOT TESTED** |
| SuccessFactors | NO | **NOT TESTED** |
| Company career page (real employer) | NO | **NOT TESTED** |

## What the mock run proves (and does not)

Proves: generic page detection, labeled/field-attribute mapping, confidence-based withholding, no auto-submit, approval gate.
Does **not** prove: provider-specific DOM handling, multi-step forms, résumé upload widgets, custom dropdowns/questions on real ATS pages.

**No universal compatibility claim is made.**
