# 09 — SECURITY AND OPERATIONS

**Hosted security validation: NOT EXECUTED** (nothing is deployed).
**Local design/security verification: PASS** (23/23 probes, 0 Critical/High — see `reports/remediation`, `reports/independent-validation`).

---

## 1. Hosted checks — status

| Check | Status | Note |
|---|---|---|
| HTTPS / certificate | NOT EXECUTED | Host times out; no deployment |
| CORS (exact staging origin) | NOT EXECUTED | Requires a live backend + frontend origin |
| Authentication / authorization | NOT EXECUTED (hosted) | Verified locally only |
| Secret management | NOT EXECUTED | No cloud secrets touched |
| File access controls | NOT EXECUTED (hosted) | No disk |
| Rate limiting | NOT EXECUTED (hosted) | Would be `memory` without Redis |
| User data isolation | NOT EXECUTED (hosted) | Verified locally |
| Logging (no secrets/PII/SQL echo) | NOT EXECUTED | Deployed mode disables echo by code |
| Error responses | NOT EXECUTED | Generic 500 + request id verified locally |
| Health monitoring | **FAIL** | Existing `/api/v1/health` does not answer (timeout) |
| Database connectivity | NOT EXECUTED | No staging DB |
| Persistent storage | NOT EXECUTED | No disk |

## 2. Design-level findings relevant to staging

| ID | Finding | Severity | Classification |
|---|---|---|---|
| O-1 | **No persistent disk**; résumés are ephemeral | High | **Staging blocker** |
| O-2 | **Container auto-runs migrations on boot**; a misconfigured `DATABASE_URL` could migrate the wrong database | High | Staging blocker unless the DB is verified isolated first |
| O-3 | Image sets `ENV ENVIRONMENT=production`; a missed override would enable production guards/mode | Medium | Mitigated by explicit `ENVIRONMENT=staging` + verification |
| O-4 | `render.yaml` service name ≠ existing service; applying it creates a new service | High | Staging blocker (decision required) |
| O-5 | Free plan sleeps; health checks fail when asleep | Medium | Use an always-on instance for acceptance |
| O-6 | OpenAPI/Swagger exposed in every environment | Low | Production blocker; staging acceptable behind network restriction |
| O-7 | CSP allows `'unsafe-inline'` | Low | Production hardening; no injection sink today |
| O-8 | Rate limiting per process (no Redis) | Medium | Production blocker for multi-worker; acceptable single-worker staging |
| O-9 | No automated backup/restore drill | High | **Production blocker**; staging plan must enable provider backups |
| O-10 | Hosted AI provider in blueprint (Groq) | Medium (cost/policy) | Must stay disabled/unauthorized until approved |
| O-11 | `/api/v1/version` commit shows `unknown` without `GIT_COMMIT` | Low | Set `GIT_COMMIT` for traceability |
| O-12 | `jobpilot-pro.vercel.app` ownership ambiguous (`safeintel` branding) | High | Do not deploy there |
| O-13 | Release commit/tag not pushed | High (process) | Requires approval |

## 3. Operational readiness

| Capability | Status |
|---|---|
| Liveness endpoint | implemented (`/api/v1/health`, always 200) |
| Readiness endpoint | implemented and schema-aware (503 on drift) |
| Healthcheck wiring in blueprint | `/api/v1/ready` — correct path |
| Structured logging / aggregation | basic application logging only; no hosted log drain configured |
| External uptime monitoring | none configured |
| Backup automation | none configured |
| Rollback runbook | exists (`docs/ROLLBACK_AND_RECOVERY_GUIDE.md`) but not exercised on staging |
| Incident runbook | exists (`docs/INCIDENT_RESPONSE_RUNBOOK.md`) |

## 4. Security implications of the planned deployment

- Staging uses fresh secrets; production secrets and Neon production are never read or reused.
- Separate staging database; migrations run only against it.
- CORS restricted to the exact staging frontend origin.
- HTTPS enforced by both backend CORS and the frontend build contract.
- No paid AI, no real applications, dummy data only.
- The persistent disk concentrates encrypted résumés; access is limited to the service and it must not be publicly readable.

## 5. Recommended gates

**Before staging:** persistent disk (O-1), isolated DB verified before auto-migration (O-2), explicit `ENVIRONMENT=staging` (O-3), service/blueprint decision (O-4), authorized frontend host (O-12), approved push (O-13).

**Before production:** Redis rate limiting (O-8), backups + restore drill (O-9), OpenAPI gating (O-6), nonce CSP (O-7), hosted-AI authorization/limits (O-10), search indexing at scale.

No infrastructure change was introduced during this phase, so no rollback plan was needed or executed.
