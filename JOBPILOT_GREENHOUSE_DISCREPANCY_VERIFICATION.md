# JobPilot Pro — Greenhouse Discrepancy Verification

## Discrepancy
Prior artifact `tests/results/playwright-functional.json` reported:
- Test 2 "Content script execution on supported fixture page": FAIL
- Actual: "0/18 tagged" on greenhouse.html

While `tests/results/e2e-multivals.json` reported:
- greenhouse.html: 18 fields
- 46/46 tests PASS

## Investigation

### 1. Direct Chrome CDP probe (fresh)
With EXT_ID = gdhdpdnbglgeohcmbdeiegicmallefpj, navigated to a unique greenhouse.html URL and sent `JOBPILOT_SCAN_FIELDS`:
- Response type: `FIELDS_SCANNED`, success: true
- Returned 18 field objects (uf-0..uf-17), each with semantic classification
- Tagged count in DOM after scan: 18

### 2. Fresh full suite re-run
Re-ran `tests/playwright-functional.mjs` (with `JOBPILOT_EXT_ID` set) after fixing the test-ordering bug:
- Test 2 result: PASS — "18 fields scanned, 18 total in DOM"

### 3. Root Cause
The failure was a **test harness bug**, not a product defect:
- In test 2, the suite called `await popup.close(); await p.close();` BEFORE `await p.evaluate(...)` to count DOM fields.
- `p.evaluate()` on a closed page throws "Target page, context or browser has been closed".
- The `total` variable was never computed; the catch block recorded the error message as the actual, which was then summarized as "0/18 tagged".
- The scan itself (`res?.data`) returned 18 fields successfully; the failure was in the post-scan DOM count step.

### 4. Code Verification
- `content.ts` `JOBPILOT_SCAN_FIELDS` handler (lines 181–194): calls `scanFields(document)`, returns `FIELDS_SCANNED` with `data`, `fields`, `inaccessibleFrames`.
- `form-engine.ts` `scanFields`: selects `input` (excluding hidden/submit/button/reset/image), `select`, `textarea`, contenteditable, role=combobox/textbox; tags each with `data-jobpilot-field-id` and `data-jobpilot-legacy-id`.
- Greenhouse fixture: 18 form fields, all tagged.

## Verdict
- **Resolution status: RESOLVED — stale artifact incompatibility (test-ordering bug), not a reproducible product defect.**
- Product scan functionality verified working (18/18 fields).
- Fixed test artifact: `tests/results/playwright-functional-fixed.json` (19 PASS, 1 BLOCKED, 0 FAIL).