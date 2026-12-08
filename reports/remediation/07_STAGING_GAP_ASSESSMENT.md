# 07 — STAGING GAP ASSESSMENT

**Scope:** the staging gaps raised by the independent audit (ST-1…ST-8), plus issues discovered during remediation.
**No deployment was performed and no hosted infrastructure was contacted.**
Classification uses the requested categories: **Mandatory before staging**, **Mandatory before production**, **Acceptable staging limitation (with mitigation)**.

---

## 1. Status after remediation

| ID | Issue | Classification | Status | Evidence / mitigation |
|---|---|---|---|---|
| ST-1 | Readiness reported ready with a missing/stale schema | **Mandatory before staging** | **FIXED** | Schema-aware `/api/v1/ready` (503) + 8-case PostgreSQL matrix; liveness remains 200 (`03_SCHEMA_READINESS_FIX.md`) |
| ST-2 | `RESUME_ENCRYPTION_KEY` / `OAUTH_ENCRYPTION_KEY` missing from `.env.example` | **Mandatory before staging** | **FIXED** | Documented with generation instructions and rotation notes in `backend/.env.example` |
| ST-3 | No backup job or restore drill | **Mandatory before production** | Open | Configure provider PITR/`pg_dump` and perform one restore drill before staging carries real data; `docs/STAGING_DEPLOYMENT_CHECKLIST.md` §2/§4 |
| ST-4 | Per-process rate limiting (no Redis) | **Mandatory before production** | Open | Acceptable for a single-worker staging instance; `/api/v1/health` reports `rate_limit_backend: memory` so the gap is visible. Provision Redis before multi-worker |
| ST-5 | Untagged release, incomplete archive, uncommitted sidecars | **Mandatory before staging** | **FIXED** | Annotated tag `v3.1.1`; archive built from the tag; sidecars tracked; all reports included (`04_RELEASE_PROVENANCE.md`, `05_RELEASE_ARCHIVE_VALIDATION.md`) |
| ST-6 | `ARTIFACTS_DIR` defaults to a relative path | **Mandatory before staging** | Documented | Mount a persistent volume; otherwise uploaded résumés are lost on redeploy (`STAGING_DEPLOYMENT_CHECKLIST.md`) |
| ST-7 | `render.yaml` free tier may sleep | Acceptable staging limitation | Documented | Use an always-on plan for staging acceptance |
| ST-8 | OpenAPI/Swagger exposed in every environment | **Mandatory before production** | Open | Acceptable during staging behind network restriction; set `docs_url=None`/`openapi_url=None` in deployed mode before production |
| S-1 | CSP allows `'unsafe-inline'` | **Mandatory before production** (hardening) | Open | No HTML-injection sink exists today; move to nonce-based CSP |
| S-2 | No MFA | Acceptable staging limitation | Documented | Optional TOTP for privileged accounts before production |
| P-1 | Job search uses sequential `ILIKE` scans | **Mandatory before production scale** | Open | Install `pg_trgm` + GIN before the registry grows; measured Seq Scan in `07_PERFORMANCE_REASSESSMENT.md` |
| P-2 | Dashboard cold load blocked by optional companion probes | Acceptable staging limitation | Open | Documented; render first / probe asynchronously in the next iteration |
| P-3 | `recharts` ~400 KB in shared bundle | Acceptable staging limitation | Open | Lazy-load charts |
| C-1 | Hosted AI (`groq`) configured in `render.yaml` | **Mandatory before staging if used** | Open | Requires explicit authorization, quota limits and a data-handling review; local Ollama remains the default |
| C-2 | `/api/v1/version` reports `commit: "unknown"` | Acceptable staging limitation | Documented | Set `GIT_COMMIT` in the deployment environment |
| E-1 | Extension functional suite not executed in the release gate | Acceptable staging limitation | Documented | Extension source unchanged; artifact loads and its service worker starts (see `05`) |

## 2. What was intentionally not changed

Per the assignment constraints, this remediation did **not**:

- introduce Redis or change the rate-limiting backend;
- change storage architecture or introduce object storage;
- run infrastructure migrations or alter the artifact volume;
- change CSP, authentication strength or OpenAPI exposure;
- deploy, contact hosted infrastructure, or generate production secrets.

These remain staging/production follow-ups with documented mitigations.

## 3. Staging readiness statement

After this remediation the three audit blockers are closed. Staging is technically prepare-able, but **not promotion-ready** until:

1. persistent artifact storage and provider backups are configured (ST-3, ST-6);
2. Redis is provisioned if more than one worker will run (ST-4);
3. the hosted-AI decision is authorized if `render.yaml` is followed (C-1);
4. the staging checklist in `docs/STAGING_DEPLOYMENT_CHECKLIST.md` is executed and its E2E gate passes against the staging URL.

No claim of staging or production readiness is made without those verifications.
