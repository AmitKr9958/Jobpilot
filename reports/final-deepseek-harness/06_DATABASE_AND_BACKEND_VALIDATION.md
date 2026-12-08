# 06 - DATABASE AND BACKEND VALIDATION

**Phase F.** Executed against the local PostgreSQL 17 instance. No cloud database was contacted.

---

## 1. Database identity and state

| Item | Value |
|---|---|
| Engine | PostgreSQL **17.12**, service `postgresql-x64-17`, port 5432 |
| Database used by the local app | `jobpilot_e2e` (isolated test/E2E database; developer DB `jobpilot` untouched) |
| Alembic revision | **`e3f7a9c1b204`** (= packaged head) |
| Public tables | 39 |
| Readiness | `/api/v1/ready` → **200**, `database=ok`, `schema=ok` |
| Migration guard | Fail-closed staging guard remains **proposed** (`deploy/entrypoint.staging.sh`), not wired; local migrations were only ever run against the verified local database |

## 2. Backend API surface

| Check | Result |
|---|---|
| OpenAPI routes | 95 |
| `/api/v1/health` | 200 `version=3.1.1`, `database=ok`, `schema=ok`, `readiness=ready` |
| `/api/v1/ready` | 200 `status=ready` |
| `/api/v1/version` | 200 `version=3.1.1` |
| Authentication on protected routes | 401 without token (security probe) |
| User isolation | cross-user application/résumé → 404; lists empty |
| Résumé upload/retrieval | 201 upload; ownership-checked download; encrypted at rest (`*.enc`) |
| Application workflow | create → review → `/submit?confirm=true` → status update; confirmation required |
| Extension-consumed endpoints | `/jobs`, `/users/me/profile`, `/applications` used successfully by extension sync |

## 3. Test results (this phase)

| Suite | Result | Exit | Duration |
|---|---|---|---|
| Backend pytest (unit/API/auth/validation) | **153 passed, 5 skipped, 0 failed** | **0** | 199 s |
| PostgreSQL integration (disposable `jobpilot_validation_test`) | **12 passed, 0 failed** | **0** | 19 s |
| Persistence harness (seed 45 → backend restart → verify 18) | **45 + 18 passed, 0 failed** | **0** | ~90 s |
| Schema-readiness matrix (8 cases, prior phase, same code) | **8/8 passed** | 0 | 139 s |
| Live local AI tests (`RUN_AI_LIVE=1`) | **3 passed, 0 failed** | **0** | 159 s |

Skipped (5) in the default run: 2 opt-in PostgreSQL modules executed separately (12 + 8 above) and 3 live-AI tests gated by `RUN_AI_LIVE`. The live-AI file was then executed with `RUN_AI_LIVE=1` against local Ollama and **passed 3/3** (159 s). No skip is counted as a pass; every skipped item was either executed separately or is explicitly documented.

## 4. Persistence proof

The harness stopped the uvicorn process tree, started a new process, re-authenticated, and re-read every record:

- user, profile, preferences
- résumé metadata and encrypted file reference
- job, saved job, match score
- application, status `Interview`, submission date, reviewed flag
- audit events and dashboard analytics
- Alembic revision unchanged

All 18 post-restart checks passed; independent SQL queries confirmed the rows.

## 5. Database integrity checks

| Check | Result |
|---|---|
| Foreign keys (orphans) | none observed |
| Unique constraints (saved job, application) | duplicates rejected (409/constraint) |
| Transactions | commits visible to independent connections; rollback paths clean |
| Duplicate records | prevented by URL/source uniqueness and per-user constraints |
| User ownership filters | applied server-side |

## 6. Findings

| Item | Classification |
|---|---|
| No automated startup guard around the container's `alembic upgrade head` | Known gap; fail-closed guard proposed, not wired; local runs used only the verified local DB |
| Extension sync doesn't import skills/experience | Minor integration gap (documented) |
| One slow `application_by_user` measurement (108 ms) during a dev-mode load spike | Measurement artefact under SQL echo; typical value <1 ms; not reproduced as a query defect |
| PostgreSQL `ILIKE` search still sequential (from prior audit) | Known scaling limitation, no schema change made |

## 7. Verdict

**PASS** - the backend and PostgreSQL 17 integration are functional, persistent across restarts, isolated per user, and schema-aware; documented migration-safety gap remains for deployed environments.
