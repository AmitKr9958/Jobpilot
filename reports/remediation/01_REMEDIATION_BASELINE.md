# 01 — REMEDIATION BASELINE

**Date:** 2026-12-08 (Asia/Calcutta)
**Phase:** 0 — preserve the verified release before remediation
**No deployment, no push, no history rewrite.**

---

## 1. Preserved baseline

| Item | Value at remediation start |
|---|---|
| Branch | `feature/production-hardening` |
| HEAD | `8427f673acfda12a007d5242119d54d8687ae52d` |
| Code release commit | `85d9c5701ce4eb0476bf5a6ed3e585661fccddb7` |
| Tags | none |
| Tracked changes | none |
| Untracked | 7 entries (2 checksum sidecars, `reports/independent-validation/`, 4 legacy `scripts/qa_*`/`route_diff.py`) |
| Original reports | **9 present**, unmodified |
| Independent validation reports | **10 present**, unmodified |
| Source ZIP | `releases/jobpilot-pro-3.1.0-85d9c57-source.zip` — `acd50c29728c5603ec86f280810654b61a1d2bd43f31012ed4fd8f7194001c65` |
| Extension ZIP | `releases/ai-jobpilot-pro-v3.1.0-extension-85d9c57.zip` — `fcb37e6a1bc24adebade301525643d942896e3e8a191886f8d6327a906c91277` |
| PostgreSQL | 17.12, service running, port 5432 |
| Backend | running, `127.0.0.1:8000` |
| Frontend | production build, `127.0.0.1:3000` |
| Chrome | 158.0.8127.108 |
| Developer DB | `jobpilot` (never written to by tests) |

Databases and their purpose (all owned by `jobpilot_test` except the developer DB):

| Database | Purpose |
|---|---|
| `jobpilot` | developer database — **untouched** |
| `jobpilot_e2e` | release E2E / persistence harness |
| `jobpilot_test` | general disposable test DB |
| `jobpilot_ci`, `jobpilot_ci_local` | CI / destructive PostgreSQL tests |
| `jobpilot_mig_test`, `jobpilot_mig_fresh`, `jobpilot_e2e_1796409973`, `jobpilot_audit_test` | historical disposable test DBs |
| `jobpilot_audit_mig`, `jobpilot_audit_pg`, `jobpilot_validation_test` | created by the independent audit; disposable |

## 2. Baseline evidence reviewed

- All ten files in `reports/independent-validation/` (read during the audit and re-verified present).
- `reports/independent-validation/NEXT_EXECUTION_CHECKPOINT.md`.
- Raw audit evidence in `tmp/audit-independent/` (security probes, S04 1/10, performance, extension CDP load).
- Release archive contents (620 entries source; 15 entries extension).

## 3. The exact failing test

`S04_expired_token_redirects` inside `scripts/e2e_release_gate.mjs`:

```
[FAIL] S04_expired_token_redirects :: expected reason=expired, got
        http://127.0.0.1:3000/login?next=%2Foverview
```

Independent reproduction: 1 failure in 10 isolated iterations (`tmp/audit-independent/s04_probe.json` — 9 reason-expired, 1 next-only). The session token was cleared in 10/10 iterations, so this is an **observability/UX correctness** defect, not an authentication bypass.

## 4. Preserved release artifacts

The two `3.1.0` ZIPs were **not** opened for writing, renamed, overwritten or regenerated during this remediation. New artifacts are versioned separately (`3.1.1`), and both original hashes will be re-verified before the final verdict.

## 5. Branch strategy

Created from the verified HEAD, leaving the original branch untouched:

```powershell
git switch -c remediation/v3.1.1
# feature/production-hardening remains at 8427f67
```

- New release commit and annotated tag `v3.1.1` will live on `remediation/v3.1.1`.
- No existing commit is amended, rebased or rewritten.
- Nothing is pushed.

## 6. Remediation scope (three blockers only)

| Blocker | Plan |
|---|---|
| Non-deterministic expired-session redirect | Centralize expiry into a synchronous, durable state transition (`02_EXPIRED_SESSION_FIX.md`) |
| Schema-blind readiness | Alembic-aware readiness with safe reason codes plus an 8-case PostgreSQL matrix (`03_SCHEMA_READINESS_FIX.md`) |
| Incomplete/unversioned release archive | Documentation matrix, 3.1.1 version alignment, tag, new archives (`04_RELEASE_PROVENANCE.md`, `05_RELEASE_ARCHIVE_VALIDATION.md`) |

Out of scope by instruction: Redis introduction, storage re-architecture, infrastructure migration, hosted deployment, paid AI calls.

## 7. Baseline gate status (before remediation)

| Gate | Before |
|---|---|
| Expired session | FAIL (1/10 flaky) |
| Schema readiness | FAIL (ready on empty DB) |
| Git provenance | FAIL (no tag, incomplete archive) |
| Backend / PG / frontend / extension / security | PASS |
| Chrome E2E | 31/32 (fail) |
