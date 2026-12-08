# 06 — SECURITY REASSESSMENT

**Method:** source review + independent live probes against the running stack (23 automated checks plus targeted upload/hash probes), production-guard boot tests, dependency audits, and content scans of both release archives. No paid AI call, no real credentials, no real job application.

Raw evidence: `tmp/audit-independent/security_probe.json`, `security_probe.log`, `security_extra.log`, `tmp/audit-independent/npm_audit.json`, `pip_audit.json`.

---

## 1. Summary

| Severity | Count |
|---|---:|
| Critical | **0** |
| High | **0** |
| Medium | **1** |
| Low | **6** |
| Informational | **3** |

The authentication and authorization core is sound and was verified by adversarial probing, not by reading code alone. The medium finding is a deployment-scaling issue (rate limiting), not an authentication bypass.

## 2. Verified controls (with evidence)

| Control | Evidence from this audit |
|---|---|
| Password hashing | Stored hash is bcrypt: prefix `$2b$`, length 60 |
| JWT structure | `type=access`, `sub=<user id>`, TTL 1798–1799 s, `tv=1`, `jti` required |
| Algorithm confusion | Code pins the exact allowed HMAC algorithm and rejects any other header (`alg=none`/`RS256` → rejected); allowlist `{HS256,HS384,HS512}` |
| Tampered token | 401 |
| Expired token | 401 (expired `exp`) |
| Missing token | 401 on `/users/me`, `/jobs`, `/applications`, `/saved-jobs`, `/analytics/dashboard` |
| Logout | `POST /auth/logout` 200, then reusing the same token → **401** (jti revoked) |
| Password change | 200, old token → **401**, old password → **401**, new password → 200 (`token_version` invalidation) |
| Cross-user read | User B reads A's application → **404**; B's list → **0** items |
| Résumé ownership | B reads A's résumé → **404**; B downloads A's résumé → **404** |
| Human-confirmation gate | submit without `confirm` → **409**; `confirm=true` while unreviewed → **409**; forged `submitted` audit event → **403** |
| Upload type | `.exe` → **400**; empty file → **400**; `.pdf` with wrong magic bytes → **400** |
| Upload size | >10 MB → **413** |
| Upload at rest | Stored path is `<uuid>.<ext>.enc`; AES-256-GCM with per-domain keys; dev fallback key lives outside Git; deployed env fails closed without keys |
| Rate limiting | 8 failed logins → `401` ×8, then **429** (sliding 300 s window) |
| CORS | Allowed origin `http://127.0.0.1:3000` echoed; `https://evil.example.com` receives **no** `Access-Control-Allow-Origin` |
| Security headers | `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, CSP, HSTS |
| Error disclosure | Missing resource → 404 with no traceback; malformed JSON → 422 with no traceback; unhandled 500 returns generic detail + request id |
| SQL injection | SQLAlchemy parameter binding throughout; `ILIKE` patterns escaped (`_escape_like`) |
| XSS sinks | **0** occurrences of `dangerouslySetInnerHTML` or `.innerHTML =` in the frontend |
| CSRF | Not applicable — bearer token from `sessionStorage`; **0** cookie APIs in frontend |
| Secrets in artifacts | 0 production secrets in either ZIP; only labelled CI/test fixtures |
| Dependency CVEs | npm: 0 across 60 prod deps; pip-audit: 0 across 85 deps; `pip check` clean |
| Production guards | Short secret → abort; wildcard CORS → abort; missing encryption keys → abort (all exit 1) |

## 3. Findings

### M-1 — Rate limiting is per process (Medium)

- **Evidence:** `/api/v1/health` reports `rate_limit_backend: "memory"`; TCP 6379 (Redis) is **not** reachable; `core/rate_limit.py` uses an in-memory deque plus optional Redis.
- **Component:** backend authentication and abuse controls.
- **Exploitability:** Medium. On a multi-worker or multi-instance deployment, an attacker gets *N ×* the configured attempts because each worker keeps its own counter. Limits are also lost on restart.
- **Business impact:** weakened credential-stuffing protection at exactly the scale where it matters.
- **Remediation:** make Redis mandatory when `ENVIRONMENT` is deployed (fail closed, like the encryption-key guard), or move limits to a shared store. The health payload already exposes which mode is active.
- **Blocks staging?** No (single process is defensible for staging).
- **Blocks production?** **Yes, for any multi-worker deployment.** Not for a deliberately single-worker deployment.

### L-1 — CSP allows `'unsafe-inline'` (Low) — re-evaluated

- **Evidence:** live header contains `script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'`.
- **Exploitability:** Low. No HTML-injection sink (`dangerouslySetInnerHTML`/`innerHTML`) exists in the audited frontend, so there is no current path to leverage inline execution.
- **Impact:** removes a defence-in-depth layer if a future XSS sink is introduced.
- **Remediation:** nonce- or hash-based CSP once the framework's inline bootstrap is configured accordingly.
- **Blocks staging/production?** No.

