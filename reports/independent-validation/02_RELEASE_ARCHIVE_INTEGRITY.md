# 02 — RELEASE ARCHIVE INTEGRITY

**Scope:** the two release ZIPs only. Nothing was regenerated, overwritten or modified.

---

## 1. Existence and checksums

| Archive | Exists | Size | Recomputed SHA-256 | Reported | Match |
|---|---|---:|---|---|---|
| `releases/jobpilot-pro-3.1.0-85d9c57-source.zip` | yes | 2,524,805 B | `acd50c29728c5603ec86f280810654b61a1d2bd43f31012ed4fd8f7194001c65` | `acd50c29…01c65` | **yes** |
| `releases/ai-jobpilot-pro-v3.1.0-extension-85d9c57.zip` | yes | 369,997 B | `fcb37e6a1bc24adebade301525643d942896e3e8a191886f8d6327a906c91277` | `fcb37e6a…91277` | **yes** |

Sidecar files independently match the recomputed digests:

```
acd50c29728c5603ec86f280810654b61a1d2bd43f31012ed4fd8f7194001c65  jobpilot-pro-3.1.0-85d9c57-source.zip
fcb37e6a1bc24adebade301525643d942896e3e8a191886f8d6327a906c91277  ai-jobpilot-pro-v3.1.0-extension-85d9c57.zip
```

## 2. ZIP integrity and structure

Both archives open cleanly and enumerate without error.

| Archive | Entries | Root layout |
|---|---:|---|
| Source | 620 | single prefix `jobpilot-pro-85d9c57/` |
| Extension | 15 | manifest at archive **root** (store-ready) |

## 3. Source archive contents

Includes: `backend/`, `frontend/`, `apps/extension/` (source + tests), `extension/` (legacy scaffold), `.github/`, `docs`-prefixed markdown at root, `scripts/`, `reports/`, `render.yaml`, `package.json`, `alembic.ini`, both `.env.example` files.

Absent (correctly): `node_modules`, `.venv`, `.next`, `__pycache__`, `.git`, `chrome-test-profile`, the developer database, and all of `tmp/` **except** one file — see finding A-2.

### Findings

| ID | Severity | Finding |
|---|---|---|
| A-1 | **Medium** | Only 6 of the 9 required `reports/*.md` files are present (archive built at `85d9c57`; three reports were committed later). |
| A-2 | Low | `jobpilot-pro-85d9c57/tmp/test_parse.py` is included because it is **tracked** in Git. A development scratch file ships inside the source archive. |
| A-3 | Informational | `apps/extension/dist/` is not included (build output is untracked). Deployers must run `npm run build` in `apps/extension` to reproduce the extension bundle. |
| A-4 | Informational | Legacy `extension/` scaffold (v0.1.0) is bundled as source. Not the shipped extension; confusion risk only. |

## 4. Secrets in archives

Scanned every text entry for `sk-…` keys, AWS access keys, PEM private keys, `password="…"` and `secret_key="…"` assignments.

| Archive | Hits | Classification |
|---|---:|---|
| Source | 5 | **All test/CI fixtures**, none production secrets |
| Extension | **0** | clean |

Details of the 5 source hits:

- `.github/workflows/full-project-validation.yml` — CI-only literals explicitly named `ci-only-not-a-production-secret-please-never-use-in-prod` and `ci-strong-jwt-secret-not-for-prod-…` (used to prove deployed-env guards reject weak secrets).
- `backend/app/tests/test_job_discovery.py` — `PASSWORD = "StrongPass123!"` fixture for an isolated test DB.
- `scripts/e2e_release_gate.mjs`, `perf_audit.py`, `pg_persistence_verify.py` — throwaway audit accounts (`E2ePass!2026x`, `PerfPass!2026x`, `PgVerify!2026x`) created only in the isolated test database.

No `.env`, no real credential, no encryption key, and no API token is present in either archive. `backend/.env.example` contains only placeholders (`USER:PASSWORD`, `replace-with-a-random-…`).

**Finding A-5 (Low):** hardcoded test credentials ship in the source archive. They grant access only to disposable test databases and are clearly labelled, but the practice should be replaced with generated per-run credentials.

## 5. Extension archive — component verification

```
icons/logo-{16,32,48,128}.png
ai-settings.html   ai-settings.js
background.js      content.js
dashboard.html     dashboard.js
manifest.json
popup.html         popup.js
side_panel.html    side_panel.js
```

Manifest:

```json
{
  "manifest_version": 3,
  "version": "3.1.0",
  "background": { "service_worker": "background.js", "type": "module" },
  "content_scripts": [{ "matches": ["<all_urls>"], "js": ["content.js"], "run_at": "document_end" }],
  "permissions": ["storage","tabs","activeTab","scripting","sidePanel","contextMenus","notifications","unlimitedStorage"],
  "host_permissions": ["<all_urls>"],
  "action": { "default_popup": "popup.html" },
  "side_panel": { "default_path": "side_panel.html" }
}
```

| Check | Result |
|---|---|
| Manifest parses as valid JSON, MV3 | PASS |
| Service worker referenced and present | PASS |
| Content script referenced and present | PASS |
| Popup, side panel, dashboard, AI-settings HTML present | PASS |
| All four icons present at the declared sizes | PASS |
| Permissions justified in release notes | PASS (documented) |
| No dev files, no `.map`, no source `.ts` in archive | PASS |

## 6. Can the extension actually be loaded by Chrome?

**Yes — verified in Google Chrome 158.0.8127.108.**

Chrome stable no longer honours the `--load-extension` command-line flag, so the first attempt (Playwright `launchPersistentContext` with `--load-extension`) produced **no service worker and no `chrome-extension://` target**. That is a Chrome policy change, not a package defect. Retrying through Chrome's supported automation API succeeded:

```
CDP  Extensions.loadUnpacked({ path: <extracted zip> })
→ loaded = true
→ extensionId = jhmihfclkehmcmhofokcipfnkmeioldm
→ target: chrome-extension://jhmihfclkehmcmhofokcipfnkmeioldm/background.js (service_worker)
```

The MV3 service worker started and remained alive after a 1.5 s wait. Evidence: `tmp/audit-independent/extension_cdp.json`.

**Build reproducibility:** rebuilding `apps/extension` (`tsc && node build.mjs`) and re-hashing all 15 `dist/` files produced **0 changed files** — the published extension bundle is byte-reproducible from source (`NPM_EXIT=0`).

## 7. Can the frontend/backend be packaged for production?

- The source archive contains the full Next.js app and a production build succeeds independently (`next build` exit 0; see `03_TEST_REPRODUCTION.md`).
- The backend has `Dockerfile`, `alembic.ini`, and migrations; `render.yaml` exists at the repo root.
- The archive does **not** contain `package-lock.json` for the root or frontend? — it does contain `frontend/package-lock.json` and `apps/extension/package-lock.json`; `npm ci` is therefore possible for a reproducible install.
- `frontend/.env.example` documents `NEXT_PUBLIC_API_URL` with a hosted HTTPS example.

## 8. Archive-integrity verdict

**PASS on integrity and authenticity; FAIL on documentation completeness.**

Both archives exist, match their published SHA-256 digests, match their sidecars, open without error, contain the expected extension components, contain no production secrets, and the extension loads in Chrome and rebuilds byte-identically. The source archive is missing three of the nine required reports and includes one tracked scratch file.
