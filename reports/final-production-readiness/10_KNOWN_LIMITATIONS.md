# 10 — KNOWN LIMITATIONS AND REMAINING RISKS

| Area | Limitation | Severity |
|---|---|---|
| Live providers | Live third-party job APIs not validated (no credentials/authorization) | External blocker |
| ATS | Real ATS pages not automated/tested; adapters exist, only local mock validated | External blocker |
| Deployment | Not deployed; cloud access/approval/Redis required | External blocker |
| MFA | Not implemented; safe design only | Medium |
| CSP styles | `style-src 'unsafe-inline'` required by framework | Medium |
| Rate limiting | Shared Redis absent; fail-closed guard active | Medium |
| Search perf | pg_trgm indexes added but no measured gain at tested selectivity; production benchmark needed | Low |
| Alerts | Daily matched-jobs digest; no configurable cadence/filter UI or email delivery | Low |
| Résumé compare | Section-level text diff; no visual PDF/DOCX diff or accept/reject workflow | Low |
| Mock interview | Deterministic rubric; no AI free-form evaluation/voice | Low |
| Extension profile | Verified in dedicated Chrome profile; manual load needed in the user's normal profile | Operational |

No production-readiness claim is made from local evidence.
