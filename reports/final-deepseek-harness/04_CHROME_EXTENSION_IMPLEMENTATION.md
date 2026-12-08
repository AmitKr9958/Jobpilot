# 04 - CHROME EXTENSION IMPLEMENTATION

**Phase E.** Real unpacked MV3 extension loaded into Google Chrome 158 and exercised against the live local backend.

---

## 1. Build and version

| Item | Value |
|---|---|
| Path | `apps/extension/dist` |
| Manifest | **MV3**, version **3.1.0 (unchanged)** |
| Build | `npm run build` (`tsc && node build.mjs`) exit 0 |
| Reproducibility | rebuild changed **0 of 15** dist files |
| Key files present | `background.js` (service worker), `content.js`, `popup.html`, `side_panel.html`, `dashboard.html`, `ai-settings.html`, icons |

## 2. Architecture (verified)

| Layer | Responsibility |
|---|---|
| Background service worker | message router, detection orchestration, backend sync, AI config, credentials vault, workflow state, job/application store |
| Content script | job detection/extraction, form scanning, universal autofill, SPA re-detection, step detection |
| Popup | current job, detection, safe autofill, sync, AI settings link |
| Side panel | universal autofill review UI, per-field approval, step advance, manual-submit notice |
| Dashboard | jobs/matches/applications views |
| AI settings | provider selection, encrypted credential vault, connection tests, model discovery, usage |
| Libraries | `job-detection`, `form-engine`, `field-classifier`, `ats-adapters`, `job-matching`/`matching-v3`, `application-tracker`, `workflow`, `providers`, `credentials` |

## 3. Security properties observed

- Privileged messages (credential write/delete, backend sync, storage export/delete, AI config) require an **extension-UI origin**; content scripts are rejected.
- Provider keys are stored in an encrypted IndexedDB vault, never in `chrome.storage`.
- The workflow state machine gates completion on `finalSubmitAuthorized`; **no code path clicks the final submit button**.
- Backend session is a JWT stored as an encrypted credential, reused for sync and AI gateway calls.

## 4. Real Chrome E2E (implemented this phase)

Harness: `scripts/extension_e2e.mjs`.
Launch: Chrome 158 with `--enable-unsafe-extension-debugging`, extension loaded through CDP `Extensions.loadUnpacked`; Playwright connects over CDP to the same browser.
Fixtures: real local backend (`:8000`) plus a local mock career site (`:8099`) with a job posting and an application form that records submit attempts without contacting anyone.

### Checks (21 per run)

| Area | Checks |
|---|---|
| Load | extension loaded, stable extension id, service worker alive |
| Auth/backend | credential saved, sync succeeded (jobs/profile/applications), synced profile visible in storage |
| Detection | mock job detected and stored, title/company/location extracted |
| Matching | explainable `MATCH_SCORE` with factors, matching/missing skills, reasons |
| Autofill | completed with verified fields, identity + links filled |
| Approval | sensitive fields withheld, ambiguous field skipped as `not-approved` |
| No submission | form submit counter stays 0 before and after an authorization message |
| UI | popup renders, no extension page errors |
| Recovery | full Chrome restart → extension reloads, storage/jobs persist |

### Results

| Run | Passed | Failed | Duration | Exit |
|---|---:|---:|---|---:|
| 1 | **21** | 0 | ~65 s | 0 |
| 2 | **21** | 0 | ~34 s | 0 |

Artifacts: `tmp/extension-e2e/results-run-{1,2}.json`, `artifacts-{1,2}/job-page.png`, `apply-filled.png`, `popup.png`.

## 5. Observed behaviours

- Detection recognized the mock posting (`Senior Power BI Developer`, `Northwind Analytics`, `Noida, India (Hybrid)`) and stored it in `chrome.storage.local`.
- Autofill filled 6 of 7 scanned fields with 6 verified: first/last name, email, phone, LinkedIn, portfolio.
- The ambiguous `Location` field and the sensitive work-authorization/expected-salary fields were **withheld** (`skipped: not-approved`) - the intended safety behaviour.
- Explicit authorization (`JOBPILOT_WORKFLOW_AUTHORIZE_SUBMIT`) was denied without an approved flag and, when authorized, still did **not** submit the form.
- Chrome restart preserved extension storage and the detected job.

## 6. Defects and limitations

| Item | Classification |
|---|---|
| Detection is heuristic and validated only on the mock/local page (plus generic career-page heuristics) | Limitation - real ATS validation requires an authorized sandbox |
| Backend profile sync imports identity/contact but not skills/experience | Limitation - extension's own profile editor covers these; web app holds the full profile |
| AI-based auto-score falls back to neutral 50 when AI is unavailable (deterministic `MATCH_SCORE` remains fully explainable) | Working fallback, documented |
| Real submission requires a human on the actual page | By design; never automated |

## 7. Extension verdict

**PASS** - the extension loads, authenticates, detects, matches, autofills with approval gating, never submits automatically, and survives a browser restart, verified twice in real Google Chrome.
