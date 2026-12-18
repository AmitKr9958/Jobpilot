# Competitive Acceptance Report â€” JobPilot Pro 5.0

**Date:** 2026-12-18 Â· **Scope:** the Part-14 acceptance criteria, scored against measured evidence.
**Method:** repository tests and scripts only. Competitor capabilities are *not* reproduced here; see
`docs/COMPETITIVE_FEATURE_BENCHMARK.md` for the URL-tagged matrix.

---

## 1. Acceptance criteria

| Area | Requirement | Status | Evidence |
|---|---|---|---|
| Web app | All core workflows functional | **Met (core)** | dashboard, discover, recommended, saved, applications, profile, resume, cover letters, interview, assistant, automation, agent, assisted queue, bulk queue, MCP, ops, analytics, skills gap, activity â€” 32 built pages |
| Web app | All 24 listed pages | **Partial** | admin UI and MCP credential UI absent; no user-management API exists to back them honestly |
| Extension | Real Chrome tests pass | **Met** | CDP 19 pass / 0 fail / 1 opt-in blocked |
| Job discovery | Source provenance + dedupe verified | **Met** | public-API adapters with attribution; canonical URL dedupe tested (`test_links.py`) |
| Matching | Transparent, evidence-based scores | **Met** | weighted subscores + matched/missing skills, exposed in UI/MCP; deterministic |
| Resume parsing | Reviewable and versioned | **Met** | parse â†’ sections â†’ review; versions + compare endpoints; AES-GCM at rest |
| AI screening | No unsupported factual claims in tests | **Met (contract)** | 67 assertions incl. hallucination rejection, contradictions, unknown â†’ question |
| AI screening | Accuracy on unseen questions | **Not met** | no labelled evaluation set; stated as future work |
| ATS detection | Measured precision and recall | **Met** | P 0.933 / R 0.933 / F1 0.933 (Lever 1.00, Greenhouse 0.90, Ashby 0.90) |
| Autofill | Correct fields only; user review | **Partial** | detection/typing measured; *meaning* (right value in right field) not measured live |
| Submission | Explicit authorisation enforced | **Met** | consent marker + worker gate + browser `authorized:true`; MCP has no submit tool |
| Application tracking | No false submitted statuses | **Met** | submission recorded only after validation + confirmation evidence; duplicates blocked |
| MCP | Authenticated and permission-controlled | **Met** | 24 tools, JWT per request, stdio-only, no submit capability |
| Security | No unresolved critical/high defects | **Met (review)** | 0 critical/high in code review; no dependency CVE scan was run |
| Recovery | No duplicate or unauthorised actions | **Met** | browser kill â†’ 503, restart â†’ recovery, duplicate queue `created=0`, emergency stop |
| Performance | Meets documented local budget | **Met** | backend 135 MB / 5.3 s warm; frontend 88 MB / 5.3 s; AI 147 s cold is the constraint |
| Privacy | No unnecessary external transfer | **Met** | local inference; only explicitly configured providers; public job APIs otherwise |

## 2. Measurable comparison (where evidence exists)

| Dimension | JobPilot 5.0 | Simplify | Jobright |
|---|---|---|---|
| Cost to use | **$0** | free tier + $19.99/wk | free tier, limits undisclosed |
| Inference location | **local (Ollama)** | cloud | cloud (4 named vendors) |
| Submission default | **off + consent marker** | optional auto-submit | docs say user submits |
| MCP access | **24 local tools** | free MCP with daily caps | none public |
| Live ATS accuracy | **0.933 F1 measured (3)** | claims 100+ portals | claims 6 ATS |
| Index breadth | 6 sources | 100k+ sites | 8M+ jobs |
| H-1B intelligence | none | filter | DOL dataset |

**The only defensible superiority claims are cost, privacy, submission safety and measured
transparency.** Scale, portal breadth and visa data are conceded.

## 3. What this report deliberately does not claim

- No "beats Simplify/Jobright" overall verdict â€” the evidence is asymmetric (their internals are not
  testable).
- No accuracy figure for autofill *meaning* or unseen screening questions.
- No multi-user, load, or hosted-deployment validation.

## 4. Reproduce

```powershell
cd backend; python -m pytest app/tests -q          # 511 passed / 7 skipped
cd ..\frontend; npm run build                     # 32 pages
cd ..; node apps\extension\tests\run-chrome-cdp.mjs  # 19/0/1
node scripts\ats_accuracy.mjs                     # P/R/F1 0.933
```

