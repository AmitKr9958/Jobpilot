# Branch Reconciliation Report — Phase 0

**Repository:** D:\jobpilot-pro  
**Branch:** feature/jobright-parity-completion (created from feature/links-and-mcp)  
**Base branch compared:** main (7ac367e) → feature/links-and-mcp (642a3e3)  
**Commits compared:** 200 commits ahead of main  
**Files changed:** 2,704 files (160,059 insertions, 17,324 deletions)  
**Report date:** 2026-12-24

---

## Summary

The `feature/links-and-mcp` branch is 200 commits ahead of `main` and contains the most complete existing implementation of JobPilot Pro. A new recovery branch `feature/jobright-parity-completion` was created from `feature/links-and-mcp` as the safest verified base for Phase 0 work. All 2,704 changed files were classified into the eight Phase 0 categories below.

---

## Classification Results

### Category 1 — Valid Production Source Code (~294 files)

Production backend source, extension source, frontend source, and shared packages.

| Path | Count | Description |
|------|-------|-------------|
| `backend/app/` (non-test) | 145 | FastAPI routes, services, db models, migrations, schemas |
| `backend/` (root config) | 12 | requirements.txt, pyproject.toml, alembic.ini, Dockerfile, conftest.py, __init__.py |
| `apps/extension/src/` | 30 | Chrome Extension Manifest V3 source (background, content, lib, popup, side_panel) |
| `apps/web/app/` | 44 | Next.js App Router pages |
| `frontend/src/` | 45 | Next.js 16 frontend source |
| `extension/` | 9 | Authoritative Chrome extension (index.html, package.json, vite.config.ts, src) |
| `agent/browser-service.mjs` | 1 | MCP browser automation service |
| `agent/mock-ats-server.mjs` | 1 | Mock ATS test server |
| `packages/` | 11 | Shared ai/db packages |

### Category 2 — Valid Test Source Code (~198 files)

| Path | Count | Description |
|------|-------|-------------|
| `backend/app/tests/` | 49 | Backend unit and integration tests |
| `agent/tests/` | 1 | Browser service test |
| `tests/career-website-lab/` | 11 | ATS template fixtures (Greenhouse, Lever, Workday, etc.) |
| `apps/extension/tests/` | 104 | Extension unit tests |
| `scripts/` | 33 | E2e and acceptance test scripts |

### Category 3 — Useful Documentation (~310 files)

| Path | Count | Description |
|------|-------|-------------|
| `docs/` | 87 | Architecture, security, deployment, AI provider docs |
| `reports/` | 143 | Audit, acceptance, verification, security reports |
| Root `*.md` | ~80 | CLAUDE.md, README, INSTALLATION_AND_USER_GUIDE, phase reports, acceptance reports |

### Category 4 — Generated Build Artifacts (~76 files)

| Path | Count | Description |
|------|-------|-------------|
| `.turbo/cache/` | 18 | Turbo build cache (binary .tar.zst, up to 52MB each) |
| `frontend/.next/` | 20 | Next.js build output |
| `releases/` | 24 | Release zips and .sha256 checksum files |
| `apps/extension/test-dist/` | 14 | Extension test distribution build |

### Category 5 — Debug-Only Artifacts (~60 files)

| Path | Count | Description |
|------|-------|-------------|
| `apps/extension/*.mjs` (root-level debug) | ~45 | Debug/test scripts (test-popup*.mjs, test-debug*.mjs, test-extension-load*.mjs, etc.) |
| Root-level debug scripts | ~15 | launch_chrome_cdp.mjs/.ps1, load_extension_via_cdp.mjs, test_ext_load*.mjs, playwright_cdp_test.mjs, etc. |

### Category 6 — Browser-Profile Data (~1,547 files) ← PHASE 1 REMOVAL

| Path | Count | Description |
|------|-------|-------------|
| `apps/extension/test-user-data*/**` | ~1,467 | Chrome browser profile data (Cookies, Login Data, History, Local Storage, Session Storage, Cache, GPUCache, Sessions, Network data, .dmp crash dumps, .pma metrics) |
| `apps/playwright-profile/**` | 28 | Playwright browser profile (Cookies, Web Data, Preferences, Sessions, etc.) |
| `.turbo/cache/` | 18 | (also counted in Category 4) |

### Category 7 — Sensitive / Potentially Sensitive Data

| Path | Description |
|------|-------------|
| `.env`, `.env.local` | Root environment files (untracked, but present) |
| `backend/.env.example` | Backend env template |
| `frontend/.env.example` | Frontend env template |
| `deploy/staging.env.template` | Staging env template |
| `dev.db` | Local SQLite database (untracked, 565KB) |
| `Cookies`, `Login Data` | Browser profile credential stores (within Category 6) |

### Category 8 — Obsolete / Duplicate Implementation

Older report duplicates, alternative architecture docs, and superseded implementation variants scattered across `docs/` and root-level `*.md` files. These should be reviewed during Phase 1 cleanup but are not actively harmful.

---

## Recovery Branch

- **Branch name:** `feature/jobright-parity-completion`
- **Based on:** `feature/links-and-mcp` (commit 642a3e3)
- **Reason:** `feature/links-and-mcp` is the most complete existing implementation, 200 commits ahead of `main`, and is an ancestor of `recovery/phase0-baseline`. It contains the MCP integration, extension source, backend services, and frontend code needed for Jobright parity completion.
- **Working tree:** Clean at creation
- **Status:** Ready for Phase 0 work

---

## Phase 1 — Git Security and Repository Cleanup (Planned)

The following actions are identified but not yet executed:

1. **Remove browser-profile files from Git tree (~1,547 files)** — `apps/extension/test-user-data*/**` and `apps/playwright-profile/**`. Preserve synthetic ATS HTML fixtures (`agent/mock-ats/*.html`, `tests/career-website-lab/`) and legitimate test scripts.
2. **Remove `.turbo/cache/` and other generated caches** — 18 binary cache files plus `frontend/.next/` build output.
3. **Add comprehensive `.gitignore` rules** — Cover browser profile subdirectories under `apps/extension/`, `.turbo/cache`, `node_modules` at root, `package-lock.json`/`pnpm-lock.yaml`, `reports/`, `docs/screenshots`, `dev.db`, `.env` files.
4. **Add repository artifact-validation check to CI** — Prevent re-accumulation of browser profile and cache files.
5. **Scan tracked files and Git history for exposed secrets** — API keys, tokens, credentials in source, logs, and reports.
6. **Produce `docs/security/REPOSITORY_SECURITY_CLEANUP.md`** — Document all removals and findings.

---

## Next Step

Proceed to Phase 1: remove browser-profile data from the Git tree and add `.gitignore` rules.