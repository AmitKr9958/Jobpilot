# 01 — GIT AND RELEASE PROVENANCE

**Audit date:** 2026-12-08 (Asia/Calcutta)
**Repository:** `C:\Users\amitk\jobpilot-pro`
**Auditor:** independent validation pass (read-only; no application or release-artifact changes)

---

## 1. Repository identity

| Item | Independently observed |
|---|---|
| Branch | `feature/production-hardening` |
| HEAD | `8427f673acfda12a007d5242119d54d8687ae52d` |
| Code commit | `85d9c5701ce4eb0476bf5a6ed3e585661fccddb7` |
| `85d9c57` ancestor of HEAD | **yes** (`git merge-base --is-ancestor` exit 0) |
| Tags | **none** (repository has no annotated or lightweight tags) |
| Tracked files modified/deleted | **none** |
| Untracked files | **6** (listed below) |

Commit history (top 5):

```
8427f67 2026-12-08 13:45:00 +0530  docs(reports): state the classified E2E console entries precisely
7d5f385 2026-12-08 13:39:35 +0530  docs(release): production readiness, release notes and continuation checkpoint
85d9c57 2026-12-08 13:26:33 +0530  fix(release): migrate E2E schema, harden session expiry and preferences contract, add Chrome + PostgreSQL release gates
ac9014f 2026-12-07 17:49:30 +0530  chore(release-gate): add PostgreSQL/security tests, stabilize extension CDP fixture, and publish release gate reports
13f1abd 2026-12-07 17:03:05 +0530  fix(frontend): sync package-lock.json across npm 10 and 11 for CI and audit compliance
```

## 2. Why `85d9c57` and `8427f67` differ — investigated

The claimed split is **intentional and factual**: `85d9c57` is the code release; the two later commits are documentation-only.

`git diff --name-status 85d9c57..HEAD`:

```
M reports/E2E_ROOT_CAUSE_REPORT.md
M reports/FRONTEND_BACKEND_INTEGRATION.md
A reports/NEXT_EXECUTION_CHECKPOINT.md
A reports/PRODUCTION_READINESS.md
M reports/RECOVERY_AUDIT.md
A reports/RELEASE_NOTES.md
```

No source, migration, test, script, or configuration file changed after `85d9c57`. The code released is exactly the code at the code commit.

However, this split has a **release-integrity consequence**: the source archive was produced at `85d9c57`, before those documentation commits. It therefore contains **6 of the 9 required reports**, not all nine (see §4 and `02_RELEASE_ARCHIVE_INTEGRITY.md`).

## 3. Working tree

Reported "tracked working tree clean" — **confirmed**. Untracked entries:

```
?? releases/ai-jobpilot-pro-v3.1.0-extension-85d9c57.zip.sha256
?? releases/jobpilot-pro-3.1.0-85d9c57-source.zip.sha256
?? scripts/qa_hosted_browser.mjs
?? scripts/qa_hosted_e2e.py
?? scripts/qa_probe_detail.py
?? scripts/route_diff.py
```

Finding (Low): the release **checksum sidecars are not committed**, and four throwaway investigation scripts remain untracked from an earlier pass. `.gitignore` ignores `releases/*.zip` but not `*.sha256`, so the sidecars appear as noise rather than being deliberately tracked.

## 4. Does the source archive include the required documentation?

**No — it is incomplete relative to HEAD.**

`reports/` entries inside `releases/jobpilot-pro-3.1.0-85d9c57-source.zip`:

```
reports/E2E_ROOT_CAUSE_REPORT.md
reports/FRONTEND_BACKEND_INTEGRATION.md
reports/PERFORMANCE_REPORT.md
reports/POSTGRESQL_VERIFICATION.md
reports/RECOVERY_AUDIT.md
reports/SECURITY_AUDIT.md
```

Missing from the archive: `PRODUCTION_READINESS.md`, `RELEASE_NOTES.md`, `NEXT_EXECUTION_CHECKPOINT.md`, plus the later precision edits to `E2E_ROOT_CAUSE_REPORT.md`, `FRONTEND_BACKEND_INTEGRATION.md` and `RECOVERY_AUDIT.md`.

Finding (Medium, release integrity): the published source archive does not contain the complete documentation set it is described as carrying.

