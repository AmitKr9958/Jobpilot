# 09 — INTERVIEW AND CAREER INTELLIGENCE

**Phase 11.** Backend capabilities exist; dedicated UI workspaces are the main competitive gap.

---

## 1. Interview preparation

| Capability | Backend | UI | Status |
|---|---|---|---|
| Job-specific interview preparation | `POST /api/v1/ai/interview-prep` | Not a dedicated page | **PARTIAL** |
| Technical question suggestions | AI prompt + fallback template | - | PARTIAL |
| Behavioural questions / STAR | template + AI | - | PARTIAL |
| Resume-based questions | AI uses authenticated profile | - | PARTIAL |
| Company research | not a verified data source | - | **NOT IMPLEMENTED** (avoids fabricating company facts) |
| Skill-gap analysis | deterministic matcher missing skills | resume page shows sections | PARTIAL |
| Mock interview | not implemented | - | **NOT IMPLEMENTED** |
| Feedback on responses | not implemented | - | **NOT IMPLEMENTED** |
| Preparation checklist | not implemented | - | **NOT IMPLEMENTED** |

Interview rounds are also tracked in the application CRM (`/interviews`), which is verified.

## 2. Career assistant (Orion-style)

| Capability | Status |
|---|---|
| Backend endpoint over authenticated data | Implemented (`/api/v1/ai/career-assistant`) |
| Uses real profile/resume/jobs/applications | Yes (server-side context) |
| Unified conversational UI | **NOT IMPLEMENTED** (only job-detail assistant panel) |
| Fabrication controls | Prompt constrained; AI output is advisory |
| AI availability transparency | Status endpoint; deterministic workflows unaffected |

## 3. Classification

| Class | Items |
|---|---|
| Implemented | interview-prep endpoint, career-assistant endpoint, interview tracking, AI status |
| Tested | interview tracking via CRM; AI status/generation; live AI suite |
| Passed | backend AI and CRM paths |
| Not executed | interview-prep UI, mock interview, company research, assistant page |
| Blocked | none locally; company-research data source not authorized |
| Future | dedicated Interview Prep page, Career Assistant page, STAR workspace, checklist |

## 4. Verdict

**PARTIAL** — the intelligence exists at the API layer and is usable through the assistant panel, but the dedicated interview/career workspaces that make Jobright's equivalents compelling are not built. This is the highest-value remaining frontend milestone.
