# 06 — CHROME ATS COMPATIBILITY

**Phase 9.1/D.** Honest matrix: adapters exist in source, but live provider validation was **not executed** (no authorized sandbox or permission to automate third-party career sites). No provider is claimed as supported beyond the local mock evidence.

---

## 1. Test environment

| Item | Value |
|---|---|
| Browser | Google Chrome 158.0.8127.108 |
| Extension | MV3 **3.2.0 candidate** (real unpacked build) |
| Mock career page | `http://127.0.0.1:8099/job.html` (job posting) + `/apply.html` (form, records submit attempts only) |
| Detection framework | `job-detection.ts` (site patterns + generic heuristics), `ats-adapters.ts`, `page-detector.ts`, `step-detector.ts` |

## 2. Provider matrix

| Provider | Adapter present | Live page tested | Detection | Extraction | Form mapping | Autofill | Verdict |
|---|---|---|---|---|---|---|---|
| Generic/local career page (mock) | generic | **YES** | PASS | PASS | PASS (7 fields scanned) | PASS (6 verified, sensitive withheld) | **VALIDATED** |
| Greenhouse | yes (source) | NO | NOT EXECUTED | NOT EXECUTED | NOT EXECUTED | NOT EXECUTED | **NOT EXECUTED** |
| Lever | yes (source) | NO | NOT EXECUTED | NOT EXECUTED | NOT EXECUTED | NOT EXECUTED | **NOT EXECUTED** |
| Ashby | yes (source) | NO | NOT EXECUTED | NOT EXECUTED | NOT EXECUTED | NOT EXECUTED | **NOT EXECUTED** |
| SmartRecruiters | yes (source) | NO | NOT EXECUTED | NOT EXECUTED | NOT EXECUTED | NOT EXECUTED | **NOT EXECUTED** |
| Workable | yes (source) | NO | NOT EXECUTED | NOT EXECUTED | NOT EXECUTED | NOT EXECUTED | **NOT EXECUTED** |
| Workday | generic/heuristic | NO | NOT EXECUTED | NOT EXECUTED | NOT EXECUTED | NOT EXECUTED | **NOT EXECUTED** |
| iCIMS / Taleo / SuccessFactors / Oracle | generic/heuristic | NO | NOT EXECUTED | NOT EXECUTED | NOT EXECUTED | NOT EXECUTED | **NOT EXECUTED** |
| Custom company career page | generic | NO | NOT EXECUTED | NOT EXECUTED | NOT EXECUTED | NOT EXECUTED | **NOT EXECUTED** |

**No claim of provider support is made from configuration alone.** The extension's adapters are scaffolding until each provider is exercised against a real public/test page with permission.

## 3. What the validated mock run proved

- Job detected and stored with title/company/location.
- 7 fillable fields scanned; 6 mapped and verified (first/last name, email, phone, LinkedIn, portfolio).
- Location withheld as low-confidence (`not-approved`); work authorization and expected salary withheld as sensitive.
- Submit counter remained **0**; an explicit authorization message did not trigger submission.

## 4. Dynamic / multi-step forms

Step detection and the universal autofill engine are implemented, and the review UI supports per-field approval. Only a **single-page** form was validated. Multi-step and dynamic-form behaviour remains **NOT EXECUTED**; no claim is made.

## 5. Classification

| Class | Items |
|---|---|
| Implemented | generic detection, provider adapter registry, field scanner/classifier, step detector, approval UI |
| Tested | generic mock page detection/extraction/autofill/approval |
| Passed | mock page (extension E2E, two runs) |
| Not executed | all named ATS providers, dynamic/multi-step forms |
| Blocked | third-party page automation permission and authorized test tenants |
| Future | provider-by-provider validation using official sandbox pages; record extraction/mapping rates |
