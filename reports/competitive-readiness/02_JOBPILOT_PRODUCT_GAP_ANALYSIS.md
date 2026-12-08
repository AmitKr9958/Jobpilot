# 02 — JOBPILOT PRODUCT GAP ANALYSIS

**Phase 2/3.** Compared against the public Jobright surface (see `01`), then updated after the second implementation pass.

---

## 1. Gap matrix (post-implementation)

| # | Capability | Jobright (public) | JobPilot Pro | Gap | Status |
|---|---|---|---|---|---|
| G1 | Ranked AI recommendation feed | AI Job Match page | `GET /api/v1/jobs/recommended` ranks up to 100 active jobs deterministically; `/recommended` page + dashboard "Top matches" | No AI-narrated feed | **IMPLEMENTED + TESTED** |
| G2 | Extension matching quality | AI match + resume | Full profile sync (skills/experience/education) feeds the 12-factor matcher | — | **IMPLEMENTED + TESTED** |
| G3 | Transparent AI status | not public | No fabricated neutral score; AI unavailability explicit | — | **IMPLEMENTED** |
| G4 | Interview preparation workspace | dedicated page | `/interview`: job-specific prep, focus skills, STAR checklist, recorded rounds, deterministic fallback | Mock interview/feedback | **IMPLEMENTED (v1)** |
| G5 | Conversational career assistant | Orion copilot | `/assistant`: grounded chat over authenticated profile/job context; provider badge; graceful unavailable state | Long-term memory | **IMPLEMENTED (v1)** |
| G6 | Job freshness/provenance UI | not public | Jobs cards show posted date, first-discovered date, source and "Source checked" | last-verified timestamp | **IMPLEMENTED** |
| G7 | Unified job normalization | not public | Source adapters + canonical schema | Live provider validation | EXTERNAL BLOCKED |
| G8 | Deduplication | not public | URL + (extern_id, source) unique, in-run dedupe | Cross-source fuzzy dedupe | PARTIAL |
| G9 | Job alerts/digests | not public | Saved searches + notifications APIs | Digest scheduler/UX | NOT IMPLEMENTED |
| G10 | Resume tailoring comparison | "Improve & tailor" | Tailoring endpoints, versions | Side-by-side diff + factual check | NOT IMPLEMENTED |
| G11 | Application analytics | job tracker | Pipeline metrics/events | Stage-time/source analytics | PARTIAL |
| G12 | Real ATS coverage | autofill page | Adapters exist; mock validated | Provider validation | EXTERNAL BLOCKED |
| G13 | Multi-step/dynamic forms | autofill | Step detector + universal engine | Real multi-step validation | EXTERNAL BLOCKED |
| G15 | Search indexing | not public | ILIKE scans | `pg_trgm` index | NOT IMPLEMENTED |

## 2. Changes delivered in this pass

| Change | Evidence |
|---|---|
| Backend ranked recommendations endpoint (deterministic, explainable, user-scoped) | `test_recommendations.py` 4/4 passed; backend suite 157 passed |
| Recommended page with match %, matched/missing skills, rationale, save action | new-page E2E 12/12 twice |
| Dashboard "Top matches for you" preview | new-page E2E |
| Interview preparation workspace (prep + STAR checklist + rounds) | new-page E2E |
| Career assistant page (grounded, graceful failure) | new-page E2E |
| Job provenance surfaced (posted / first discovered / source / source checked) | new-page E2E |
| Extension 3.2.0: full profile sync; no fabricated neutral score | extension E2E 23/23 twice |

## 3. Remaining high-value work

1. Alert digest scheduler with idempotency/pause (G9).
2. Side-by-side résumé diff + factual consistency checker (G10).
3. Mock interview + feedback; long-term assistant memory (G4/G5 v2).
4. Cross-source fuzzy dedupe (G8).
5. `pg_trgm` index + measured plans (G15).
6. Security hardening: nonce CSP, shared rate limiting (Redis needs approval), OpenAPI gating, MFA.
7. Provider/ATS validation (external).

## 4. Assessment

The largest competitive UX gaps (recommendation feed, interview workspace, assistant page, provenance) are now implemented and tested locally. Remaining gaps are medium/low-value or externally blocked, which is why the verdict is **B** rather than A.
