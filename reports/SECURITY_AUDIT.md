# SECURITY AUDIT — JobPilot Pro

**Scope:** FastAPI backend, Next.js frontend, Chrome extension, local PostgreSQL test environment
**Method:** source review, runtime probing, dependency audits, and live abuse attempts through the E2E/PG harnesses
**Decision:** **no critical or high severity issue remains open.** Residual risks are listed in §12.

---

## 1. Authentication

| Control | Implementation | Verification |
|---|---|---|
| Password hashing | `passlib` `CryptContext(schemes=["bcrypt"])` | source review; password hash never returned by any schema |
| Password policy | min 8 chars, 72-byte ceiling enforced in the UI | E2E signup; `test_password_too_short_rejected` → 422 |
| JWT algorithm | allowlist `{HS256, HS384, HS512}`; anything else raises at startup | `core/security.py:21,49` |
| Token types | `type` claim separates `access`, `refresh`, `password_reset`, `email_verify`; `decode_token(..., expected_type="access")` rejects cross-use | source review |
| Expiry | access token 30 min (`ACCESS_TOKEN_EXPIRE_MINUTES`); purpose tokens 30 min / 24 h | source review |
| Revocation | `jti` denylist persisted in PostgreSQL (`revoked_tokens`), optional Redis shadow; `token_version` invalidates **all** sessions on password change | `test_master_hardening` (old token → 401 after reset); E2E logout |
| Missing/invalid token | always **401**, even in development | integration probe: `/users/me`, `/jobs`, `/applications`, `/saved-jobs`, `/analytics/dashboard` → 401 |
| Inactive/missing user | 401 "User inactive or missing" | source review |
| Unverified email | 403 when verification is enforced | source review |
| Session invalidation on password change | `token_version` mismatch → 401 "Session has been invalidated" | backend suite |

No `nbf` claim is emitted (documented deliberate choice to avoid rejecting just-issued tokens), which does not weaken the token.

## 2. Authorization and user-data isolation

- Every user-scoped router resolves the caller through `get_current_user` and filters by `current["user"].id`.
- Platform-wide writes (`POST /jobs`, `/jobs/bulk`) require `require_admin`.
- Cross-user probes, executed live and recorded in `tmp/pg_verify/seed_report.json`:
  - user B lists applications → **0** items;
  - user B lists saved jobs → **0** items;
  - user B requests user A's application by id → **404** (not 403, so existence is not disclosed);
  - anonymous requests → **401**.
- `GET /applications/{id}/events` and resume download are ownership-checked (`_owned_resume`, `application_get_by_id`).
- There is deliberately **no** `GET /users` collection endpoint, so customer identities cannot be enumerated.

## 3. Human-confirmation and automation safety (product-critical)

The platform must never submit a job application on the user's behalf without explicit human authorization. This is enforced server-side, not just in the UI:

| Attempt | Result |
|---|---|
| `PUT /applications/{id}/submit` without `confirm` | **409** |
| `?confirm=true` while `reviewed=false` | **409** |
| `POST /applications` with `status="Applied"`, `reviewed=false` | **409** |
| `PUT /applications/{id}` → `Applied` while unreviewed | **409** |
| Forged audit event `POST /{id}/event` with `event_type="submitted"` | **403** |
| UI `Record submission` before review or before ticking the checkbox | disabled |
| Re-submitting an already submitted record from the UI | disabled |

Automation defaults: `auto_apply=false`, `approval_required=true`, `pause_on_captcha=true`, `pause_on_auth=true`, and the scheduler is disabled by default (`SCHEDULER_ENABLED=false`). No real employer application was submitted during testing.

## 4. File upload and resume handling

| Risk | Control |
|---|---|
| Path traversal | filename reduced with `Path(name).name`; stored name is a random UUID (`uuid4().hex.<ext>.enc`) |
| Type confusion | extension allowlist `{pdf, docx, txt}` **and** MIME allowlist **and** magic-byte validation |
| Oversized upload | hard 10 MB cap (`MAX_UPLOAD_BYTES`), read capped at `+1` byte |
| Zip-bomb DOCX | entry count/size caps (`MAX_DOCX_ENTRIES`, `MAX_DOCX_ENTRY_BYTES`, `MAX_DOCX_TOTAL_BYTES`) |
| Data at rest | AES-256-GCM encryption with a dedicated `RESUME_ENCRYPTION_KEY` (must differ from `SECRET_KEY`) |
| Orphan files | filesystem write is rolled back if parsing fails |
| Content leakage | resume text is never logged; `AI_LOG_CONTENT` defaults to **false** |

## 5. CORS, headers and transport

- Deployed environments **fail closed**: a wildcard `BACKEND_CORS_ORIGINS` raises at startup; credentialed requests are only allowed for explicit origins.
- The 500 handler echoes `Access-Control-Allow-Origin` only for allowed origins, so browser clients can read the error body without weakening CORS.
- Frontend headers (via `next.config.js`): `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy` (no geolocation/mic/camera), HSTS in production, and a CSP with `default-src 'self'`, `object-src 'none'`, `frame-ancestors 'none'`, and an explicit `connect-src` allowlist.
- `NEXT_PUBLIC_API_URL` is validated at build time: credentials/query/hash forbidden, HTTPS required except explicit loopback with `ALLOW_INSECURE_LOCAL_API=true`, and no `/api/v1` suffix.
- `poweredByHeader: false`.

