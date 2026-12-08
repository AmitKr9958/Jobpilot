# 05 — RELEASE ARCHIVE VALIDATION

**Artifacts under validation**
- `releases/jobpilot-pro-3.1.1-source.zip` (source archive, built with `git archive` from the tagged release commit)
- `releases/ai-jobpilot-pro-v3.1.0-extension.zip` (Chrome extension, rebuilt byte-identically from `apps/extension/dist`)

The original 3.1.0 artifacts were not overwritten. Their published hashes were re-verified unchanged at the end of remediation.

SHA-256 values for the new artifacts are recorded in the tracked sidecars:
`releases/jobpilot-pro-3.1.1-source.zip.sha256` and `releases/ai-jobpilot-pro-v3.1.0-extension.zip.sha256`.

---

## 1. Integrity

| Check | Result |
|---|---|
| Both ZIPs open and enumerate without error | **PASS** |
| SHA-256 recomputed and compared to the sidecar | **PASS** |
| Sidecars parse and name the correct file | **PASS** |
| Source archive tree equals the tagged commit (`git archive <tag>`) | **PASS** |

## 2. Source archive contents

| Check | Result |
|---|---|
| Single top-level prefix `jobpilot-pro-3.1.1/` | **PASS** |
| All **9** original reports under `reports/` | **PASS** |
| All **10** independent-validation reports | **PASS** |
| All **9** remediation reports | **PASS** |
| Backend source, migrations, tests, Dockerfile | **PASS** |
| Frontend source, package files, lockfile | **PASS** |
| `apps/extension` source + tests (no `dist`) | **PASS** |
| `docs/` including the new staging checklist | **PASS** |
| `RELEASE_NOTES.md` (3.1.0) **and** `RELEASE_NOTES_3.1.1.md` | **PASS** |
| No `node_modules`, `.venv`, `.next`, `.git`, `chrome-test-profile` | **PASS** |
| No database files or dumps | **PASS** |
| No `tmp/` scratch content | **PASS** |
| `.env` absent; only `.env.example` files present | **PASS** |
| No real credential, API key or encryption key | **PASS** |

Note: the source archive is produced by `git archive`, so the inclusive `tmp/` directory entry can appear while containing no files. A single tracked scratch file (`tmp/test_parse.py`) inherited from history was removed from the repository in the release commit, so the final archive contains no scratch files.

## 3. Secret scan

Every text entry was scanned for `sk-…` API keys, AWS access keys, PEM private keys, `password="…"` and `secret_key="…"`.

| Archive | Production secrets | Remaining matches |
|---|---|---|
| Source | **0** | CI-only literals explicitly labelled `ci-only-not-a-production-secret…`, throwaway test-account passwords in test scripts, and audit reports that quote those fixture values |
| Extension | **0** | none |

No `.env`, no connection string with a real password, no encryption key, and no API token is present in either archive.

## 4. Extension archive

| Check | Result |
|---|---|
| 15 entries, `manifest.json` at archive root | **PASS** |
| Manifest V3, version **3.1.0** | **PASS** |
| `background.js` referenced and present (module service worker) | **PASS** |
| `content.js` referenced and present | **PASS** |
| popup / side panel / dashboard / AI-settings HTML present | **PASS** |
| All four icon sizes present | **PASS** |
| No source `.ts`, no source maps, no dev files | **PASS** |
| Rebuild from source changes **0 of 15** files | **PASS** |

## 5. Chrome 158 load verification

The new extension archive was extracted and loaded through Chrome's supported automation API
(`Extensions.loadUnpacked` with `--enable-unsafe-extension-debugging`; Chrome stable no longer
honours `--load-extension`):

```
loaded        = true
browser       = Chrome/158.0.8127.108
extensionId   = flkddfjkhngeaifbpcmbcnaocnmciomh
serviceWorker = chrome-extension://flkddfjkhngeaifbpcmbcnaocnmciomh/background.js
```

The MV3 service worker started and remained alive. Evidence: `tmp/remediation/extension_load_3.1.0.json`.

## 6. Documentation completeness matrix (final archive)

| Category | Documents present |
|---|---|
| Installation | 3.1.1 release notes, production-readiness reproduce steps, installation guide |
| Architecture | integration audit, architecture docs |
| User operation | user guide |
| Security | original security audit, independent security reassessment |
| Testing | E2E root cause, PostgreSQL verification, regression results, schema matrix |
| Deployment | production readiness, staging checklist, deployment runbook |
| Troubleshooting | continuation checkpoint, troubleshooting/incident runbooks |
| Release history | 3.1.0 notes, 3.1.1 notes, Git tag `v3.1.1` |
| Audit evidence | 10 independent-validation reports |
| Remediation evidence | 9 remediation reports |

## 7. Result

**PASS.** Both artifacts are intact, checksum-verified, free of production secrets and development state, documentation-complete, and the extension loads and starts its service worker in Chrome 158.