## 5. Does the archive correspond to the claimed commit?

**Yes — content-verified**, after accounting for line endings.

`core.autocrlf=true` is set in this checkout and there is no `.gitattributes`. `git archive` therefore writes CRLF while the repository stores LF, so raw SHA-256 comparison of extracted files against `git show <commit>:<path>` **does not** match (sizes differ by the line count). Normalized comparison does match for every sampled file:

| File | Normalized content equal to `85d9c57` |
|---|---|
| `backend/app/main.py` | **yes** |
| `backend/app/api/users_router.py` | **yes** |
| `frontend/src/lib/api.ts` | **yes** |
| `scripts/e2e_release_gate.mjs` | **yes** |
| `package.json` | **yes** |
| `reports/RECOVERY_AUDIT.md` | **yes** |
| `extension/public/manifest.json` | **yes** |

Note (Informational): because the archive is CRLF-normalized, any `*.sh` it contains would carry CRLF and could fail on Linux. The extension and backend are launched from Python/npm, so this does not affect the verified runtimes, but it is a portability caveat for a Linux deployment.

## 6. Extension version consistency

| Location | Version |
|---|---|
| `apps/extension/package.json` | **3.1.0** |
| `apps/extension/public/manifest.json` | **3.1.0** |
| `apps/extension/dist/manifest.json` | **3.1.0** |
| Extension ZIP `manifest.json` | **3.1.0** |
| ZIP filename | `…-v3.1.0-extension-85d9c57.zip` |
| Release notes | **3.1.0** |

**Consistent.** The release build (`apps/extension/build.mjs` + Vite) inherits the version from `public/manifest.json`; no version literal is hardcoded in the build config.

Legacy root scaffold `extension/public/manifest.json` is **0.1.0** and is **not** the active extension. The released extension ZIP contains only the `apps/extension` build (`background`, `content`, `popup`, `side_panel`, `ai-settings`, `dashboard`, icons). The scaffold is still present in the **source** archive because it is tracked; that is a confusion risk, not a mis-shipped artifact.

## 7. Release history

| Artifact | Size | Timestamp |
|---|---|---|
| `ai-jobpilot-pro-v1.0.0.zip` | 269,545 | 2026-11-28 |
| `ai-jobpilot-pro-v2.0.0.zip` | 343,047 | 2026-11-28 |
| `ai-jobpilot-pro-v3.0.0-rc1-rollback.zip` | 355,750 | 2026-11-29 |
| `ai-jobpilot-pro-v3.0.0-rc1.zip` | 356,745 | 2026-11-29 |
| `ai-jobpilot-pro-v3.0.0.zip` | 359,119 | 2026-12-05 |
| `ai-jobpilot-pro-v3.1.0.zip` | 369,997 | 2026-12-07 |
| **`jobpilot-pro-3.1.0-85d9c57-source.zip`** | **2,524,805** | **2026-12-08** |
| **`ai-jobpilot-pro-v3.1.0-extension-85d9c57.zip`** | **369,997** | **2026-12-08** |

The new extension ZIP is the same size as the prior `v3.1.0` ZIP (369,997 B) but a different hash, consistent with a rebuild from identical sources (see `02_RELEASE_ARCHIVE_INTEGRITY.md`). Prior artifacts were not overwritten.

## 8. Findings

| ID | Severity | Finding |
|---|---|---|
| G-1 | **Medium** | Source archive predates two documentation commits and contains only 6/9 reports. Regenerate after the final documentation state, or tag the release at the commit that includes complete docs. |
| G-2 | Low | Release checksum sidecars are untracked; no Git tag marks the release commit. |
| G-3 | Informational | `git archive` is CRLF-normalized (`core.autocrlf=true`), a portability caveat for Linux targets. |
| G-4 | Informational | Legacy `extension/` scaffold (0.1.0) remains tracked and inside the source archive. Not shipped in the extension ZIP. |
| G-5 | Low | Four throwaway `scripts/qa_*` / `route_diff.py` files remain untracked. |

## 9. Provenance verdict

**PASS with documentation-completeness defect.** Branch, HEAD, code commit, ancestry, tracked cleanliness, commit-to-archive content, and extension version consistency are all independently confirmed. The archive is not documentation-complete relative to the current HEAD.
