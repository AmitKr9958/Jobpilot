# 06 — SECURITY FINAL AUDIT

| Control | Result |
|---|---|
| Hash-based CSP (static pages) | Active: `script-src 'self' <57 sha256>`; no `unsafe-inline`, no `unsafe-eval`; app E2E 32/32 twice |
| Docs gating (deployed mode) | 404/404/404; development 200 |
| Fail-closed rate limiting deployed | startup exits without Redis unless explicitly overridden |
| Auth/session/revocation | backend suite passing |
| Ownership (mock interview, résumé comparison, jobs duplicates) | 401/404 tests passing |
| Upload/résumé encryption | unchanged, previously verified |
| Secret scans | source archive: 0 private keys/AWS/`sk-` keys; only `.env.example` placeholders |
| Dependency additions | none for 3.4.0/final work |
| Extension permissions | unchanged; privileged messages require extension UI origin |

## Open risks

| Severity | Risk | Status |
|---|---|---|
| Medium | `style-src 'unsafe-inline'` (framework) | accepted/documented |
| Medium | MFA unavailable | deferred, design documented |
| Medium | Shared rate limiting requires Redis | fail-closed guard; infra/approval needed |
| Low | pg_trgm indexes not yet beneficial at measured selectivity | documented; production validation needed |
| Blocked | Real ATS/live provider validation | external access |

No Critical/High findings in executed scope; no control weakened for tests.
