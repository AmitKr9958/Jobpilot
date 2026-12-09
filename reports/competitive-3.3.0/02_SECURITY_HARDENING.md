# 02 — SECURITY HARDENING (P0)

## Implemented

| Control | Change | Verification |
|---|---|---|
| OpenAPI / Swagger / ReDoc exposure | `config.public_docs_enabled()` gates `docs_url`, `redoc_url`, `openapi_url`; enabled only in non-production environments | dev: `/openapi.json` `/docs` **200**; deployed boot: **404/404/404**, `/api/v1/health` **200** |
| Fail-closed rate-limit configuration | `rate_limit.assert_production_configuration()` aborts startup in a deployed environment when only process-local limits exist, unless `ALLOW_IN_MEMORY_RATE_LIMIT=true` is set explicitly | deployed boot without override **exits 1** with a clear RuntimeError; with override boots and serves |
| Tests | `test_security_33.py` (5 tests): docs env matrix, dev docs, fail-closed guard, Redis mode, documented single-worker override | **5/5 passed** |

## CSP — attempted, not completed (blocker)

- Implemented a middleware nonce CSP (`script-src 'self' 'nonce-…' 'strict-dynamic'`, no `unsafe-inline`).
- Header verification passed, **but** Next.js static-prerendered pages cannot receive a per-request nonce: chunk scripts lacked the nonce and Chrome blocked them (`CSP` violations, 28/32 web E2E failures).
- Reverted to the previously verified static CSP to avoid shipping broken hydration. No `unsafe-eval` was added and no policy was weakened.
- **Status: BLOCKED (framework constraint).** Safe path: hash-based CSP generated at build time, or switch affected routes to dynamic rendering.

## Other findings

- `style-src 'unsafe-inline'` is required by the framework's inline styles; `script-src` remains the security-critical surface.
- MFA: not implemented this phase (see `04`).
- No Critical/High regressions found in the executed security checks.

## Classification

**Implemented:** docs gating, fail-closed rate limiting, tests. **Blocked:** nonce CSP. **Not executed:** MFA, Redis-backed deployment test.
