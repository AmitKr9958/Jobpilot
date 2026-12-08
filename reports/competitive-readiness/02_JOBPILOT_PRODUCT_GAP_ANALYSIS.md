# 02 — JOBPILOT PRODUCT GAP ANALYSIS

**Phase 2/3.** Compared against the public Jobright surface (see `01`). Focus: highest user value vs. cost, using only implementable, testable gaps.

---

## 1. Gap matrix

| # | Capability | Jobright (public) | JobPilot Pro (current) | Gap | Priority | This phase |
|---|---|---|---|---|---|---|
| G1 | Ranked AI recommendation feed ("which jobs should I apply to?") | AI Job Match page | Per-job explainable match; registry + filters; no ranked "recommended" feed | No daily ranked queue | High | NOT IMPLEMENTED (design recorded) |
| G2 | Extension matching quality | AI match + resume | Deterministic 12-factor matcher; profile sync previously imported identity only | Skills/experience missing in extension match | **High** | **IMPLEMENTED + TESTED** |
| G3 | Transparent AI status | not public | Extension silently stored neutral 50 when AI unavailable | Fabricated-looking score | **High** | **IMPLEMENTED** |
| G4 | Interview preparation workspace | dedicated interview page | Backend interview endpoints; limited UI | No prep workspace UI | High | NOT IMPLEMENTED |
| G5 | Conversational career assistant over real data | Orion copilot | Backend `/ai/career-assistant`; no unified assistant page | Missing UX | High | NOT IMPLEMENTED |
| G6 | Job freshness provenance | not public | `posted_date`, `created_at`, `updated_at`, `source_reviewed` exist in API; UI shows posted only | Provenance not surfaced | Medium | PARTIAL (data verified; UI unchanged) |
| G7 | Unified job normalization | not public | Source adapters + canonical schema + URL/source unique keys | Live provider validation absent | Medium | NOT EXECUTED (external) |
| G8 | Deduplication | not public | Unique `url`, unique `(extern_id, source)`, discovery dedupe | Cross-source fuzzy dedupe limited | Medium | NOT IMPLEMENTED |
| G9 | Job alerts/digests | not public | Saved searches + notifications APIs | Digest scheduling/UX partial | Medium | NOT IMPLEMENTED |
| G10 | Resume tailoring comparison | "Improve & tailor" | Backend tailor + versions; no side-by-side diff UI | Comparison UI | Medium | NOT IMPLEMENTED |
| G11 | Application analytics | job tracker | Pipeline metrics + events | Stage-time analytics limited | Low | NOT IMPLEMENTED |
| G12 | Real ATS coverage | autofill page | Adapters exist; only mock validated | Provider validation | Medium | NOT EXECUTED (external) |
| G13 | Multi-step/dynamic forms | autofill | Step detector + universal engine; single-page validated | Real multi-step validation | Medium | NOT EXECUTED |
| G14 | Security hardening | not public | CSP inline, memory rate limit, OpenAPI, no MFA | Known | Medium | NOT IMPLEMENTED (documented) |
| G15 | Search indexing | not public | ILIKE sequential scans | `pg_trgm` index | Medium | NOT IMPLEMENTED |

## 2. What was implemented and verified this phase

| Change | Why | Verification |
|---|---|---|
| Extension backend sync now imports **skills, work experience, education** into `candidate_profile` | Both products must match against the same facts; previously extension matching saw only identity fields | extension E2E: `skillsSynced>=4`, `experienceSynced>=1`, `educationSynced>=1`; `MATCH_SCORE` now reports matched skills > 0 |
| Extension detection **no longer fabricates a 50 match score** when AI is unavailable | Explicit product requirement; neutral scores mislead users | code: `generateJobMatchScore` returns `number | null`; unavailability stored as `matchScoreUnavailable` |
| Extension candidate version **3.2.0** | Source changed; never claim old 3.1.0 artifact contains it | built `dist`, manifest 3.2.0, E2E re-run |
| Regression tooling upgraded | Prove the improvement | `scripts/extension_e2e.mjs` now 23 checks per run |

## 3. Recommended next milestones (not executed)

1. Ranked recommendation feed using deterministic scores + freshness (G1).
2. Interview preparation page and career-assistant page over authenticated data (G4/G5).
3. Surface job provenance/freshness in the UI and add first-class `first_discovered_at` (G6).
4. `pg_trgm` migration + measured search improvement (G15).
5. Side-by-side resume comparison UI (G10).
6. Alert digest scheduler with idempotency (G9).

## 4. Assessment

The product already has the hard parts (real matching, real extension, real tracker, real AI, human-approval automation). The largest remaining competitive gaps are **UX-level**: recommendation feed, interview workspace, assistant page, and provenance surfacing - not missing engines. External ATS/live-source validation remains blocked.
