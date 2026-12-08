# 11 - SECURITY AND PERFORMANCE AUDIT

**Phase I.** Local verification. No cloud resources involved.

---

## 1. Security checks (executed)

| Check | Result |
|---|---|
| Authentication required on protected endpoints | PASS (401 without token) |
| Tampered / expired token | PASS (401) |
| Logout revocation / password-change invalidation | PASS (401 on reuse) |
| Cross-user data isolation | PASS (applications/résumés 404; lists empty) |
| Upload validation (type, magic, size) | PASS (bad ext 400, fake PDF 400, >10 MB 413) |
| Résumé at rest | PASS (encrypted `*.enc`; ownership-checked download) |
| CORS restriction | PASS (only the local web origin; foreign origin gets no ACAO) |
| Rate limiting | PASS (8 failures → 429) |
| Security headers | PASS (CSP, HSTS, nosniff, frame-deny, referrer, permissions) |
| Error disclosure | PASS (generic 500 + request id; 404/422) |
| SQL injection protection | PASS (ORM parameterization; escaped LIKE) |
| XSS protection | PASS (React escaping; no `dangerouslySetInnerHTML`/`innerHTML`) |
| CSRF | Not applicable (bearer token in sessionStorage; no cookies) |
| Extension message boundary | PASS (privileged actions require extension-UI origin) |
| Final-submission safety | PASS (approval required; no auto-submit observed) |
| Secrets in frontend bundle | PASS (none found) |
| Secrets in Git/artifacts | PASS (no real credentials committed; `.env` ignored) |
| Dependency vulnerabilities | PASS (npm 0, pip-audit 0) |
| Production fail-closed guards | PASS (short secret / wildcard CORS / missing encryption keys abort) |

Findings: **no Critical or High** issues. Medium: per-process rate limiting without Redis (deployment concern). Low: CSP `'unsafe-inline'`, OpenAPI exposed, no MFA, test credentials in test fixtures, dev SQL echo (gated).

## 2. Performance measurements (local, development backend)

| Endpoint | Mean | p50 | p95 | Max |
|---|---:|---:|---:|---:|
| `GET /api/v1/jobs` | 44.65 | 34.07 | 120.12 | 120.12 |
| `POST /api/v1/jobs/search` | 89.16 | 52.00 | 549.58 | 549.58 |
| `POST /api/v1/jobs/match/batch` | 37.84 | 44.80 | 51.52 | 51.52 |
| `GET /api/v1/applications` | 35.52 | 27.22 | 80.44 | 80.44 |
| `GET /api/v1/saved-jobs` | 39.13 | 29.14 | 91.34 | 91.34 |
| `GET /api/v1/resumes` | 24.85 | 21.50 | 39.84 | 39.84 |
| `GET /api/v1/analytics/dashboard` | 103.50 | 86.24 | 211.99 | 211.99 |
| `GET /api/v1/users/me/preferences` | 51.58 | 33.08 | 161.01 | 161.01 |

Measurements were taken with the backend in development mode (SQLAlchemy echo enabled), which roughly doubles latency; the deployment-like measurements from the prior audit were 1.4-2.4x faster (e.g. analytics 38 ms, jobs 30 ms). Database hot paths were sub-millisecond except one anomalous 108 ms `application_by_user` sample during heavy concurrent test load.

## 3. Frontend

| Metric | Value |
|---|---|
| JavaScript bundle | 1,296.2 KB (static 1,326.0 KB) |
| Largest chunk | ~400 KB (recharts charting stack) |
| Page load (prior measured, production build) | `/jobs` ~0.9 s; `/overview` 1.3-10.3 s, dominated by optional companion probes |
| Console errors in E2E | 0 unexpected |
| Hydration errors | 0 |
| Localhost leak in production bundle | 1 expected (local build); production build enforces HTTPS staging URL |

## 4. Extension performance

- Detection + storage on the mock page: within ~2.5 s of page load in E2E.
- Autofill of 6 fields: completed within the single message round-trip; no UI freeze observed.
- Restart recovery: extension reload and storage read in <2 s.

## 5. Optimisation priorities (unchanged, non-blocking)

1. Lazy-load `recharts` (~400 KB shared chunk).
2. Remove blocking optional companion probes from the dashboard render path.
3. Add `pg_trgm`/full-text indexing for job search.
4. Provision Redis for distributed rate limiting.
5. Disable OpenAPI and move to nonce-based CSP before production.

## 6. Verdict

**PASS** on security (no Critical/High), **PASS** on functional performance for local use with documented optimisation opportunities.
