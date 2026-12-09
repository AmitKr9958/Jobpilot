# 04 — COVER LETTER ACCURACY

Two different jobs, local Ollama only (₹0):

| Job | Company | Chars | Latency | Company mentioned | Fabricated seniority | Invented metrics |
|---|---|---:|---:|---|---|---|
| 11 — Junior Business Development Executive (DACH) | Statista | 1,941 | 163 s | **PASS** | none | none |
| 3 — Graduate Recruitment Analyst | Canonical_Managed_Posts | 2,073 | 207 s | **PASS** (after fix) | none (after fix) | none |

## Initial defect (critical, fixed)

The first generated letter for job 3 said “As a recent graduate with a Bachelor's degree…”, contradicting the candidate (Senior Power BI Developer, 7 years). Root cause: prompt only used `profile.experience` (empty for API-built profiles) and lacked seniority rules; the model copied the job ad’s graduate framing.

## Fix

- Prompt now includes verified experience/education/certifications, actual seniority/years, and explicit “NEVER describe the candidate as a recent graduate/student/intern/entry-level unless the profile says so”.
- Runtime guard `cover_letter_factual_violations()` detects first-person seniority/education fabrications; one strict retry, then a factual template fallback (never returns fabricated claims).
- 4 regression tests (`test_cover_letter_guard.py`) pass.
- Re-verification: both letters factual, correct company mentioned, no new percentage metrics.

## Limitations

- Company string in test data was synthetic (`Canonical_Managed_Posts`); letters use "Canonical".
- AI latency is minutes on CPU-only Ollama; deterministic template fallback is fast but generic.
- Contact placeholders may appear when profile lacks details.
