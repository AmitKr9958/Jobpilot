# 17 — SECURITY FINAL AUDIT (3.3.0)

## Executed checks

| Check | Result |
|---|---|
| Auth required on protected endpoints | PASS (401) |
| Cross-user isolation (résumé comparison) | PASS (404 for other user's documents) |
| OpenAPI/Swagger/ReDoc in deployed mode | PASS (404/404/404; health 200) |
| Docs available in development | PASS (200) |
| Deployed mode without shared rate limiting | PASS (fail-closed startup, exit 1) |
| Deployed mode with documented single-worker override | PASS (boots) |
| CSP `script-src` | **OPEN — nonce CSP reverted after hydration breakage; blocker documented** |
| `style-src 'unsafe-inline'` | Accepted (framework inline styles); no `unsafe-eval` |
| Upload validation / résumé ownership | Previously verified unchanged |
| Security headers (nosniff/frame-deny/referrer/permissions/HSTS) | Verified unchanged in next.config |
| Secrets in bundle/Git | No new secrets introduced |
| New endpoints authorization | `jobs/{id}/duplicates` and `resumes/.../compare` require auth and ownership |

## Findings

| Severity | Finding | Status |
|---|---|---|
| High | None found in executed scope | — |
| Medium | CSP script policy still uses `unsafe-inline` | Blocker documented (`02`) |
| Medium | Shared rate limiting requires Redis (not installed) | Guard added; infrastructure blocked |
| Medium | MFA not available | Design only (`04`) |
| Low | `pg_trgm` search index not implemented | Future |

No finding was downgraded or hidden; no control was weakened to pass tests.

## Verdict

**PASS (no Critical/High)** with documented Medium/Low blockers (CSP nonce, Redis, MFA).
