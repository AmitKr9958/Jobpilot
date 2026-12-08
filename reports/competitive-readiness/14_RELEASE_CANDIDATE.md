# 14 — RELEASE CANDIDATE

**Phase 20.** Local candidate only. Nothing pushed, deployed or tagged.

---

## 1. What changed

| Component | Version | Change |
|---|---|---|
| Web application / backend | **3.1.1 (unchanged)** | no source change in this phase |
| Chrome extension | **3.2.0 candidate** | source changed: skills/experience/education sync, no fabricated neutral AI score |
| Docs/tooling | new | 15 competitive-readiness reports; E2E harness now 23 checks |

Release must be described as **JobPilot Pro 3.2.0 candidate: application 3.1.1 + extension 3.2.0**. The verified `v3.1.1` tag, commit and published artifacts do **not** contain these changes and must not be presented as if they do.

## 2. Evidence for the candidate

| Check | Result |
|---|---|
| Extension build 3.2.0 | exit 0, `dist/manifest.json` = 3.2.0 |
| Extension E2E ×2 | **23/23 each**, exit 0 |
| Extension sync improvement | skills=4, experience=1, education=1; matched skills > 0 |
| Web E2E ×2 | 32/32 each (app unchanged) |
| Backend regression | 153 passed / 0 failed |
| No fabricated score | implemented; unavailable is explicit |
| Human approval | verified; zero submissions |

## 3. Candidate artifacts (built after this commit)

| Artifact | Where |
|---|---|
| Extension candidate ZIP | `releases/ai-jobpilot-pro-v3.2.0-extension-candidate.zip` (+ `.sha256`) |
| Competitive source candidate | `releases/jobpilot-pro-3.1.1-competitive-source-candidate.zip` (+ `.sha256`) |

Original 3.1.1 artifacts are preserved unchanged. Hashes are recorded in the sidecars and in the final response.

## 4. Branch / commits

- Branch: `competitive/3.2.0` (from `local-validation/3.1.1` @ `9022f6b`)
- Release tag untouched (`v3.1.1` → `5460cc0…`)
- No push.

## 5. Preconditions to promote this candidate

1. Validate real ATS adapters with authorized sandboxes.
2. Validate live job providers with authorized credentials.
3. Implement the high-value UX gaps (recommended feed, interview workspace, assistant page, alerts).
4. Security hardening (CSP nonce, shared rate limit, OpenAPI gating, MFA) and `pg_trgm` index with rollback test.
5. Hosted staging (currently blocked) and a full hosted acceptance run.

## 6. Classification

| Class | Items |
|---|---|
| Implemented | extension 3.2.0 changes |
| Tested | extension/web/backend suites |
| Passed | all executed |
| Not executable | provider/ATS/staging due to access |
| Future | UX gaps and hardening |

## 7. Verdict

**Candidate only** — a tested local extension improvement on top of the unchanged 3.1.1 application. Not a promoted release.
