# JOBRIGHT GAP ANALYSIS — JobPilot Pro 3.5.0

**Date:** 2026-12-11
**Method and honesty note:** live web research was **not available** in this
session (the web-search tool returned HTTP 402 — insufficient balance, the same
limitation the 3.4.0 analysis hit). Jobright's capabilities below are therefore
carried over from this repository's own previously-retrieved, dated, public-source
analyses — `JOBRIGHT_COMPETITIVE_ANALYSIS.md` (retrieved 2026-11-28) and
`JOBRIGHT_COMPETITIVE_BENCHMARK.md`, which cite Jobright's official homepage,
`/job-autofill`, `/tools/ai-job-apply`, `/tools/cover-letter-generator`,
`/compare/jobcopilot`, and its public Chrome Web Store listing. Those pages are
third-party and can change: **re-verify before making public claims**.

No Jobright branding, interface, copy, proprietary content or code is reproduced
here. JobPilot competes on transparency, user control, provider flexibility and
local-first privacy.

**Status vocabulary**
- **PASS** — implemented in 3.5.0 and exercised by an automated test or a live local workflow.
- **PARTIAL** — usable with a stated limitation.
- **FAIL** — attempted, not working.
- **NOT TESTED** — code exists, not exercised.
- **NOT AVAILABLE** — an external integration we cannot provide at zero cost.

---

## 1. Feature-gap matrix

| # | Capability | Jobright (publicly documented) | JobPilot Pro 3.5.0 | Status | Evidence / limitation |
|---|---|---|---|---|---|
| **Job discovery** | | | | | |
| 1 | Job search | Multi-board AI search | Local keyword + structured search over user-imported/seeded jobs | **PARTIAL** | `POST /api/v1/jobs/search`; no live board scraping |
| 2 | Search filters | Skills, title, location, remote, etc. | keywords, title, company, industry, location, remote/on-site/hybrid, experience, salary, skills, technology stack, employment type, posted-after, seniority | **PASS** | live E2E: remote + freshness filters verified |
| 3 | Job detail pages | Public job pages | `/jobs` list + detail panel, `GET /jobs/{id}` (source, freshness, description) | **PASS** | browser + live E2E |
| 4 | Saved jobs | Bookmark | `/saved-jobs`, add/remove, per-user uniqueness | **PASS** | live E2E |
| 5 | Duplicate detection | Not documented in detail | Conservative cross-source dedupe with evidence, never auto-merged | **PASS** | live E2E found the cross-source duplicate |
| 6 | Freshness & source | Fresh listings | `source`, `posted_date`, `expires_date`, `job_status`, freshness filter/search | **PASS** | job model + E2E |
| 7 | Location / remote filters | Yes | location text, `remote_allowed`, candidate preferred locations | **PASS** | live E2E |
| 8 | Search history | Not documented | search history recording + read-back, saved searches, stats | **PASS** | live E2E (fixed a 500 in 3.5.0) |
| **Intelligent matching** | | | | | |
| 9 | Match score | “Match Score / ATS Score” | Deterministic multi-factor score (0–100) with weights, optional AI blend | **PASS** | `match.py`, `ai_match.py` |
| 10 | Skill-level comparison | Skills fit | `skills_match` + matched/missing lists | **PASS** | live E2E sub-scores |
| 11 | Experience alignment | Documented | `experience_match`, `designation_match` | **PASS** | E2E + tests |
| 12 | Location alignment | Documented | `location_match` + remote preference | **PASS** | E2E sub-scores |
| 13 | Missing skills | Keyword detection | `skills_missing`, AI `missing_skills` | **PASS** | E2E |
| 14 | Match explanation | Not documented in depth | per-factor rationales + AI explanation | **PASS** | `ai_match.py` |
| 15 | Fit improvement recommendations | Résumé keyword suggestions | matched/missing skill diff drives tailoring prompt | **PASS** | Workflow E |
| **Résumé intelligence** | | | | | |
| 16 | Master résumé management | Yes | master flag, encrypted original, versions, review/edit | **PASS** | `resume_router` + review UI |
| 17 | Job-specific résumé generation | “Job Specific Tailored Resume” | optimize with the routed `resume_tailoring` provider | **PASS** | Workflow E |
| 18 | Relevant experience prioritization | Keyword/ATS matching | prompt grounded in master sections + skill diff | **PASS** | Workflow E |
| 19 | ATS-friendly formatting | “passes ATS” | deterministic sectioned output; version download | **PARTIAL** | no external ATS certification claimed |
| 20 | Keyword alignment | Documented | `matched_skills` / `missing_skills` returned | **PASS** | Workflow E |
| 21 | Original vs tailored comparison | Not documented | **new** `GET /resumes/{id}/compare-version/{v_id}` + UI “Compare with master” with factual-consistency warnings | **PASS** | Workflow E; tests |
| 22 | Downloadable PDF/DOCX | Download | original download, tailored version download (Markdown/JSON/ATS-TXT export) | **PARTIAL** | new PDF/DOCX *rendering* of a tailored draft is not bundled; no paid converter |
| **Cover letters** | | | | | |
| 23 | Company & title correctness | Documented | grounded from the stored job + hydrated profile; per-letter employer/title verified | **PASS** | Workflow F |
| 24 | JD relevance | Documented | job description in the prompt | **PASS** | Workflow F |
| 25 | Candidate experience alignment | Documented | profile + work history hydration | **PASS** | Workflow F |
| 26 | Professional language | Documented | prompt + seniority-fabrication guard + factual retry | **PASS** | tests + Workflow F |
| 27 | Editable & downloadable | Conversational editing on Jobright | edit/save/copy/download `.txt` | **PARTIAL** | no conversational editing chat |
| **Application assistance** | | | | | |
| 28 | Chrome MV3 extension | Official extension | built MV3 extension, loaded in Google Chrome | **PASS** | 19 PASS / 1 BLOCKED |
| 29 | Profile sync | Documented | token-based sync with the backend | **PASS** | extension suite |
| 30 | Form detection | “all major ATS” | form engine + descriptors, **synthetic fixtures only** | **PARTIAL** | no real ATS tested |
| 31 | Field mapping | Documented | field mapping incl. ARIA comboboxes, Shadow DOM, iframes | **PARTIAL** | same |
| 32 | Autofill | 1-click autofill | assisted autofill, never overwrites blindly | **PARTIAL** | same |
| 33 | Custom questions | “complete missing answers” | screening answer library grounded in profile; AI drafting routed per user | **PARTIAL** | in-extension AI test gate intentionally off |
| 34 | Review before submission | “review and submit” | **no submit endpoint at all**; human review mandatory | **PASS** | by design |
| 35 | Application tracker | Smart tracker | applications page + events + stats | **PASS** | Workflow H |
| **Career assistant** | | | | | |
| 36 | Job-specific interview questions | Documented | `/ai/interview-prep` routed to `interview_prep` | **PASS** | tests |
| 37 | Interview preparation | Documented | `/interview` page + persistence | **PASS** | browser sweep |
| 38 | Mock interview | “AI mock interviews” | `/interview/mock` with a deterministic rubric | **PARTIAL** | rubric is not AI-scored; no auto-submission |
| 39 | Skills gap analysis | Documented | `/ai/skills-gap` + career assistant | **PASS** | tests |
| 40 | Career recommendations | Documented | `/assistant` grounded replies | **PASS** | tests |
| 41 | Improvement suggestions | Documented | match rationale + missing skills | **PASS** | E2E |
| **Dashboard & analytics** | | | | | |
| 42 | Jobs discovered | Dashboard counters | `/analytics` + `/overview` | **PASS** | browser sweep |
| 43 | Saved jobs | Counter | yes | **PASS** | |
| 44 | Applications / interviews / offers / rejections | Pipeline | application statuses + events | **PASS** | `/applications`, `/analytics` |
| 45 | Conversion rates & pipeline | Yes | computed from application events | **PASS** | `/analytics` |
| **Alerts & notifications** | | | | | |
| 46 | Configurable job alerts | Yes | notification preferences + scheduled jobs | **PASS** | `/notifications`, `/automation` |
| 47 | Deduplication / idempotent notifications | Documented | per-user dedupe keys | **PASS** | tests |
| 48 | Delivery status | Documented | notification + run records | **PASS** | |
| 49 | User-controlled scheduling | Documented | user-scheduled job rows, scheduler opt-in | **PASS** | tests |
| **AI configuration (differentiator)** | | | | | |
| 50 | Bring-your-own model | Not offered as such | **any** provider/endpoint/key, independent keys, per-task model routing, explicit fallback | **PASS** | AI report |
| 51 | Local/private option | Cloud-only | local Ollama by default, nothing leaves the machine | **PASS** | by design |
| 52 | Transparency of which model ran | Not exposed | per-request provider/model/status in the usage table | **PASS** | AI report |
| **External integrations (not provided)** | | | | | |
| 53 | Live job-board aggregation | Yes | **NOT AVAILABLE** | — | would need paid/authorized APIs and scraping permissions |
| 54 | Recruiter/company database | Yes | **NOT AVAILABLE** | — | proprietary data, not zero-cost |
| 55 | Auto-apply at scale | Yes | deliberately **NOT IMPLEMENTED** | — | product policy: human submits |
| 56 | Cloud sync/account | Yes | **NOT AVAILABLE** | — | local-first, no paid hosting |
| 57 | Real ATS site compatibility | Yes | **NOT CLAIMED** | — | only synthetic fixtures were tested |

