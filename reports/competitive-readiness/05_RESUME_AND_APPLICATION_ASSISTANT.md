# 05 — RESUME AND APPLICATION ASSISTANT

**Phase 7/8.** Status of resume intelligence, tailoring, cover letters and application answers.

---

## 1. Resume management (implemented, tested)

| Capability | Status | Evidence |
|---|---|---|
| PDF / DOCX / TXT upload | PASS (TXT exercised; PDF/DOCX handlers + magic validation covered by backend tests) |
| Parsing | PASS | upload returns word count + extracted sections (web E2E J04/J06) |
| Skills / experience / education / certifications extraction | PASS | parser outputs sections JSON; backend tests |
| Resume preview / sections | PASS | "Extracted sections" panel |
| Version management | PASS | `resume_versions` model + `/resumes/{id}/versions` endpoints |
| Selection (master) | PASS | stored-resume list; `is_master` filter |
| Job-specific matching | PASS | résumé keywords feed the matcher; resume relevance selects a version |
| Export / download | PASS | authenticated, ownership-checked download endpoints |
| Preserve original | PASS | uploads stored as immutable encrypted blobs; no in-place overwrite |

## 2. Tailored resume generation

| Requirement | Status |
|---|---|
| Job-specific version generation | Implemented (`POST /resumes/{id}/optimize`, `/generate-version`) |
| Preserve factual accuracy | Prompting constrains to existing facts; AI output is a draft |
| Identify suggested changes | Version metadata + optimization output; UI shows draft |
| Require approval before saving | Generated versions are explicit artifacts; original never overwritten |
| Side-by-side comparison UI | **NOT IMPLEMENTED** (gap) |
| Automated factual-consistency check | **NOT IMPLEMENTED** (only prompt-level constraints) |

## 3. Cover letters (implemented, tested)

| Capability | Status |
|---|---|
| Generation from resume + job | PASS (real local AI; 1,145-char letter) |
| Editable output | PASS (UI textarea) |
| Download | Endpoint/UI present (not re-exercised this phase) |
| Factual grounding | Prompt requires no invented facts; still requires user review |
| Provenance in response | **Not returned** (provider/model not echoed) — minor gap |

## 4. Application question assistant

| Capability | Status |
|---|---|
| Why this job / experience / suitability / strengths | Implemented (`/ai/career-assistant`, answer library, screening draft endpoints) |
| Salary / notice period | Profile-driven fields; autofill uses stored values, sensitive fields require approval |
| Grounded in real data | Uses authenticated profile/resume; missing facts are reported |
| Never auto-submit | Enforced (workflow + backend confirmation gate) |

## 5. Classification

| Class | Items |
|---|---|
| Implemented | upload/parse/sections/versions/tailoring/cover letter/answer endpoints |
| Tested | upload, parsing, sections, résumé list; live AI letter; backend resume tests |
| Passed | all executed items |
| Not executed | side-by-side diff UI; automated factual-consistency checker; downloadable letter verification this phase |
| Blocked | none locally |
| Future | diff UI, consistency validator, provenance echo, DOCX/PDF UI fixtures |

## 6. Verdict

**PARTIAL PASS** — core résumé management and generation work; the differentiating side-by-side comparison and factual-consistency checker remain unimplemented and are listed as the next resume milestone.
