# 04 — RELEASE PROVENANCE AND DOCUMENTATION

**Release:** JobPilot Pro **3.1.1**
**Branch:** `remediation/v3.1.1`
**Git tag:** annotated **`v3.1.1`**
**Extension:** unchanged at **3.1.0**

---

## 1. Why a patch release

The independent audit found three defects: a flaky expired-session redirect, schema-blind readiness, and an incomplete/unversioned archive. Fixing them changes shipped code and documentation, so a new patch release is the correct vehicle. The original `feature/production-hardening` branch and its commits remain untouched.

## 2. Version alignment

| Location | Before | After |
|---|---|---|
| `backend/app/config.py` `VERSION` | 1.0.0 | **3.1.1** (surfaced by `/api/v1/health`, `/api/v1/ready`, `/api/v1/version`) |
| root `package.json` / lock | 1.0.0 | **3.1.1** |
| `frontend/package.json` / lock | 1.0.0 | **3.1.1** |
| `apps/extension/package.json`, `public/manifest.json`, `dist/manifest.json` | 3.1.0 | **3.1.0 (unchanged)** |
| Release tag / artifact names | — | **3.1.1** |
| Legacy root `extension/` scaffold | 0.1.0 | **0.1.0 — never promoted** |

The extension is deliberately not renumbered: its source did not change, its rebuild is byte-identical, and keeping 3.1.0 preserves the published extension checksum. The release notes state the mapping explicitly.

## 3. Documentation inclusion matrix

All required documents are present in `reports/` (and the repository docs tree) and will be included in the source archive.

| Release need | Document(s) | Included |
|---|---|---|
| Installation | `PRODUCTION_READINESS.md` (reproduce steps), `RELEASE_NOTES_3.1.1.md`, `docs/INSTALLATION.md` | yes |
| Architecture | `FRONTEND_BACKEND_INTEGRATION.md`, `docs/ARCHITECTURE.md`, `docs/SYSTEM_ARCHITECTURE.md` | yes |
| User operation | `docs/user-guide.md`, `docs/installation-guide.md` | yes |
| Security | `SECURITY_AUDIT.md`, `06_SECURITY_REASSESSMENT.md` | yes |
| Testing | `E2E_ROOT_CAUSE_REPORT.md`, `POSTGRESQL_VERIFICATION.md`, `06_REGRESSION_TEST_RESULTS.md`, `docs/TESTING.md` | yes |
| Production deployment | `PRODUCTION_READINESS.md`, `docs/STAGING_DEPLOYMENT_CHECKLIST.md`, `docs/DEPLOYMENT_RUNBOOK.md` | yes |
| Troubleshooting | `NEXT_EXECUTION_CHECKPOINT.md`, `docs/TROUBLESHOOTING.md`, `docs/INCIDENT_RESPONSE_RUNBOOK.md` | yes |
| Release history | `RELEASE_NOTES.md` (3.1.0), `RELEASE_NOTES_3.1.1.md` | yes |
| Audit evidence | all ten `reports/independent-validation/*.md` | yes |
| Remediation evidence | all nine `reports/remediation/*.md` | yes |
| Recovery / migration | `RECOVERY_AUDIT.md`, `docs/DATABASE_MIGRATION_AND_RECOVERY.md`, `docs/ROLLBACK_AND_RECOVERY_GUIDE.md` | yes |

The previous archive contained 6 of the 9 original reports. The new archive is built from the tagged commit and therefore contains every tracked document.

## 4. What is added to Git

- The nine **remediation** reports (`reports/remediation/`).
- The ten **independent-validation** reports (`reports/independent-validation/`).
- Both release **checksum sidecars**.
- The new staging checklist and 3.1.1 release notes.
- All remediation source changes (auth state machine, schema readiness, tests, regression script).

## 5. Exclusion policy for the distributable archive

Never included (verified by scanning the built archive):
`backend/.env`, any real credential or encryption key, `node_modules`, `.venv`, `.next`, `dist` build output for the web app, `chrome-test-profile`, databases/dumps, and all of `tmp/` (raw audit traces, screenshots, probes).

`apps/extension/dist` is intentionally excluded from the **source** archive (build output, reproducible); the extension is distributed separately as its own ZIP.

## 6. Git history rules honoured

- No existing commit amended, rebased or rewritten.
- `feature/production-hardening` remains at `8427f67`.
- The release is a new commit on `remediation/v3.1.1`, tagged **annotated** `v3.1.1`.
- Nothing is pushed to any remote.
- Original 3.1.0 ZIPs are not overwritten.

## 7. Traceability

- `git rev-parse v3.1.1` identifies the exact release commit.
- The source archive is produced with `git archive v3.1.1`, so its tree equals the tagged commit.
- SHA-256 of each new artifact is recorded in its tracked `.sha256` sidecar and in the final remediation verdict.
