# 04 — JOB MATCHING AND AI INTELLIGENCE

**Phase 5.** The matching engine was preserved and improved at its weakest integration point; this report records what is deterministic, what uses AI, and what changed.

---

## 1. Deterministic matching (implemented, tested)

| Capability | Status | Evidence |
|---|---|---|
| Overall score | PASS | `MATCH_RESULT.score` (0-100) and backend `/jobs/{id}/match` |
| Factor-level scores | PASS | 12 factors returned over the extension message boundary; backend factors persisted |
| Matched / missing skills | PASS | arrays in both engines; now populated in the extension after profile sync |
| Relevant experience / gaps | PASS | `experienceGaps` on extension; backend experience factor |
| Explanations | PASS | reasons + factor labels; `explain` is a function (serialized factors/reasons used by UI) |
| No invented facts | PASS | absent data is reported as missing/neutral, never fabricated |

Weights: skills, experience, title/seniority, location, salary, education/certifications, resume keywords, freshness, work mode, industry, company preference, completeness (per `job-matching.ts` / backend scheme).

## 2. This phase's matching improvements (implemented)

### 2.1 Extension imports the full professional profile

Previously the extension sync imported identity/contact only, so deterministic matching saw **0 matching skills**. It now fetches and maps:

- `/users/me/skills` → `candidate_profile.skills`
- `/users/me/work-experience` → `candidate_profile.experience`
- `/users/me/education` → `candidate_profile.education`

Verified: `skillsSynced=4`, `experienceSynced=1`, `educationSynced=1`, and `MATCH_SCORE.matchingSkills` changed from **0** to **non-zero** for a Power BI job. This directly improves match quality and resume evidence in the extension.

### 2.2 No fabricated neutral score

`generateJobMatchScore` previously returned **50** whenever AI was unavailable. It now returns `null`; detection stores `matchScoreUnavailable: true` instead of a number. The deterministic engine remains the source of truth and is still fully available.

This satisfies the product rule: never silently return a neutral score.

## 3. AI analysis (separate from deterministic scoring)

| Item | Status |
|---|---|
| Provider | local Ollama `qwen2.5:3b` (free; no paid provider) |
| Status/model endpoints | PASS (authenticated `/api/v1/ai/status`, `/ai/models`) |
| Real generation | PASS (cover letter 200, 1,145 chars, ~175 s CPU) |
| Live AI tests | 3/3 passed (159 s) |
| AI availability surfaced separately | PASS (status; deterministic score independent) |
| AI latency | 175 s per letter on CPU — documented limitation |
| Paid fallback | none configured or called |

## 4. Personalization and preferences

Preferences (roles, locations, remote/hybrid/onsite, salary, experience, industry, skills, employment type, exclusions) are stored per user and consumed by the matcher and search. Users can edit them at any time via Settings; no preference is invented.

## 4b. Ranked recommendation feed (implemented this pass)

`GET /api/v1/jobs/recommended` scores up to 100 active jobs with the same deterministic engine and
returns them sorted by match percent, each with the `job` and its explainable `match` payload. The
`/recommended` page and the dashboard "Top matches for you" preview consume it; saving a job from the
list uses the normal saved-jobs API. Covered by 4 backend tests and the new-page E2E.

## 5. Classification

| Class | Items |
|---|---|
| Implemented | 12-factor matcher, explanations, missing skills, profile sync (new), AI-unavailable signaling (new) |
| Tested | web match flow (J09), extension `MATCH_SCORE`, skills sync improvement, AI status/generation/live suite |
| Passed | all above |
| Not executed | AI-generated per-job narrative in the extension UI (deterministic path used); interview prep AI UI |
| Blocked | none locally (AI available); hosted AI not authorized |
| Future | ranked recommendation feed, AI narrative with provenance, weights UI |

## 6. Verdict

**PASS** — matching is explainable, evidence-based and AI-independent; the extension now matches against the same skills/experience as the web app and no longer fabricates a neutral score.
