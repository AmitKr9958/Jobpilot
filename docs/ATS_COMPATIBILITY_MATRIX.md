# JobPilot Pro — ATS Compatibility Matrix

**Extension Release:** `releases/ai-jobpilot-pro-v3.1.0.zip` (367,799 bytes; Manifest `3.0.0`, Google Chrome MV3 only)  
**SHA-256:** `7053485f510595ebaadd1a41ab9ad3295c268681c6cb44762068ec8a12aae549`  
**Adapter Definitions:** [ats-adapters.ts](file:///C:/Users/amitk/jobpilot-pro/apps/extension/src/lib/ats-adapters.ts)  
**Verification Basis:** Synthetic HTML fixture scanning, autofill DOM state verification, Shadow DOM, same-origin iframe, cross-origin frame disclosure, ARIA combobox checks, and static no-submit guarantees (`unit.mjs`, `unit-universal-engine.mjs`, `run-chrome-cdp.mjs`).

> **Scope & Honesty Policy:** Having an adapter definition in code does **not** prove compatibility on live third-party vendor deployments. Platforms marked **VERIFIED** or **PARTIALLY VERIFIED** below were tested against local synthetic HTML fixtures in headless Chrome over CDP. Live vendor portals may use dynamic cross-origin frames, bot challenges, or undocumented shadow DOM layouts that require manual review. **Final form submission always requires deliberate human action.**

---

## 1. Compatibility Matrix

| Platform | Adapter ID | Code `supportLevel` | Fixture / Test Verification Status | Honest Limitations & Review Guidance |
|---|---|---|---|---|
| **Generic DOM Engine** | `generic` | `verified` | **VERIFIED** (fixture E2E: `generic.html`, `dynamic.html`, `multistep.html`, `shadow_dom.html`, `iframe_form.html`, `aria_combobox.html`, `react.html`, `vue.html`, `angular.html`) | Core heuristic engine runs first across all standard `<input>`, `<select>`, `<textarea>`, and ARIA widgets; uncertain writes report `needs_review`. |
| **Greenhouse** | `greenhouse` | `verified` | **VERIFIED** (fixture E2E: `greenhouse.html` + framework suite) | Synthetic Greenhouse HTML fixture tested end-to-end (`fullName`, `email`, `phone`, links). Live custom job boards may contain unverified screening questions or CAPTCHAs. |
| **Lever** | `lever` | `partially_verified` | **PARTIALLY VERIFIED** (`lever.html` fixture & unit detection; autofill DOM write not asserted in CDP suite) | Synthetic fixture matched; multi-step/custom screening forms require manual review. |
| **Ashby** | `ashby` | `verified` | **VERIFIED** (CDP Test 19 on `ashby.html`) | Verified adapter detection, `fullName` autofill, unapproved sensitive-field (`workAuthorization`) blocking (`sensitive-requires-authorization`), and zero `.submit()` clicks. |
| **SmartRecruiters** | `smartrecruiters` | `partially_verified` | **PARTIALLY VERIFIED** (CDP Test 20 detection + field scan on `smartrecruiters.html`; no autofill DOM write assertion) | Verified adapter match and >= 3 scanned fields on synthetic fixture; multi-step live flows require manual review. |
| **Jobvite** | `jobvite` | `partially_verified` | **PARTIALLY VERIFIED** (CDP Test 20 detection + field scan on `jobvite.html`; no autofill DOM write assertion) | Verified adapter match and >= 3 scanned fields on synthetic fixture. |
| **BambooHR** | `bamboohr` | `partially_verified` | **PARTIALLY VERIFIED** (CDP Test 20 detection + field scan on `bamboohr.html`; no autofill DOM write assertion) | Verified adapter match and >= 3 scanned fields on synthetic fixture. |
| **Workable** | `workable` | `partially_verified` | **PARTIALLY VERIFIED** (CDP Test 20 detection + field scan on `workable.html`; no autofill DOM write assertion) | Verified adapter match and >= 3 scanned fields on synthetic fixture. |
| **Workday** | `workday` | `partially_verified` | **PARTIALLY VERIFIED** (`workday.html` fixture + multiselect/step detection) | Multi-step widgets, dynamic React prompt pickers, and custom dropdowns frequently require manual confirmation (`needs_review`). |
| **iCIMS** | `icims` | `partially_verified` | **PARTIALLY VERIFIED** (CDP Test 20 scan on `icims.html` + `cross_origin_iframe.html`) | Cross-origin iCIMS portal iframes embedded on corporate career pages cannot be accessed by browser content scripts and are disclosed in `inaccessibleFrames`. |

---

## 2. Live reachability probe — 2026-12-17 (browser service, no submission)

Added `scripts/ats_matrix.py`: it boots a disposable local stack (SQLite backend + the Node browser
service), queues public postings, and opens each through the same endpoint the agent uses. Nothing is
filled or submitted; the run records what the browser actually saw.

```powershell
backend\.venv\Scripts\python.exe scripts\ats_matrix.py   # writes tmp/ats-matrix/results.json
```

First run, three public URLs:

| URL | Page title observed | Fields seen | CAPTCHA | Login |
|---|---|---|---|---|
| `jobs.ashbyhq.com/techtorch/…/application` | Data Architect @ Techtorch | 0 | no | no |
| `job-boards.greenhouse.io/godaddy/jobs/8035969003` | Search Page | 5 | no | no |
| `boards.greenhouse.io/gitlab/jobs/7451697` | Jobs at GitLab | 2 | no | no |

**What this proves:** the browser service reaches all three hosts, detects no anti-bot wall on these
pages, and reports the real page title — the Chrome leg works without login.

**What it does NOT prove:** form-filling accuracy. Two of the three URLs redirect to a board or search
page, so the field counts are navigation controls, not application questions. A meaningful matrix needs
URLs of the form *"click Apply, then land on the form"*; until those are captured, the adapter status
above remains fixture-based and is stated as such. This is the honest boundary, not a regression.
| **Taleo** | `taleo` | `partially_verified` | **PARTIALLY VERIFIED** (CDP Test 20 scan on `taleo.html`) | Legacy framesets and nested layout tables require manual verification before submit. |
| **Oracle Recruiting** | `oracle` | `partially_verified` | **PARTIALLY VERIFIED** (CDP Test 20 scan on `oracle.html`) | Oracle JET custom picklists/shadow widgets may report `needs_review`. |
| **SAP SuccessFactors** | `successfactors` | `partially_verified` | **PARTIALLY VERIFIED** (CDP Test 20 scan on `successfactors.html`) | Complex SAP UI5 widgets require human inspection before submission. |
| **JazzHR** | `jazzhr` | `experimental` | **EXPERIMENTAL** (selector hints defined; not live-tested) | Generic DOM engine attempts best-effort labeling; manual review required. |
| **Recruitee** | `recruitee` | `experimental` | **EXPERIMENTAL** (selector hints defined; not live-tested) | Generic DOM engine attempts best-effort labeling; manual review required. |
| **Breezy HR** | `breezy` | `experimental` | **EXPERIMENTAL** (selector hints defined; not live-tested) | Generic DOM engine attempts best-effort labeling; manual review required. |
| **ADP Recruiting** | `adp` | `experimental` | **EXPERIMENTAL** (selector hints defined; not live-tested) | Heavy dynamic forms/auth portals; best-effort only. |
| **UKG** | `ukg` | `experimental` | **EXPERIMENTAL** (selector hints defined; not live-tested) | Heavy dynamic forms/auth portals; best-effort only. |
| **Naukri** | `naukri` | `experimental` | **EXPERIMENTAL** (selector hints defined; not live-tested) | Multi-modal portal redirects; best-effort only. |
| **Foundit** | `foundit` | `experimental` | **EXPERIMENTAL** (selector hints defined; not live-tested) | Multi-modal portal redirects; best-effort only. |
| **LinkedIn (Easy Apply)** | `linkedin` | `unsupported` | **UNSUPPORTED** (deliberately marked unsupported) | Dynamic shadow modals and anti-automation protections; **manual application required**. |

---

## 2. Universal Engine & Safety Capabilities Verified

- **Google Chrome MV3 only:** Zero Microsoft Edge scripts or release targets (`launch_edge_cdp.sh` deleted).
- **Local-only storage (`chrome.storage.local`):** PII and job history never written to or read from `chrome.storage.sync`; explicit Export JSON & Delete Data controls available.
- **Shadow DOM & Same-Origin Iframe Traversal:** Verified scanning and DOM write verification inside Shadow DOM (`shadow_dom.html`) and same-origin iframes (`iframe_form.html`).
- **Cross-Origin Frame Boundary Disclosure:** Verified `cross_origin_iframe.html` reports `inaccessibleFrames >= 1` rather than silently failing or attempting unsafe bypasses.
- **ARIA Combobox Verification:** Verified working custom combobox reports `verified` (`Austin, TX`) while an unresponsive/broken combobox reports `needs_review` / `failed` rather than false-positive success.
- **Sensitive Field Protection & No Auto-Submit:** EEO/visa/work-authorization/demographic/salary/compensation fields are blocked (`sensitive-requires-authorization`) unless explicitly approved across both Universal Engine (`form-engine.ts` with `aria-labelledby` & adapter-hint parity) and legacy `form-fields.ts`; `0` `.submit()` or `requestSubmit()` calls in shipped bundles.
