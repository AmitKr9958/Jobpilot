# 15 — KNOWN LIMITATIONS AND BLOCKERS

| Item | Status |
|---|---|
| Staging / hosted deployment | **NOT DEPLOYED — CLOUD ACCESS AND EXPLICIT AUTHORIZATION STILL REQUIRED** |
| Database optimization (pg_trgm, indexes, benchmarks, rollback test) | NOT IMPLEMENTED (P2 deferred) |
| MFA (TOTP + recovery) | NOT IMPLEMENTED (safe deferral, design documented) |
| Real ATS provider validation | BLOCKED (external access) |
| Live job-provider discovery | BLOCKED (credentials/authorization) |
| Email notification delivery | NOT IMPLEMENTED (no authorized integration) |
| Résumé comparison UI browser E2E | NOT EXECUTED (backend contract tested) |
| Mock interview AI free-form evaluation | NOT EXECUTED (deterministic rubric only) |
| Report digest for arbitrary saved-search filters | PARTIAL (existing daily matched-jobs digest) |
| Hash CSP rebuild requirement | Any new inline script requires a rebuild to regenerate hashes |

No production-readiness claim is made from local evidence.