### L-2 — No MFA (Low) — re-evaluated

- **Evidence:** 0 matches for MFA/TOTP/2FA in the backend.
- **Exploitability:** Low; phishing/password-reuse scenarios only.
- **Impact:** account takeover risk for users without strong unique passwords.
- **Remediation:** optional TOTP for privileged or user-enabled accounts.
- **Blocks staging/production?** No.

### L-3 — OpenAPI/Swagger exposed in every environment (Low)

- **Evidence:** `GET /openapi.json` → 200 (141,543 bytes) on the running instance; `main.py` sets no `docs_url`/`redoc_url`/`openapi_url` gating (0 matches).
- **Exploitability:** Low. The document reveals route and schema names, not data; all routes still require authentication where appropriate.
- **Impact:** reconnaissance aid.
- **Remediation:** set `docs_url=None, redoc_url=None, openapi_url=None` when `ENVIRONMENT` is deployed, or restrict by network policy.
- **Blocks staging/production?** No.

### L-4 — Test credentials are hardcoded in the repository/archive (Low)

- **Evidence:** `E2ePass!2026x`, `PerfPass!2026x`, `PgVerify!2026x`, `StrongPass123!` in scripts/tests; CI workflow literals labelled "not-for-production".
- **Exploitability:** Low. They authenticate only against disposable local/test databases; no production credential is exposed.
- **Impact:** if a test database is ever exposed with these accounts and weak data, access is trivial.
- **Remediation:** generate per-run credentials from a secret store or environment.
- **Blocks staging/production?** No, provided test databases are never exposed.

### L-5 — Development SQL echo can log emails and password hashes (Low)

- **Evidence:** `db/session.py` sets `echo=settings.ENVIRONMENT == "development"`; the running dev backend prints SQL bind parameters.
- **Exploitability:** Local/operator only; requires access to logs.
- **Impact:** PII and bcrypt hashes in development logs; configured CPU overhead.
- **Remediation:** keep the existing environment gate; add a CI assertion that deployed configs never use `ENVIRONMENT=development`.
- **Blocks staging/production?** No (gated off outside development).

### L-6 — Expired-session reason marker is non-deterministic (Low security / Medium reliability)

- **Evidence:** `S04` fails ~10 % of the time (1/1 full run, 1/10 isolated iterations); the session token is cleared in 10/10 cases.
- **Exploitability:** none observed — this is not an authentication bypass; the user is still forced to re-authenticate.
- **Impact:** inconsistent messaging; a release gate that can fail for timing reasons.
- **Remediation:** make the expiry decision state-driven rather than race-driven (e.g. persist an `expired_at` marker in storage before clearing, or gate the guard on a single auth-ready state transition).
- **Blocks staging/production?** No for security; **yes for treating a green E2E run as evidence** until made deterministic.

### I-1 — Test database owner is a superuser (Informational)

`jobpilot_test` is superuser and owns all disposable test databases. Acceptable locally; must never be used for staging/production.

### I-2 — HSTS emitted on loopback HTTP (Informational)

The production Next.js server sets HSTS even over `http://127.0.0.1`. Browsers ignore HSTS over plain HTTP, so it is harmless; it confirms the production header path is active.

### I-3 — Development encryption fallback key (Informational)

Without `RESUME_ENCRYPTION_KEY`, development writes a local fallback key under `ARTIFACTS_DIR/.dev_keys`; deployed environments fail closed. The key is outside Git and never reuses `SECRET_KEY` — good design, but `.env.example` does not mention the required deployed keys (see `08_STAGING_READINESS.md`).

## 4. What was not verified

- Hosted/staging deployment security (no hosted environment was contacted).
- Extension functional/security behaviour beyond successful load of its service worker.
- Live AI provider authorization and data-flow controls (no provider available; paid APIs prohibited).
- Penetration testing beyond the enumerated probes; this is a targeted audit, not a full pentest.

## 5. Security verdict

**No Critical or High finding.** One Medium (multi-worker rate limiting) must be resolved before a scaled production deployment. The previously reported residuals are confirmed unchanged and correctly classified as Low. Authentication, authorization, data isolation, upload handling, secret handling, dependency hygiene, and the human-confirmation gate all held under active probing.
