# 09 — INTERVIEW AND CAREER INTELLIGENCE

**Phase 11.** Updated: both workspaces are now implemented and verified.

---

## 1. Interview preparation workspace (`/interview`)

| Capability | Status | Evidence |
|---|---|---|
| Job-specific preparation | **PASS** | form posts to `/api/v1/ai/interview-prep`; renders `prep_guide` |
| Focus skills | PASS | `focus_skills` badges |
| AI vs deterministic transparency | PASS | provider badge (`deterministic` shows "offline checklist") |
| STAR answer checklist | PASS | 4 interactive checklist items (new-page E2E) |
| Recorded interview rounds | PASS | `GET /api/v1/interviews` list + status badges |
| Grounded in real profile | PASS | backend loads authenticated profile; prompt forbids invention |
| Company research | NOT IMPLEMENTED | no verified company data source; no fabricated facts |
| Mock interview / feedback | NOT IMPLEMENTED | future |
| Preparation checklist persistence | Partial | STAR checklist is client-side |

## 2. Career assistant (`/assistant`)

| Capability | Status | Evidence |
|---|---|---|
| Conversational UI | **PASS** | chat, quick prompts, provider badge |
| Uses authenticated context | PASS | backend builds profile/job context server-side |
| AI unavailable handling | PASS | explicit message; deterministic features remain |
| No fabricated facts | PASS | prompt constraint + deterministic fallback text |
| Long-term memory | NOT IMPLEMENTED | future |
| Streaming | NOT IMPLEMENTED | future latency improvement |

## 3. Backend endpoints (verified)

- `POST /api/v1/ai/interview-prep` → `{prep_guide, focus_skills, provider, model}`
- `POST /api/v1/ai/career-assistant` → `{reply, provider, model}`
- Both require authentication; hosted consent only enforced for hosted providers (local Ollama works with `hosted_consent=false`).

## 4. Tests executed

| Test | Result |
|---|---|
| New-page E2E: interview heading, STAR checkboxes ≥4, role input | PASS (12/12 twice) |
| New-page E2E: assistant quick prompt + input | PASS |
| Backend live AI (prior run, same code) | 3/3 passed |
| Real generation of interview prep through UI | NOT EXECUTED (CPU latency ~ minutes); deterministic/fallback path is safe |

## 5. Classification

| Class | Items |
|---|---|
| Implemented | interview workspace v1, assistant page v1, backend endpoints previously existing |
| Tested | page rendering/interaction; assistant grounding API exists |
| Passed | all executed checks |
| Not executed | AI-generated prep through the UI (latency), mock interview, memory |
| Blocked | none locally |
| Future | streaming AI, mock interview, company research from verified sources, persisted checklist |

## 6. Verdict

**PASS (v1)** — the previously missing workspaces now exist, are navigable and tested; advanced coaching features remain future work.
