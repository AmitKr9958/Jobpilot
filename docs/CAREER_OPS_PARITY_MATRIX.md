# CAREER-OPS ↔ JOBPILOT PRO PARITY MATRIX

**Snapshot:** 2026-12-25 (IST)  
**JobPilot branch/base:** `remediation/production-final-20261225` / `0d1bee8`  
**Reference:** `career-ops-hq/career-ops` at `9f657a7a14e95df7462d3cc645533befdd6a2f8d` (read-only clone at `.tmp/career-ops-reference`; upstream unmodified)  
**Status legend:** PASS = evidence-backed; PARTIAL = real implementation but acceptance incomplete; FAIL = not implemented or not demonstrated; BLOCKED = external dependency.

This matrix replaces the earlier all-green matrix. That earlier version was not accurate: it described a legacy `available=False` discovery stub as implemented live discovery and claimed several features existed without executable evidence.

## 0. Licensing and reuse

- Career-Ops is MIT-licensed: `Copyright (c) 2026 Santiago Fernández de Valderrama`; its `LICENSE` requires preserving the copyright and permission notice in copies/substantial portions.
- This pass **did not copy or adapt Career-Ops source code**. The mapping below is from read-only inspection. No dependency on the upstream checkout was added.
- JobPilot currently has no root license declaration. Before any future code reuse, add a `THIRD_PARTY_NOTICES` containing the full MIT text, source URL and commit SHA. The Career-Ops trademark policy reserves commercial product names/logos; keep the JobPilot name and do not imply endorsement.
- Separate data/assets can have different terms; do not assume the code license covers Career-Ops provider catalogs, employer data, fonts, or templates.

## 1. Architectural difference that matters

Career-Ops is primarily an **agent-instruction system**: Markdown modes direct an AI coding CLI, with Node scripts providing deterministic gates and file mutations. Its web app is a local-first view over the same user-owned files.

JobPilot is a **multi-user FastAPI + relational DB + Next.js** application. It should adopt Career-Ops verifiable invariants (evidence gates, canonical write paths, audit history, explicit submit guards) rather than cloning the file-based architecture. Statuses below measure capability/behavior, not file-format similarity.

## 2. Capability matrix

