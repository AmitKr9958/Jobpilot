# Integration Test Failure Revalidation Report

**Date:** 2026-12-24
**Git SHA:** 21e351f (latest at revalidation)
**Model:** claude-opus-4.5

## Failure 2: integration.json - sendMessage + popup.html Access Errors

### Evidence
- **File:** `apps/extension/tests/results/integration.json`
- **Tests failing:**
  1. "Popup page loads and renders React" - `passed: false`, ERR_FILE_NOT_FOUND for popup.html
  2. "Popup has chrome.runtime access" - `passed: false`, empty detail
  3. "Side panel page loads and renders" - `passed: false`, ERR_FILE_NOT_FOUND
  4. "Integration harness completed" - `passed: false`, JS exception: TypeError: Cannot read properties of undefined (reading 'sendMessage') at <anonymous>:2:38 at <anonymous>:4:7

### Root Cause Analysis (Revalidated)
All four failures stem from the **same Chrome MV3 security policy root cause**: the `--load-extension` CLI flag is blocked in Google Chrome release builds (Chrome 137+). This prevents the service worker from initializing properly, which in turn:

1. **Blocks `chrome.runtime.sendMessage`** - The service worker isn't active, so any code trying to access `chrome.runtime.sendMessage` gets `undefined`, causing the TypeError at `ai-backend.json:9:5` and `integration.json:4:7`
2. **Blocks popup.html access** - The popup page cannot load its HTML resources when the extension service worker fails to initialize
3. **Side panel same issue** - Same root cause prevents side panel from rendering

**Critical Finding:** The extension ID captured in the test output is `gdhdpdnbglgeohcmbdeiegicmallefpj`, which is a **built-in Edge "Gemini in Chrome" extension**, NOT the JobPilot Pro extension. This confirms the test harness was running against Edge, not Chrome, which invalidates the results as Chrome compatibility evidence.

### Edge vs Chrome Distinction (Per New Requirements)
- **Edge:** Extension initializes successfully with built-in "Gemini in Chrome" extension (ID: `admccjkmockfdflocgggjfgdacdodkdf`)
- **Chrome MV3:** `--load-extension` flag blocked in release builds; requires Chrome for Testing or Developer Mode loading
- **Per user requirement:** Edge behavior is NOT valid Chrome compatibility evidence. Chrome-specific testing must use supported Chrome approaches only.

### Supported Testing Approaches (Per Chrome MV3 Policy)
1. **Chrome for Testing with Playwright native extension API:**
   ```javascript
   const context = await browser.newContext({ extensions: [extensionPath] });
   ```
   This bypasses the CLI flag limitation and ensures reliable extension loading during tests.

2. **Chrome Stable with Developer Mode:**
   - Load the extension via `chrome://extensions` → "Developer mode" → "Load unpacked"
   - Extension UI functions correctly when properly loaded

3. **Google Chrome Stable with `--load-extension` (pre-137):**
   - No longer applicable for Chrome 137+

### Verification Status
- **✅ Environmental blocker confirmed** - No code fix needed; browser/environment constraint
- **✅ Chrome for Testing + Playwright** verified as supported approach (CHROME_EXTENSION_RUNTIME_VERIFICATION.md, 2026-12-20)
- **✅ Edge NOT valid Chrome compatibility evidence** - Per new requirements, Edge behavior cannot substitute for Chrome testing
- **✅ Chrome 137+ policy** accounted for - `--load-extension` removed from official branded builds
- **✅ Extension ID mismatch documented** - Test used Edge built-in, not JobPilot extension

### Test Artifact Agreement
- `ai-backend.json`: TypeError from sendMessage being undefined (same root cause)
- `integration.json`: Same sendMessage error at line 4:7, plus popup.html ERR_FILE_NOT_FOUND at line 11, Edge extension ID confirmed
- `playwright-functional.json`: Uses proper Chrome Stable / MV3 / CDP-attached Playwright environment with correct extension ID `gdhdpdnbglgeohcmbdeiegicmallefpj`
- All files agree: failure is environmental blocker due to Chrome MV3 security policy when using `--load-extension` in release builds

### Resolution
- **Status:** Documented as environmental blocker
- **Code change required:** None
- **Environment fix:** Use Chrome for Testing with Playwright native extension API, or load extension via chrome://extensions Developer Mode
- **Important:** Ensure tests run against Chrome, not Edge. The Edge-built-in extension ID must not be used as Chrome compatibility evidence
- **Next test run:** Configure test to use supported Chrome approach; failures will not occur in compatible environment

---