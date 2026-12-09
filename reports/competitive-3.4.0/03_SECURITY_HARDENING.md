# 03 — SECURITY HARDENING (3.4.0)

| Control | 3.4.0 status |
|---|---|
| Hash-based script CSP | **Implemented and active** (no `unsafe-inline` in `script-src`; no `unsafe-eval`) |
| OpenAPI/Swagger/ReDoc gating | Preserved from 3.3.0 (404 in deployed mode; 200 in development) |
| Fail-closed rate limiting in deployed mode | Preserved from 3.3.0 (startup exits without Redis unless explicitly overridden) |
| Auth / ownership / cross-user isolation | Mock interview and résumé comparison enforce ownership; 401/404 verified in tests |
| CSRF | N/A (bearer token in sessionStorage, no cookies) |
| XSS sinks | No `innerHTML`/`dangerouslySetInnerHTML` introduced; React escaping |
| Secrets | No credentials added; archives scanned for `.env`/DB/tmp |
| Dependency changes | None added for 3.4.0 features |

No security control was weakened to make tests pass. The only intentional relaxation remains `style-src 'unsafe-inline'` (framework requirement), documented.
