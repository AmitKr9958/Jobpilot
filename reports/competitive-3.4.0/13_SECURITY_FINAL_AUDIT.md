# 13 — SECURITY FINAL AUDIT (3.4.0)

| Control | Verification |
|---|---|
| Hash-based script CSP | Active: `script-src 'self' <57 sha256 hashes>`, no `unsafe-inline`, no `unsafe-eval`; verified in HTTP header and by full web E2E twice |
| `style-src` | `'unsafe-inline'` retained for framework inline styles (documented) |
| Docs gating | Preserved: development 200; deployed mode 404 (verified in 3.3.0, unchanged) |
| Fail-closed rate limiting | Preserved: deployed startup exits without Redis unless explicitly overridden |
| Ownership (mock interview) | 404 for another user's session; 401 unauthenticated (tests) |
| Ownership (résumé comparison) | 404 cross-user; 401 unauthenticated (tests) |
| Sessions / revocation | Existing suite unchanged and passing |
| Uploads / résumés | Existing validation unchanged |
| Secrets / archives | To be re-scanned after artifact build (`14`) |
| MFA | Deferred with documented design (`04`) |

## Findings

| Severity | Finding | Status |
|---|---|---|
| High/Critical | None found in executed scope | — |
| Medium | `style-src 'unsafe-inline'` (framework) | Accepted/documented |
| Medium | MFA unavailable | Deferred |
| Medium | Shared rate limiting needs Redis | Guarded/fail-closed |
| Low | `pg_trgm` search index missing | Deferred (`08`) |

No control was weakened for tests.
