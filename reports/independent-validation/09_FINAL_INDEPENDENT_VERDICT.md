# 09 — FINAL INDEPENDENT VERDICT

**Audit:** independent, zero-trust validation of the previously reported local release
**Branch / commits:** `feature/production-hardening` @ code `85d9c57`, docs `8427f67`
**Date:** 2026-12-08
**Auditor stance:** every claim re-derived from commands, database queries and real browser execution. No application code, no release ZIP, and no original report was modified.

---

## VERDICT

# **B. CONDITIONALLY VERIFIED — REMEDIATION REQUIRED**

Core functionality, database integrity, security posture and both release archives were independently reproduced. The release is **not** blocked by a functional failure, a security breach, or a data-integrity problem.

It is **not** "A. VERIFIED — LOCAL RELEASE READY" because three independently demonstrated defects contradict the reported result or undermine release trust:

1. **The Chrome E2E claim does not reproduce.** A full run produced **31/32** (`S04` failed, exit 1), and an isolated probe reproduced the failure **1 in 10** times. The expired-session redirect is genuinely non-deterministic. A green run therefore cannot be used as evidence for that requirement.
2. **Readiness cannot detect schema drift.** On a completely empty database the service reported `readiness: ready` while registration returned HTTP 500. The exact class of failure that blocked the previous release is still invisible to health checks and orchestrators.
3. **The published source archive is documentation-incomplete and unversioned.** It contains 6 of 9 required reports (built before two documentation commits), no Git tag marks the release, and the checksum sidecars are uncommitted.

## Summary matrix

| Area | Result | Evidence |
|---|---|---|
| Git integrity | **PASS (with provenance defect)** | Branch/HEAD/code commit/ancestry confirmed; content matches after CRLF normalization; **no tag**; 6 untracked files |
| Source ZIP | **PASS integrity / FAIL completeness** | SHA-256 matches; sidecar matches; 620 entries; only **6/9** reports; one tracked scratch file |
| Extension ZIP | **PASS** | SHA-256 matches; 15 entries; valid MV3 manifest; **loads in Chrome 158** (`Extensions.loadUnpacked`, SW running); rebuild **byte-identical** |
| Backend | **PASS** | **153 passed / 4 skipped / 0 failed**, exit 0 (172.7 s); skip reasons individually verified |
| PostgreSQL 17 | **PASS core / FAIL recurrence guard** | 12/12 integration; **45 + 18** persistence incl. restart; fresh migration = 39 tables/495 columns identical; **health blind to empty schema** |
| Frontend | **PASS build / PASS lint+tsc** | `next build` exit 0; ESLint `--max-warnings=0` + `tsc --noEmit` exit 0 |
| Chrome E2E | **FAIL (claim not reproduced)** | **31/32**, exit 1; S04 flake 9/10; all other 31 checks passed with real interactions |
| Security | **PASS (no critical/high)** | 23/23 live probes; guards fail closed; bcrypt `$2b$`; upload magic/size/ownership; 0 npm/pip CVEs |
| Performance | **CONDITIONAL** | API medians 10–65 ms, DB <0.3 ms; dashboard cold load median **6.1 s**; ILIKE **Seq Scan**; 1,295.9 KB JS with 399.9 KB recharts chunk |
| Staging readiness | **NOT READY** | Schema-blind readiness, undocumented encryption keys, no backup job, no Redis, untagged release |

## What is VERIFIED

- Git provenance: code commit content matches the source archive; the code/docs split at `8427f67` is documentation-only.
- Both archives exist, are intact, and match their published SHA-256 digests and sidecars.
- Extension: manifest v3.1.0, all referenced assets present, **actually loads in Chrome 158** with a running MV3 service worker, and the build is byte-reproducible.
- Backend suite, PostgreSQL integration suite, and the seed → **backend restart** → verify persistence harness.
- Frontend production build, ESLint, and TypeScript.
- Authentication/authorization: tampered/expired/missing tokens → 401; logout revocation; password-change invalidation; cross-user 404/empty.
- The human-confirmation gate at both API and UI level (409/409/403 plus disabled-button assertions).
- Upload hardening: bad extension/magic/empty → 400, >10 MB → 413, cross-user résumé read/download → 404, encrypted at rest.
- CORS allowlist behaviour, security headers, generic error bodies, dependency audits, and production fail-closed guards.
- 31 of the 32 browser journey checks, including the full registration → résumé → search → match → save → track → gate → submit → status → analytics → logout → re-login flow.

## What is NOT VERIFIED

- **Expired-session redirect determinism** — fails intermittently (`S04`, ~10 %).
- **Schema-drift detection** — the health/readiness contract does not check the Alembic revision.
- **Source-archive documentation completeness** — 3 of 9 reports absent.
- **Dashboard cold-load performance at real traffic** — measured at 1.3–10.3 s locally, dominated by optional companion probes.
- **Backup/restore execution** — guides exist; no backup job or restore drill was performed.
- **Extension functional behaviour** — only load/boot was verified; its test suite was not run.

## What is BLOCKED

- **Live AI inference** — no Ollama provider; paid AI calls are prohibited and were not made. Three tests remain skipped for this reason and are **not** counted as passes.
- **Live third-party job discovery** — depends on external providers.
- **Hosted/staging deployment** — not performed; no hosted environment was contacted.

## What is NOT APPLICABLE

- CSRF token handling — the API uses bearer tokens from `sessionStorage`, never ambient cookies.
- Cookie `Secure`/`SameSite` attributes — no cookies are set.
- Docker/Render image build verification — no container build was attempted (no hosted environment).

## Defects that must be fixed to reach status A

| # | Severity | Defect | Acceptance criterion |
|---|---|---|---|
| 1 | **High** | Readiness does not detect missing/stale schema | `/api/v1/ready` returns 503 with `schema_outdated` when `alembic_version` ≠ head; regression test starts against an empty DB and asserts 503 |
| 2 | **Medium** | S04 expired-session redirect is flaky (9/10) | 20/20 consecutive isolated iterations pass, and the full E2E suite passes 3 consecutive runs |
| 3 | **Medium** | Source archive missing 3 reports; release untagged; sidecars uncommitted | Archive regenerated at a tagged commit; all 9 reports present; `.sha256` tracked; new hashes published |
| 4 | **Medium** | `.env.example` omits required encryption keys | A deployer following the example reaches a running deployed-mode backend |
| 5 | **Medium** | No backup job / restore drill | Documented schedule + one successful restore into a scratch DB |
| 6 | **Medium** | Rate limiting per-process (no Redis) | Multi-worker staging reports `rate_limit_backend: redis` |
| 7 | Low | Dashboard blocks on optional companion probes | Cold load < 2 s with companion absent |
| 8 | Low | ILIKE sequential scan / 400 KB recharts chunk | GIN trigram index; charts lazy-loaded |

## Honest assessment of the previous report

Of ten quantitative claims, **nine reproduced exactly** (backend, PostgreSQL integration, persistence, frontend build, ESLint, TypeScript, extension build, npm audit, pip-audit). The tenth — **32/32 Chrome E2E** — did **not** reproduce and is not deterministic. The previous report's residual-risk list was accurate, but it missed the schema-blindness of readiness and the documentation gap in the release archive.

## Recommendation

Treat this as a strong local release candidate, **not** a promotion-ready artifact. Fix items 1–3 (readiness guard, S04 determinism, archive/tag), then re-run this exact audit. Items 4–8 can follow in the first staging iteration.

**No deployment has been performed, and none should be until item 1 and the staging checklist in `08_STAGING_READINESS.md` are complete.**
