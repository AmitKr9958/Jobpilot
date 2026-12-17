# JobPilot Pro — Chrome Extension Production Readiness (`apps/extension`)

**Package Artifact:** [ai-jobpilot-pro-v3.1.0.zip](file:///C:/Users/amitk/jobpilot-pro/releases/ai-jobpilot-pro-v3.1.0.zip) (`367,799` bytes, `15` files, `0` source maps)  
**Manifest:** MV3 `version: 3.0.0` ([manifest.json](file:///C:/Users/amitk/jobpilot-pro/apps/extension/public/manifest.json)) — **Google Chrome Only (zero Edge targets)**  
**SHA-256:** `7053485f510595ebaadd1a41ab9ad3295c268681c6cb44762068ec8a12aae549` ([ai-jobpilot-pro-v3.1.0.zip.sha256](file:///C:/Users/amitk/jobpilot-pro/releases/ai-jobpilot-pro-v3.1.0.zip.sha256))

---

## 1. Verification Results
- **Production Build (`tsc && node build.mjs`):** **PASS** (6 self-contained bundles emitted, zero `eval` / `new Function`, zero `.map` source maps, zero `cdnjs.cloudflare.com` remote worker URLs).
- **`tests/unit-universal-engine.mjs`:** **5 / 5 PASS** (classifier & autocomplete sensitive gates, field value validation, ATS support reporting, `chrome.storage.local` isolation, shipped bundle security scan).
- **`tests/unit.mjs`:** **9 / 9 PASS** (semantic field inference, profile mapping, job detection/sorting, MV3 manifest integrity, zero dev files, zero shipped secrets/eval).
- **`tests/run-chrome-cdp.mjs` (Chrome Stable CDP + Puppeteer):** **19 PASS | 0 FAIL | 1 BLOCKED | 0 SKIPPED | TOTAL 20**
  - Executed & Passed: deterministic manifest/SW boot (`feglofhbklohjbijgknnjplmefndeapk`), Greenhouse content-script tagging (`12/12`), Workday DOM field detection (`11`), field mapping, real DOM autofill, dynamic DOM mutation tagging, manual submit authorization guard (`submitted=undefined` when unapproved), application tracker persistence, AI provider/model config switching, invalid API key error handling, backend-unavailable resilience, file-input detection, cancel safety, multi-step form navigation & state persistence, open Shadow DOM scan/fill, same-origin iframe fill + cross-origin `inaccessibleFrames` disclosure, ARIA combobox positive & broken negative verification, sensitive-field blocking (`workAuthorization` blocked unless opted in, submit never clicked), and extended 8-portal fixture sweep (`>= 3` fields each).
  - Blocked: Screening AI generation live test (`JOBPILOT_AI_TEST_ENABLED=false` — requires live AI opt-in env).

---

## 2. Security & MV3 Compliance Hardening Applied
1. **MV3 Manifest & Side Panel API Fix ([manifest.json](file:///C:/Users/amitk/jobpilot-pro/apps/extension/public/manifest.json), [messaging.ts](file:///C:/Users/amitk/jobpilot-pro/apps/extension/src/lib/messaging.ts)):** Added missing `"sidePanel"` permission and removed non-existent `chrome.sidePanel.setPanelHeight()` call.
2. **Removed Remote Worker Script URL ([resume-parser.ts](file:///C:/Users/amitk/jobpilot-pro/apps/extension/src/lib/resume-parser.ts)):** Eliminated `//cdnjs.cloudflare.com/.../pdf.worker.min.mjs` from `dist/background.js` so zero remote code URLs ship under MV3 CSP.
3. **Privileged Sender Gates & Safe URL Checks ([background.ts](file:///C:/Users/amitk/jobpilot-pro/apps/extension/src/background/background.ts)):** Restricted `AI_GET_STATE`, `AI_DISCOVER_MODELS`, `AI_TEST_CONNECTION`, `AI_GENERATE`, `JOBPILOT_SYNC_WITH_BACKEND`, `JOBPILOT_GET_ALL_JOBS`, `JOBPILOT_GET_APPLICATIONS`, `PROFILE_EXPORT/IMPORT`, `ANSWER_LIBRARY_EXPORT/IMPORT`, `APPLICATION_EXPORT/IMPORT`, `V3_JOB_CLEAR`, and `V3_JOB_DELETE` to `isExtensionUiSender(sender)`. Enforced HTTPS/loopback-only URL validation on saved and overridden `baseUrl` values (including `[::1]`).
4. **Local-Only Bridge Pinning ([background.ts](file:///C:/Users/amitk/jobpilot-pro/apps/extension/src/background/background.ts), [ai-router.ts](file:///C:/Users/amitk/jobpilot-pro/apps/extension/src/lib/ai-router.ts)):** `handleBridgeAIChat` pins `activeProvider: "ollama"`, `allowPaid: false`, `ollamaMode: "local"` unless `hostedConsent: true`. Blocked `custom` provider (`paid: null`) when `allowPaid: false` and checked `openrouter.ai` host on `:free` rules.
5. **Sensitive Fields & Legacy Gate ([field-classifier.ts](file:///C:/Users/amitk/jobpilot-pro/apps/extension/src/lib/field-classifier.ts), [form-fields.ts](file:///C:/Users/amitk/jobpilot-pro/apps/extension/src/lib/form-fields.ts)):** Added `signals.autocomplete`, `\bdob\b`, `tax file`, `immigration`, and salary regexes to `isSensitiveField`, and enforced sensitive blocking in legacy `applyFieldMappings`.

---

## 3. Honest ATS Compatibility Matrix

| ATS / Platform | Status Level | Observed Evidence | Limitations / Caveats |
|---|---|---|---|
| **Generic DOM Engine** | Verified (fixtures) | Shadow DOM, same-origin iframe, ARIA combobox, React/Vue/Angular/plain inputs tested in CDP | Arbitrary custom widgets may report `needs_review` |
| **Greenhouse** | Verified (synthetic fixture) | `greenhouse.html` (`12/12` tagged) tested in CDP | Synthetic fixture only; live embedded cross-origin iframes and custom React picklists unverified |
| **Ashby** | Verified (synthetic fixture) | `ashby.html` adapter match + autofill + sensitive block verified in CDP | Synthetic fixture only; live portals require manual review |
| **Workday** | Partially Verified | `workday.html` detect (`11` fields), fill, dynamic mutation (`12` fields) verified | Multi-step portals & async prompt pickers require manual review; zero live portal run |
| **iCIMS** | Partially Verified | `icims.html` adapter + scan (`>= 3` fields) in CDP | Cross-origin portal iframes cannot be filled; scan-only tested |
| **SmartRecruiters, Jobvite, BambooHR, Workable, Taleo, Oracle Recruiting, SAP SuccessFactors** | Partially Verified | Synthetic fixture adapter match + field scan (`>= 3` fields) verified in CDP | Autofill writes not yet verified per vendor; zero live vendor portal runs |
| **Lever** | Partially Verified | `lever.html` fixture & adapter defined; not swept in CDP `atsCases` | Requires fixture + live verification before claiming fill coverage |
| **JazzHR, Recruitee, Breezy HR, ADP, UKG, Naukri, Foundit** | Experimental (Not Tested) | Adapter definitions only (`supportLevel: "experimental"`) | Zero fixtures or tests executed |
| **LinkedIn Easy Apply** | Unsupported | Explicitly classified `"unsupported"` in `ats-adapters.ts` | Closed dynamic modal + anti-automation protections; manual application only |

---

## 4. Known Extension Engineering Gaps (Non-Blocking for Disclosure, Documented)
- Automated file upload (`input[type="file"]`) only verifies element presence; browsers disallow programmatic local disk attachment without user gesture.
- Multi-step next/completion scoring (`step-detector.ts`) and `profile-manager.ts` nested schema vs flat `getProfile()` remain split between popup/side_panel legacy flows and v2 command center handlers.
- Legacy unused test scripts (`tests/integration.mjs`, etc.) still contain old Edge log path strings (`jobpilot-edge-final.log`); active MV3 build and `run-chrome-cdp.mjs` are strictly Google Chrome only.

---

## Re-verification — 2026-12-18 (post-4.0, local)

- `tests/unit.mjs`: **9 / 9 PASS**. The manifest assertion no longer pins `3.1.0`; it now validates semver + major, because the hard-coded version turned every release bump into a false failure.
- `tests/unit-universal-engine.mjs`: **6 / 6 PASS**.
- `tests/unit-job-matching.mjs`: **9 / 9 PASS**.
- `tests/run-chrome-cdp.mjs` (real Chrome, MV3 dist): **19 PASS | 0 FAIL | 1 BLOCKED | 20 TOTAL** — identical to the 4.0 baseline. The single block is the live screening-AI test, which requires `JOBPILOT_AI_TEST_ENABLED=true` and a reachable AI endpoint; it is an opt-in gate, not a regression.
- Evidence: `apps/extension/tests/results/playwright-functional.json`.