| Capability | Career-Ops actual mechanism (reference evidence) | JobPilot current implementation (evidence) | Status | Remaining parity gap |
|---|---|---|---|---|
| Public job discovery | Zero-token provider registry; ~209 provider modules for public ATS APIs, RSS, HTML/JSON feeds; `providers/_registry.mjs`; `scan.mjs` | Seven public adapters: Arbeitnow, Remotive, Himalaya search API, Adzuna (key required), Greenhouse, Lever, Ashby. `backend/app/services/job_sources.py`; legacy `job_discovery.py` now delegates. Live Greenhouse evidence. | **PARTIAL** | Far fewer providers; no Workday or enterprise coverage; no live per-provider health probe. |
| Provider safety/precision | Host allowlists, page caps, retries, robots/HTTP guards, liveness checks, URL/company-role dedup memory | Himalayas HTTPS host validation, whole-token/title filter, bounded pages, transient retry, expiry exclusion, DB URL/extern dedupe. | **PARTIAL** | No per-posting liveness/redirect checker, no robots checker, no provider-health surface beyond descriptors. |
| Explainable evaluation | Holistic 1–5 judgment with five dimensions, Blocks A–H evidence tables, requirement importance, hard stops, confidence, controlled YAML contract (`modes/_shared.md`, `modes/oferta.md`, `batch/batch-prompt.md`, `lib/score-action.mjs`) | Deterministic weighted 0–100 score with nine factors, subscores, rationale, matched/missing skills and recommendation. `backend/app/services/match.py`; persisted score verified. | **PARTIAL** | No requirement-by-requirement JD quotes/importance/hard stops/confidence or legitimacy scoring. |
| Master profile/evidence hierarchy | User-owned primary files; explicit provenanced story bank; master-profile index; deterministic fact gates (`cv.md`, `verify-cv-facts.mjs`, `modes/master-profile.md`) | User/profile/resume APIs, parsing, versions/comparison; database ownership and tests remain green. | **PARTIAL** | No complete USER_APPROVED→VERIFIED→DERIVED→NEEDS_INPUT→EXPIRED evidence layer enforced across all generation. |
| Resume tailoring and PDF/DOCX | Structured JSON render payload, fact gate, deterministic HTML builder, Playwright PDF, page budget, ATS variant | Existing resume upload/parse/generate-version/compare endpoints and tests. | **PARTIAL** | No fresh end-to-end tailored resume/PDF/DOCX/fact-gate acceptance in this pass; do not rely on old static reports. |
| Cover letters | `generate-cover-letter.mjs` shares `assertFacts()` and PDF pipeline; drafting prompts ask gaps first | Local Ollama cover-letter test passed with a real response; existing cover-letter guard tests stay green. | **PARTIAL** | Fact/provenance guard is narrower than Career-Ops; no full job-specific UI generation/version/facts acceptance this pass. |
| Application kit | Bundled workspace drafts cover letter, answers, outreach and CV; tracks atomic kit state (`web/.../application-kit/route.ts`) | Separate resume, cover-letter, screening and tracker APIs exist. | **PARTIAL** | No equivalent atomic "prepare kit → human review → mark tracker" bundle validation. |
| Screening answers | Answers stored in report, sourced from primary files, fact-gated, required-field sweep (`modes/apply.md`; `/api/answers`) | Agent screening/knowledge tests pass in baseline; extension has sensitive-field approvals. | **PARTIAL** | No fresh reusable answer-library acceptance; source/confidence/last-verified/sensitive gates not exercised end to end. |
| Application tracking | Canonical Markdown tracker, fixed states, serialized atomic updates and status log (`set-status.mjs`, `merge-tracker.mjs`) | Application model/events, pipeline APIs and frontend tracker routes. | **PARTIAL** | No fresh complete pipeline/event/export acceptance; atomic-write parity not re-proven. |
| Follow-up and outcomes | Cadence engine (`followup-cadence.mjs`), follow-up pins, reply classification, outcome journals | Application reminder/event fields and notification surfaces exist. | **PARTIAL / FAIL for cadence** | No equivalent computed cadence engine, reply→proposed-status workflow or outcome journal acceptance this pass. |
| Interview preparation | Research-grounded prep, question bank, one-at-a-time practice, debrief, calendar `.ics` planning | Interview records, generation/prep endpoints, mock-interview tests. | **PARTIAL** | No fresh complete prep/practice/debrief/ICS journey; evidence grounding is not at the same depth. |
| Company/contact/referral | `deep` research prompt, explicit contacts schema, LinkedIn export join, company-history evidence; no invented identities | Company models and company-intel APIs/components exist; no separate verified contact/referral workflow found. | **PARTIAL / FAIL for referrals** | No full contacts/referral/outreach-with-consent feature; do not claim referral parity. |
| Web workflow and app routes | Local Next.js view; Pipeline, Apply workspace, Today, analytics, config, assistant; loopback access model | Next.js 16.5 frontend; 34 static routes built; jobs page wired to real discovery; lint/typecheck pass. | **PARTIAL** | No fresh complete browser journey, account export/deletion and every-route acceptance; hosted API unhealthy. |
| Scheduler/workflow execution | Scanner-only scheduled runner with cadence/run history; no evaluation/application from schedule | APScheduler + GitHub Actions task endpoint; refresh saved jobs, cleanup, alert digests, score boost. Per-user isolation bug fixed. | **PARTIAL / hosted BLOCKED** | GitHub scheduler secrets absent; saved-job refresh validates local status, not live posting; no full user-timezone digest acceptance. |
| Multi-agent lifecycle | Mode routing plus batch workers/resume numbers; not a database job queue | Agent models, queues, attempts, settings, worker, assisted queue and tests. | **PARTIAL** | No fresh complete pause/resume/emergency-stop/retry lifecycle acceptance; no cross-system idempotency proof. |
| AI provider local-first | Prompt-driven local/provider adapters; optional hosted evaluators | Local Ollama default; live health/chat/cover-letter tests pass. Hosted Render blueprint defaults **off**, not a paid provider. | **PASS (local)** | Full browser/extension AI task paths remain unverified; hosted provider use requires explicit user setup/consent. |
| Human-in-the-loop safety | Fill/draft then stop; web submit guard blocks submission actions by construction | Existing auto-submit confirmation gate and approval tests; extension fixture checks confirm manual review and block sensitive fields. | **PASS (code/tests)** | Not validated in real employer portals; actual Google Chrome Developer Mode install unverified. |
| MCP | Not a primary Career-Ops surface; external plugins optional | MCP server translates tools to real backend HTTP calls; existing tests pass. | **PARTIAL** | No live hosted MCP client session; authentication/error-path acceptance not repeated this pass. |
| Licensing/clean-room | MIT + trademark policy + separate data terms | No upstream code copied; JobPilot has no root license yet. | **PASS (summary only)** | Add notices before reuse; obtain legal/product-owner decision on JobPilot licensing. |

## 3. Priority gaps after this pass

1. **Truth gate for every generated artifact** — enforce candidate-profile evidence and fact checks on resume, cover letter, screening answers, interview prep and outreach; reject unsourced claims.
2. **Requirement-level evaluation contract** — keep the deterministic 0–100 score, add JD quotes, importance, confidence, hard stops, work-authorization/eligibility and a versioned decision policy.
3. **Pre-apply and liveness gates** — confirm live postings/employer identity, deduplicate company/role history and surface source freshness/health.
4. **Complete application-kit lifecycle** — bundle CV, letter, answers, outreach, review state and tracker transition with audit/idempotency.
5. **Follow-up/reply/outcome lifecycle** — computed cadence, explicit pins, sent history, reply suggestions, outcomes.
6. **Contacts/company evidence** — opt-in contacts, consent, saved-contact lookup, fact-only company responsiveness; do not invent identities or emails.
7. **Real Chrome and full journey acceptance** — Chrome Developer Mode installation, live staging synthetic journey, every critical route/state persisted.
8. **Deployment/recovery/security closure** — GitHub scheduler secrets, healthy Render/Neon, backup/restore drill, complete dependency/secret review.

## 4. Evidence

- Implementation tracker and exact commands: [PRODUCTION_EXECUTION_TRACKER.md](PRODUCTION_EXECUTION_TRACKER.md)
- Advanced test results and blockers: [END_TO_END_TEST_EVIDENCE.md](END_TO_END_TEST_EVIDENCE.md)
- Hosted state: [DEPLOYMENT_VERIFICATION.md](DEPLOYMENT_VERIFICATION.md)
- Live artifact: [evidence/live-discovery-2026-12-25.json](evidence/live-discovery-2026-12-25.json)

**No Career-Ops code was integrated or copied in this pass; the table intentionally distinguishes verified behavior from roadmap items.**
