# 07 — DATABASE AND SYSTEM RELIABILITY

| Check | Result |
|---|---|
| Backend health/readiness | 200 / ready, `database=ok`, `schema=ok` |
| Migration head | `f5c2e8a91d03` (reversible pg_trgm migration; upgrade/downgrade/re-upgrade verified on disposable DB) |
| Persistence | web E2E refresh/re-login persistence passing; extension storage survives Chrome restart |
| Authentication/authorization | backend suite (174 tests) passing; ownership tests for resumes/mock/compare |
| Resume storage | upload → parse → sections → encrypted at rest (existing AES store); master not overwritten by tailoring |
| AI error handling | timeout configured (300 s); deterministic fallbacks; no paid fallback |
| Alert scheduler idempotency (live DB) | USER=6: first run created 1 digest, immediate second run created **0** (`idempotent=True`) |
| Scheduler restart safety | DB-backed scheduled_jobs + per-day notification dedupe; scheduler disabled by default locally |
| Frontend/backend integration | register/login/upload/search/match/save/application through UI; API 200s |
| Secrets | hash-CSP active, no secrets in artifacts (32-bit scan), docs gated in deployed mode |

No Critical/High security finding in executed scope.
