# RELEASE NOTES — JobPilot Pro 3.1.1

**Release date:** 2026-12-08
**Branch:** `remediation/v3.1.1`
**Application version:** **3.1.1**
**Chrome extension version:** **3.1.0** (unchanged — no extension source change in this release)
**Supported browser:** Google Chrome only (verified on 158.0.8127.108)

---

## What this release fixes

3.1.1 is a reliability and release-integrity patch. It does not add product features and does not change the API surface.

### 1. Deterministic expired-session handling

Expired or invalid sessions sometimes landed on `/login?next=…` instead of `/login?reason=expired`, so the user never saw "Your session expired". The cause was a race between provider bootstrap, route guards and 401 handlers, all of which decided the redirect from React state and an in-memory flag.

Expiry is now a synchronous, durable state transition: reading a token purges it and pins a per-tab marker before any redirect can be decided; concurrent 401s are idempotent; login clears the marker; logout clears it without showing an expired notice.

Verified: **20/20** consecutive isolated runs, **10/10** authentication-lifecycle cases, and **three consecutive full E2E suites at 32/32**.

### 2. Schema-aware readiness

`/api/v1/ready` previously ran only `SELECT 1`, so an empty or stale database reported `ready` while requests returned HTTP 500. Readiness now compares the database's `alembic_version` with the single Alembic head shipped in the build, rejects multiple heads, and verifies every critical table and column — while `/api/v1/health` remains a pure liveness probe (always 200).

Verified with an 8-case PostgreSQL 17 matrix: empty, missing revision table, behind head, at head, missing table, missing column, database down, multiple heads.

### 3. Release provenance

- Application, frontend and root package versions unified at **3.1.1**; extension stays **3.1.0**.
- Annotated Git tag **`v3.1.1`** points at the release commit.
- The source archive now contains all nine original reports, all ten independent-validation reports and the nine remediation reports.
- Checksum sidecars are tracked in Git.

## Upgrade notes

- **No new database migration.** The schema remains at revision `e3f7a9c1b204`. Run `alembic upgrade head` anyway; readiness now returns 503 if the database is behind.
- **Operational change:** `/api/v1/ready` returns **503** when the schema is missing, stale, incompatible or has unsupported multiple heads. Update orchestrator health checks to expect this (it is the point of the endpoint).
- `/api/v1/health` still returns 200 for liveness; read the `readiness` and `schema` fields for the real state.
- `backend/.env.example` now documents the required `RESUME_ENCRYPTION_KEY` and `OAUTH_ENCRYPTION_KEY`.
- No authentication contract change: tokens, revocation and expiry are unchanged.

## Version mapping

| Component | Version | Note |
|---|---|---|
| Product / application release | **3.1.1** | Git tag `v3.1.1`, artifact names |
| Backend API (`/api/v1/version`) | **3.1.1** | `settings.VERSION` |
| Frontend package | **3.1.1** | build metadata |
| Chrome extension | **3.1.0** | unchanged; original extension artifact remains valid |

## Artifacts

| Artifact | SHA-256 |
|---|---|
| `releases/jobpilot-pro-3.1.1-source.zip` | recorded in `releases/jobpilot-pro-3.1.1-source.zip.sha256` |
| `releases/ai-jobpilot-pro-v3.1.0-extension.zip` | recorded in `releases/ai-jobpilot-pro-v3.1.0-extension.zip.sha256` |

The original 3.1.0 artifacts are preserved and their published hashes remain unchanged.

## Verification summary

Backend 153 passed / 5 skipped; PostgreSQL integration 12/12; schema matrix 8/8; persistence 45 + 18; frontend build, ESLint and TypeScript pass; Chrome E2E 32/32 three consecutive runs; expired-session 20/20; auth lifecycle 10/10; security probes 23/23 with no critical or high findings.

Blocked and not counted as passes: three live-AI tests (no Ollama provider; paid AI prohibited) and live hosted deployment.

## Known limitations (unchanged)

- Job search uses `ILIKE` scans and needs a `pg_trgm`/full-text index at scale.
- The dashboard charting bundle (~400 KB) should be lazy-loaded, and optional companion probes delay cold load.
- Rate limiting is per process without Redis; required before multi-worker production.
- CSP still allows `'unsafe-inline'`; OpenAPI is exposed in all environments.
- No hosted deployment was performed for this release.
