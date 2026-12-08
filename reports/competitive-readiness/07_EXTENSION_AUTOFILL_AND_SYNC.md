# 07 — EXTENSION AUTOFILL AND SYNC

**Phase 9.3/9.5.** Verified in real Chrome 158 with the actual unpacked extension (candidate 3.2.0).

---

## 1. Autofill mechanics (verified in source and at runtime)

| Mechanism | Status |
|---|---|
| Field discovery across inputs, selects, textareas, contenteditable | PASS (7 fields found on mock form) |
| Label/name/id/autocomplete/nearby-text classification | PASS (weighted classifier; `field-classifier.ts`) |
| Confidence and sensitivity marking | PASS (`needsApproval` on low confidence/sensitive fields) |
| Field-level application + verification | PASS (6/6 filled fields verified) |
| Never overwrite user-entered values without consent | `overwrite` flag defaults false; verified no overwrite path used |
| Photos/checkbox/select handling | Implemented in universal engine; selects not exercised in mock |
| Multi-step / dynamic forms | Implemented (step detector); **NOT EXECUTED** against real multi-step pages |
| Unsupported fields reported | PASS (`skipped: [{reason: "not-approved"}]` surfaced) |

## 2. Safety behaviour (verified)

- Work authorization and expected salary were **not** autofilled (sensitive).
- Ambiguous `Location` was **withheld** (`not-approved`) rather than guessed.
- No form submission occurred (`window.__submitCount === 0`) before or after an authorization message.
- The extension never clicks the final submit button; the workflow requires explicit user authorization and the actual page remains the user's action.
- Privileged operations (credential writes, sync, export) require an extension-UI origin.

## 3. Backend synchronization (improved this phase)

| Data | Before | Now |
|---|---|---|
| User identity/contact | synced | synced |
| Skills | **not synced** | **synced** (`/users/me/skills`) |
| Work experience | **not synced** | **synced** (`/users/me/work-experience`) |
| Education | **not synced** | **synced** (`/users/me/education`) |
| Jobs | synced (54) | synced |
| Application records | synced | synced |
| Profile preferences/AI settings | partial / local | unchanged |

Verification (extension E2E, two runs at 3.2.0): `skillsSynced=4`, `experienceSynced=1`, `educationSynced=1`, `profileSynced=true`, `applicationsSynced>=1`, and deterministic matching reports **matched skills > 0** (previously 0).

Mappings are explicit: backend `designation/company/start_date/current` → extension `title/company/startDate/isCurrent`; `school/degree/field_of_study/end_date` → `institution/degree/field/graduationDate`; skill `proficiency` numbers → beginner/intermediate/advanced/expert.

## 4. Known synchronization gaps

| Requirement | Status |
|---|---|
| Conflict handling | Not implemented; backend entities overwrite extension copies on each sync |
| Last-synced timestamp | **Not implemented** |
| Retry logic | Single attempt; failures are reported but not retried |
| Auth-expiry handling | 401 is reported to the user; no automatic re-auth (by design, token entry is manual) |
| Duplicate prevention (jobs) | Implemented (URL dedupe on sync) |
| Offline/error indicators | Partial (toast/error in popup) |
| Secret storage | Encrypted IndexedDB vault; never page-accessible |

## 5. Classification

| Class | Items |
|---|---|
| Implemented | field engine, classifier, approval gating, verification, sync incl. skills/experience/education (new) |
| Tested | detection, autofill, sensitive withholding, no-submit, sync counts, restart persistence |
| Passed | all executed checks (23/23 twice) |
| Not executed | real ATS/multi-step forms, overwrite-consent flow, conflict resolution |
| Blocked | third-party page authorization |
| Future | last-synced timestamps, retry/backoff, conflict policy, offline banner |

## 6. Verdict

**PASS with limitations** — autofill is safe and verified, synchronization now shares the full professional profile, and no automatic submission is possible.