---

## 2. Where JobPilot is now genuinely competitive

1. **AI-provider freedom** (Jobright is cloud-only): bring your own OpenAI,
   DeepSeek, OpenRouter, Gemini, Anthropic, Groq, Ollama or any compatible
   gateway; separate keys; per-task routing; explicit fallback; full attribution.
2. **Local-first privacy**: parsing, matching and (optionally) generation can run
   entirely on the machine; hosted providers need explicit consent.
3. **Transparent matching**: every score is explainable and reproducible, not a
   black box.
4. **Honest résumé intelligence**: extraction is editable, never invented; the
   original is preserved byte-for-byte; tailored output is diffed against the
   master with factual warnings.
5. **Human-controlled applications**: no submit endpoint, no CAPTCHA bypass, no
   auto-apply — a deliberate product stance.
6. **Zero cost**: no subscription, no paid API, no hosting fees.

## 3. Where Jobright remains ahead (stated plainly)

- Live multi-board job aggregation and recruiter/company data.
- Real ATS-verified autofill across production career sites (we only test local
  fixtures and say so).
- Mobile apps and cloud sync.
- A polished conversational cover-letter editor.

## 4. Prioritised next steps (not done in 3.5.0)

1. In-place edit for profile sub-records (API has POST/DELETE only today).
2. PDF/DOCX rendering of tailored resumes (needs a converter; no paid service).
3. Real ATS compatibility testing with explicit authorization on a mock ATS.
4. Multi-currency salary units.
5. OCR for scanned résumés (local, e.g. Tesseract) — currently returns empty, not
   fabricated, text.
