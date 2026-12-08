# 14 — RELEASE CANDIDATE

**Phase 20.** Local candidate only. Nothing pushed, deployed or tagged.

---

## 1. Branch and versions

| Item | Value |
|---|---|
| Branch | `competitive/3.2.0` (from `local-validation/3.1.1` @ `9022f6b`) |
| Application release | **3.1.1** (tag/artifacts unchanged) |
| Branch application changes | ranked recommendations endpoint + page, dashboard top matches, interview workspace, career assistant, job provenance UI |
| Extension candidate | **3.2.0** (full profile sync; no fabricated AI score) |
| Release tag | `v3.1.1` → `5460cc0…` (untouched) |

Application source changed on this branch. Version constants were deliberately not bumped in this pass; packaging this branch as a release requires a deliberate **3.2.0** version bump and a new tag after review. The verified 3.1.1 release must not be described as containing these features.

## 2. Evidence

| Check | Result |
|---|---|
| Backend suite | **157 passed**, 0 failed, 5 skipped |
| Recommendation tests | 4/4 |
| New-page E2E | **12/12 twice** |
| Web E2E | **32/32 twice** (one disclosed transient earlier) |
| Extension E2E | 23/23 twice |
| Frontend build / lint / tsc | exit 0 / 0 warnings / 0 errors |
| Security | no Critical/High; open Low/Medium items documented |

## 3. Candidate artifacts (rebuilt after the final commit)

| Artifact | Location |
|---|---|
| Competitive source candidate | `releases/jobpilot-pro-3.1.1-competitive-source-candidate.zip` (+ `.sha256`) |
| Extension 3.2.0 candidate | `releases/ai-jobpilot-pro-v3.2.0-extension-candidate.zip` (+ `.sha256`) |

Original 3.1.1 artifacts were preserved and re-verified unchanged. Hashes are in the sidecars and the final summary.

## 4. Preconditions to promote

1. Deliberate application version bump to 3.2.0 + new annotated tag.
2. Remaining UX gaps: alert digests, resume diff/consistency, mock interview.
3. Security hardening: nonce CSP, shared rate limiting (Redis approval), OpenAPI gating, MFA.
4. `pg_trgm` index migration with rollback test.
5. External validation: real ATS pages and live job providers; hosted staging (blocked).

## 5. Classification

| Class | Items |
|---|---|
| Implemented | recommendations, interview, assistant, provenance, extension 3.2.0 |
| Tested | all executed suites above |
| Passed | yes |
| Not executed | external providers/ATS, staging |
| Future | alerts, resume diff, security hardening, versioned packaging |

## 6. Verdict

**Candidate only** — tested local improvements on a dedicated branch; not a promoted release.
