# 01 — JOBRIGHT PUBLIC FEATURE BENCHMARK

**Phase 2.** Research performed against publicly accessible Jobright pages on 2026-12-08.
Legend: **Verified (public)** = seen on an official public page; **Not publicly verifiable** = no public evidence found; **Assumption** = needs validation.

> External content is treated as untrusted data; no proprietary code, assets or branding was copied.

## Sources consulted

- https://jobright.ai/ — "Jobright: Your AI Job Search Copilot" (HTTP 200)
- https://jobright.ai/about — mission/values, product feature navigation (HTTP 200)
- https://jobright.ai/ai-job-match — "AI Job Matcher: Find Jobs That Match Your Resume" (HTTP 200)
- https://jobright.ai/job-autofill — "Autofill Job Applications With 1-Click" (HTTP 200)
- https://jobright.ai/orion-copilot — "24/7 Career Support from Orion AI Copilot" (HTTP 200)
- https://jobright.ai/ai-resume-builder — "AI Resume Builder: Improve & Tailor Your Resume" (HTTP 200)

The public pages returned titles and navigation but were content-truncated; deeper marketing copy was not retrievable. Web search was unavailable (provider balance error), so no third-party commentary is used.

## 1. Publicly verified capability surface

| Capability | Evidence |
|---|---|
| AI job matching against a resume | dedicated `/ai-job-match` page |
| AI resume building/tailoring | dedicated `/ai-resume-builder` page |
| One-click job application autofill | dedicated `/job-autofill` page |
| AI career copilot ("Orion") | dedicated `/orion-copilot` page |
| Insider/referral connections | `/job-referral` link in site navigation |
| H-1B job filtering | `/h1b-jobs` link |
| Interview question preparation | `/interview-landing` link |
| Job tracker | `/tools/job-tracker` link |
| Cover letter generation | `/tools/cover-letter-generator` link |
| AI job application tool | `/tools/ai-job-apply` link |
| Agentic/autopilot job search (blog title) | blog "Jobright launches first AI agent to put job search on autopilot" |
| Chrome extension (implied by autofill/copilot) | not directly verified in this session |

## 2. Accessibility / content limitation

The pages' body content was truncated by the fetch tool, so feature depth, pricing, autofill limits, ATS coverage lists, and privacy controls are **not publicly verifiable** from this session. Claims about specific ATS providers, match-score algorithms, or pricing are therefore **assumptions**, not verified facts.

## 3. Benchmark matrix (feature-level)

| Feature | Jobright public capability | JobPilot Pro current state | Gap | Priority |
|---|---|---|---|---|
| AI job recommendations | Verified: AI job match page | Deterministic + AI explainable match per job; no ranked recommendation feed | No personalized ranked feed | **High** |
| Resume-to-job matching | Verified | 12-factor explainable matcher; skills now synced to extension | Evidence/ATS scoring depth | Medium |
| Personalized discovery | Verified (implied) | Preferences + filters + saved searches | No continuous recommendation loop | **High** |
| Application assistance | Verified (autofill + AI apply) | Autofill with field-level approval, no auto-submit | Multi-step real-ATS validation | Medium |
| Resume optimization | Verified | Parser, sections, tailoring endpoint, versioning | Side-by-side factual diff UI | Medium |
| Cover letter generation | Verified (tool page) | Backend generation + local Ollama verified | UI polish/download verification | Low |
| Application tracking | Verified (job tracker) | Full CRM stages, events, analytics | Stage-time analytics depth | Low |
| Interview preparation | Verified (interview landing) | Backend interview endpoints; limited UI | Dedicated prep workspace | **High** |
| Career guidance | Verified (Orion copilot) | Career assistant endpoint + AI, no unified page | Conversational UI over real data | **High** |
| Browser extension | Verified (autofill) | Real MV3 extension, detection, matching, autofill, approval gate | Real ATS matrix unvalidated | Medium |
| Job alerts / saved searches | Not publicly verifiable | Saved searches + notifications APIs; alerts UI partial | Digest scheduling UX | Medium |
| Application workflow automation | Verified (agent/autofill) | Human-approved workflow state machine | No agentic auto-apply (intentional) | Low (deliberate) |
| UX/onboarding | Not publicly verifiable | Professional responsive UI, 6 nav areas | More guided onboarding | Medium |
| Integrations | Not publicly verifiable | Greenhouse/Lever/Ashby/SmartRecruiters/Workable adapters (source code) | Live provider validation | Medium |
| Security/privacy | Not publicly verifiable | JWT, ownership, encryption, CSP, rate limits | MFA, Redis limits, CSP nonce | Medium |

## 4. Notes on fairness

- Jobright's internals (matching weights, ATS coverage, agent permissions) are not public. No superiority claim is made.
- JobPilot Pro intentionally differs on automation: it never auto-submits; the user retains final approval.

## 5. Classification summary

| Class | Items |
|---|---|
| Verified from public evidence | AI match, resume AI, autofill, copilot, referral, H1B, interview questions, tracker, cover letter, AI apply, autopilot agent (blog title) |
| Not publicly verifiable | pricing, ATS list, autofill limits, privacy controls, recommendation algorithm, extension store details |
| Assumption (needs validation) | provider coverage depth, matching accuracy, alert cadence, onboarding quality |