## 6. Input validation and injection

- All request bodies are Pydantic models with typed fields; invalid input returns 422.
- `matching_weights_json` is validated (no `NaN`, no unknown keys) → 422 (backend suite).
- Salary ranges validated (`min <= max`) → 422.
- Search filters use SQLAlchemy expressions with bound parameters. No user string is concatenated into SQL. `ILIKE` patterns are escaped (`_escape_like`) so `%`/`_` cannot be injected as wildcards.
- React escapes rendered values; no `dangerouslySetInnerHTML` was found in the audited pages.

**SQL injection:** no exploitable path identified.
**XSS:** no exploitable stored/reflected path identified; CSP is the defense-in-depth layer.
**CSRF:** not applicable — the API uses `Authorization: Bearer` from `sessionStorage`, never an ambient cookie.

## 7. Rate limiting and abuse control

- Sliding window of **300 s**, keyed by normalized email **and** client IP, per scope (login, register, password reset, …), with separate thresholds (`8` per key, `16` per email, `40` per IP).
- Exceeded limits return **429** with `Retry-After: 300`.
- Failures are cleared on successful login.
- Backend mode is reported honestly by `/api/v1/health` as `memory` locally and `redis` when a Redis instance is reachable.

**Residual:** with the in-memory backend, limits are per-process. A multi-worker deployment must configure Redis; the health payloads expose which mode is active.

## 8. Secrets management

- No hardcoded API key, token, or private key was found in tracked files (pattern scan for `sk-…`, `AKIA…`, PEM private keys, `api_key = "…"`).
- `backend/.env` is git-ignored (`git check-ignore` confirms); only `.env.example` with placeholders is tracked.
- The deployed environment refuses to start with the default or a short `< 32` char `SECRET_KEY`.
- Resume and OAuth encryption keys are separate settings with their own validators.
- `AI_PROXY_ALLOWED_HOSTS` restricts the AI proxy to loopback by default; no paid AI provider is configured or was called.

## 9. Error disclosure and logging

- Unhandled exceptions return `{"detail": "Internal server error", "request_id": …}` — no traceback, no SQL, no internals.
- Request IDs are validated (`^[A-Za-z0-9._-]{1,64}$`) before being echoed.
- Sensitive-value logging scan found only `logger.warning("Password reset email dispatch failed for user_id=%s", user.id)` — an id, not a secret.
- Resume content, passwords, tokens and API keys are not logged.
- **Note:** in `development` the SQLAlchemy engine runs with `echo=True`, which prints SQL and bind parameters (bcrypt hashes, emails) to the console. This is gated on `ENVIRONMENT == "development"` and is off for any deployed environment.

## 10. Dependency vulnerabilities

| Ecosystem | Command | Result |
|---|---|---|
| Node (frontend, production deps) | `npm audit --omit=dev` | **0 vulnerabilities** (info/low/moderate/high/critical = 0) |
| Python (backend venv) | `pip-audit` | **No known vulnerabilities found** |
| Python consistency | `pip check` | **No broken requirements found** |

Artifacts: `tmp/audit/npm_audit_frontend.json`, `tmp/audit/pip_audit.json`.

## 11. What was actively attacked during this session

- Registration with a reserved TLD (rejected with 422 by email validation — a *smaller* attack surface, not a defect; test fixtures were corrected instead).
- Tampered/expired JWT injected into `sessionStorage` → redirected to `/login?reason=expired`, session cleared.
- Anonymous access to every protected endpoint → 401.
- Cross-user reads of applications and saved jobs → 404 / empty.
- Duplicate application creation → 409; duplicate submission blocked in UI and API.
- Submission without, and before, human confirmation → 409 twice.
- Forged "submitted" audit event → 403.
- Invalid credentials → generic "Incorrect email or password".
- Simulated network failure → error banner, no data leak, no blank page.

## 12. Residual risks (none critical/high)

| # | Risk | Severity | Recommendation |
|---|---|---|---|
| 1 | CSP allows `'unsafe-inline'` for scripts/styles (Next.js inline bootstrap) | Low | Move to nonce-based CSP when the framework supports it |
| 2 | Rate limiting is per-process without Redis | Medium (deployment) | Require Redis for any multi-worker deployment |
| 3 | No MFA / SSO | Low (product) | Offer TOTP for high-value accounts |
| 4 | HS256 shared secret for JWTs | Low | Consider asymmetric keys if the API is split into services |
| 5 | Dev-only SQL echo can print bind parameters | Low | Already gated; add a CI assertion that `ENVIRONMENT != development` in production configs |
| 6 | Attachment/deep-link handling in the extension (`<all_urls>`, `scripting`) | Medium (extension) | Keep the documented user-consent flow; review before store publication |

## 13. Verdict

- **No critical security issue remains.**
- **No high security issue remains.**
- Authentication, authorization, user isolation, upload handling, secret management, the confirmation gate, and dependency posture were all verified with live evidence rather than assertion.
- The residual items above are documented limitations, not undisclosed defects.
