# 10 — SECURITY AND PRIVACY REMEDIATION

**Phase 14.** Re-audited; no security controls were weakened. Several previously identified hardening items remain open and are reported honestly as not remediated this phase.

---

## 1. Re-verified controls (executed this phase)

| Check | Result |
|---|---|
| Authentication on protected endpoints | PASS (401 without token) |
| Cross-user isolation | PASS (404 / empty lists) |
| Tampered/expired token | PASS (401) |
| Logout revocation & password-change invalidation | PASS |
| Upload validation (type/magic/size) | PASS (400/400/413) |
| Résumé at rest & ownership | PASS (encrypted; cross-user 404) |
| CORS allowlist | PASS |
| Rate limiting engages | PASS (8 → 429) |
| Security headers | PASS (CSP/HSTS/nosniff/frame-deny/referrer/permissions) |
| Error disclosure | PASS (generic 500 + request id) |
| SQL injection / XSS sinks | PASS (ORM, React escaping, no innerHTML) |
| Secrets in bundle/Git | PASS (none) |
| Dependency audits | PASS (npm 0, pip-audit 0 in prior audit; lockfiles unchanged) |
| Extension privileged messaging | PASS (UI-origin required) |
| No auto-submission | PASS |
| **New:** no fabricated neutral match score | PASS (AI unavailability is explicit) |

## 2. Open hardening items (explicitly not remediated)

| # | Item | Severity | Why not this phase | Recommendation |
|---|---|---|---|---|
| S1 | CSP allows `'unsafe-inline'` | Low | Next.js static build needs nonce plumbing; not safely changeable in this window | Nonce-based CSP via middleware/headers; verify no inline requirement |
| S2 | Rate limiting is per-process | Medium | Requires Redis (recurring cost/approval) | Shared store; fail closed if absent in deployed mode |
| S3 | OpenAPI/Swagger exposed in all envs | Low | Needs env-gated FastAPI docs config + tests | Disable outside development |
| S4 | No MFA | Low | Product decision/scope | Optional TOTP |
| S5 | `pg_trgm`/search index | Medium | Migration + rollback testing not completed this phase | Add extension + GIN; measure before/after |
| S6 | Auto-migration lacks fail-closed guard | Medium (deploy) | Guard proposed (`deploy/entrypoint.staging.sh`), not wired | Wire + test before any deployment |
| S7 | Sync conflict/last-synced/retry | Low | Time | Add timestamps, retry/backoff, conflict policy |

## 3. Extension permission review

Permissions: `storage`, `tabs`, `activeTab`, `scripting`, `sidePanel`, `contextMenus`, `notifications`, `unlimitedStorage`, host `<all_urls>`.
- Reasonable for cross-site job detection/autofill but broad; no new permissions were added this phase.
- Credentials remain in an encrypted IndexedDB vault; tokens are never exposed to page scripts.
- Candidate version 3.2.0 keeps the same permission set as 3.1.0.

## 4. Privacy

- Résumés encrypted at rest; downloads ownership-checked.
- `AI_LOG_CONTENT=false`; no résumé content in logs.
- AI is local by default; no data leaves the machine; no paid provider configured.
- Data deletion/export endpoints exist for the extension; account-level deletion is not implemented.

## 5. Classification

| Class | Items |
|---|---|
| Verified/passed | all controls in §1 |
| Not remediated | S1–S7 |
| Blocked | Redis (cost/approval), cloud environment hardening |
| Future | nonce CSP, shared rate limiting, docs gating, MFA, index migration, migration guard |

## 6. Verdict

**PASS (no Critical/High)** with **open Medium/Low hardening items** documented. No control was weakened to make a test pass.
