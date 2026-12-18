# Competitive Feature Benchmark — JobPilot Pro 5.0 vs Simplify & Jobright

**Date:** 2026-12-18 · **Method:** public product pages, help centres and published privacy/legal pages. No login, no scraping of private data, no reverse engineering of APIs.
**Rule:** every competitor cell carries a confidence tag. Unknown stays unknown.

Legend: `[confirmed: URL]` public page states it · `[inferred]` reasonable reading, not stated · `[unknown]` could not verify.

---

## 1. Capability matrix

| Capability | Simplify Copilot | Jobright AI | JobPilot Pro 5.0 (this repo) |
|---|---|---|---|
| **Job discovery** | 100,000+ company career sites, updated hourly `[confirmed: simplify.jobs/md/ai-job-search]` | 8M+ jobs, "200K+ career sites", updated hourly `[confirmed: jobright.ai, /remote-jobs]` | 6 permitted sources: Arbeitnow, Remotive, Adzuna, Greenhouse/Lever/Ashby board APIs. **No scraping**, no LinkedIn. Breadth is the gap. |
| **Filters** | experience, education, salary, clearance, H-1B, hide-applied `[confirmed: /md/ai-job-search]` | location, remote, type, salary, experience, work model `[confirmed: /ai-job-match]` | keyword, location, remote, salary, employment type, plus saved job preferences (work mode/level/mCTC). |
| **Match explanation** | score + "Partial fit" naming the widened preference + Resume Score keywords `[confirmed: /md/ai-job-search]` | score with experience/skills/seniority/industry breakdown `[confirmed: /ai-job-match]` | deterministic weighted subscores + matched/missing skills, exposed in UI, MCP and drawer. **Local, no cloud call.** |
| **Resume parsing** | import/build; multiple uploaded resumes are Simplify+ only `[confirmed: help/5623502]` | tailors an uploaded resume `[confirmed: /ats-resume-checker]` | PDF/DOCX/TXT parse, encrypted at rest, versioning + comparison, review-before-activate. Scanned PDFs stay empty (no OCR). |
| **Resume tailoring** | per-job AI tailoring with accept/revert `[confirmed: /md/resume-builder]` | AI editor + ATS checker `[confirmed: /ats-resume-checker]` | per-job version via local model; original preserved; explicit activation. |
| **Cover letters** | yes, templates `[confirmed: /md/cover-letter-builder]` | inside Orion chat `[confirmed: /tools/cover-letter-generator]` | endpoint + UI + MCP tool; grounded in profile facts. |
| **Chrome extension** | autofills 100+ portals, multi-page `[confirmed: help/2415391]` | Workday/Greenhouse/Lever/iCIMS/Ashby/Workable `[confirmed: /job-autofill]` | MV3, Chrome-only; module adapters. **Measured live accuracy 0.933** (Lever 1.00, Greenhouse 0.90, Ashby 0.90); Workday unverified. |
| **Auto-submit** | optional "continue and submit automatically"; Autopilot credits `[confirmed: help/2415391, /md/ai-auto-apply]` | marketing says Agent applies; docs say user submits `[conflict: /ai-agent vs /job-autofill]` | **OFF by default**; requires `auto_submit=true` **and** a user-confirmation timestamp; worker and browser service both enforce; MCP has no submit tool. |
| **AI location** | unnamed model/inference providers; extension caches profile locally `[confirmed: simplify.jobs/privacy]` | OpenAI, Anthropic, Google Cloud AI, AWS AI `[confirmed: /legal/privacy]` | Ollama local-first; 14-provider gateway with explicit `paid` flags; **no automatic paid fallback**. |
| **Screening answers** | AI-assisted, paywalled `[confirmed: help/4455305]` | Orion assistant `[confirmed: /orion-copilot]` | 17-category classifier, approved-fact provenance, hallucination rejection, unknown → question. 67 contract assertions. |
| **Tracking** | tracker + funnel chart + PNG export `[confirmed: help/6486416]` | 5 statuses + external job upload `[confirmed: /tools/job-tracker]` | tracker with status history, duplicate prevention, append-only activity, **no "submitted" without confirmation**. |
| **Analytics** | funnel and resume performance `[confirmed: /job-application-tracker]` | not documented `[unknown]` | `/analytics` + `/ops` (health, sources, queue, provider, funnel). |
| **MCP / agent access** | free MCP capped (25 searches/40 details/70 actions daily) `[confirmed: /llms.txt]` | none public `[unknown]` | **24 local stdio tools**, per-user JWT read per request, no public endpoint, no submission capability. |
| **Pricing** | free tier + $19.99/wk … $89.99/3mo `[confirmed: help/4455305]` | no public consumer pricing page; limits undisclosed `[confirmed: failed fetches]` | **$0**, no subscription, no paid dependency required. |
| **Data residency** | cloud + local extension cache `[confirmed: privacy]` | cloud `[confirmed: privacy]` | everything local: SQLite/PostgreSQL on the machine, encrypted resume artifacts, no telemetry. |
| **Visa / H-1B data** | H-1B filter `[confirmed: /md/ai-job-search]` | DOL-derived H-1B history `[confirmed: /h1b-jobs]` | **absent** — honest gap; could be added from public DOL data later. |

## 2. Where JobPilot genuinely outperforms (measurable)

| Area | Why | Evidence |
|---|---|---|
| Cost | $0 required; no credits, no card | this repo runs fully on Ollama + local DB |
| Privacy | scoring, parsing and drafting never leave the machine | provider gateway + no telemetry |
| Submission safety | two independent gates + confirmation marker | tests + worker/browser code |
| Explainability | weighted subscores + matched/missing, reproducible offline | `docs/ATS_CLASSIFICATION_ACCURACY.md` |
| Agent access | 24 MCP tools locally, authenticated per user | `mcp/jobpilot_mcp.py` |
| Honest measurement | accuracy and limitations published, not marketed | ATS/AI/perf reports |

## 3. Where it cannot win (yet) — stated plainly

1. **Index scale.** 100k–200k+ sites versus six permitted sources. This is infrastructure and legal
   work, not a code tweak; scraping LinkedIn would break the product's own rules.
2. **Portal breadth.** Competitors claim 100+ autofill portals; this repo has measured 3 of its
   adapters on live forms (0.933 F1). Fixture coverage exists for more, unverified live.
3. **H-1B sponsorship intelligence.** Jobright's DOL dataset is a real moat; this repo has none.
4. **Recruiter/company intel, referral networks.** Neither implemented nor planned here.
5. **Cloud AI quality.** A 3B local model is not GPT-4-class; the trade is privacy and cost, not
   quality. Screening compensates with deterministic facts and refusing to guess.

## 4. What "better" means here

Not "more features". The defensible claims are: zero cost, on-device inference, verifiable submission
safety, and published accuracy. The scale and data moats are conceded rather than imitated.

## 5. Verification of competitor claims

| Claim | Confidence | Source |
|---|---|---|
| Simplify 100k+ sites hourly | confirmed | simplify.jobs/md/ai-job-search |
| Simplify Autopilot credits & paywall | confirmed | help.simplify.jobs/4455305 |
| Jobright cloud LLM vendors | confirmed | jobright.ai/legal/privacy |
| Jobright DOL H-1B data | confirmed | jobright.ai/h1b-jobs |
| Jobright auto-submit behaviour | **unresolved** | marketing vs docs conflict |
| Jobright consumer pricing | unknown | no public page |
