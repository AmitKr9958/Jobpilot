# BASELINE — JobPilot Pro 3.5.0 upgrade

**Audit date:** 2026-12-11 (second-pass verification and completion)
**Baseline commit:** `d182477873068c161470399a99917dc20f234851` — verified as HEAD
**Branch:** `final/production-readiness`
**Tags:** `v3.1.1` (untouched)
**Working tree at audit start:** dirty. A previous session (2026-12-10) had left
an unfinished 3.5.0 attempt: new AI-provider backend, a résumé parser v2, a
Profile page, reports and release ZIPs, none of it committed. **Nothing was reset,
discarded or overwritten.** A copy of the previous 3.5.0 release artifacts is
preserved in `releases/archive-2026-12-10/`.

---

## 1. Repository state (measured, not assumed)

| Item | Observed |
|---|---|
| HEAD | `d182477` (same as the reported baseline) |
| Version files | root / frontend / extension package.json bumped to `3.5.0`; `backend/app/config.py VERSION = "3.5.0"` |
| Prior releases | `releases/` preserved (3.0–3.4 artifacts untouched); the previous 3.5.0 build was archived, then rebuilt |
| Prior reports | 100+ root-level reports preserved; `reports/upgrade-3.5.0/` rewritten with this session's evidence |
| Databases | `dev.db` and the PostgreSQL databases preserved; all verification used disposable databases (`backend/data/final_verify350.db`, `jobpilot_mig350_verify`) |
| Services | PostgreSQL (5432) and Ollama (11434) running; backend/frontend started only for verification |
| Backend deps | `backend/.venv` (Python 3.14.9, pytest 9.2) |
| Frontend deps | `frontend/node_modules`, `apps/extension/node_modules` present |

---

## 2. Architecture inspected

- **Frontend:** Next.js 16.5 app router + React 19 + Tailwind 4. 18 app routes,
  `AppShell` navigation, 26 static pages in the production build.
- **Backend:** FastAPI + SQLAlchemy + Alembic, ~40 ORM tables, 41 after migration.
  Sync `SessionLocal` for request-scoped routes.
- **Database:** PostgreSQL primary, SQLite supported for local/test.
- **AI:** per-user provider config (`ai_provider_configs`, `ai_routing_rules`,
  encrypted keys) layered over the legacy env-provider path.
- **Extension:** MV3 (Vite + React), credential vault, form engine, 12 source
  descriptors.
- **Résumé:** `pdfplumber`→`pypdf`, `python-docx`, heuristic v2 parser, encrypted
  originals, `resume_sections`, `resume_versions`.
- **Profile:** complete backend (`user_profiles`, work experience, education,
  skills, certifications, preferences) — the page did not exist at baseline.

---

## 3. Root causes confirmed at baseline

1. **Only Ollama visible** — provider configuration was one server-wide env
   setting, surfaced read-only. No per-user table, no write API, no UI.
2. **No multi-key / per-task model management** — one base/model/key per server;
   usage rows hard-coded the env provider.
3. **Résumé employment extraction broken** — the prior parser missed whole jobs
   (no-space date ranges, ISO dates, tables), fabricated an employer from a
   dash-bullet, and could crash `/sections` (14 confirmed defects, `tmp/audit-resume/findings.md`).
4. **Profile tab missing** — no `/profile` page and no navigation entry. The API
   was healthy.
5. **Additional latent defects found in this pass** —
   `POST /search-history` returned 500 (missing service re-export); every AI route
   returned an opaque 500 after deleting the last provider; SSRF validation was
   string-only (DNS/IPv6/numeric bypasses); the consent gate read the env URL
   instead of the per-user one; screening answers ignored routing and called
   Ollama; fabricated preference defaults were persisted for new accounts; the
   hidden-key mask leaked 4 characters; failed AI calls were never metered.

---

## 4. Verification baseline (before changes, measured)

| Suite | Result |
|---|---|
| `pytest app/tests -q` | **221 passed, 6 skipped** (pre-existing suite, run twice) |
| `scripts/e2e_3_5_0_workflows.py` | **failed** at the time — no seeded jobs (Workflow D) and `POST /search-history` 500 |
| `tsc --noEmit` / `eslint` / `next build` | pass (production build, 25 HTML pages) |
| Chrome browser E2E (prior build) | 22/22 pass |
| Chrome extension CDP | 19 pass / 1 blocked / 20 |

This session then expanded the suite and re-ran everything after the fixes
(see `E2E_TEST_REPORT.md`): **320 passed, 6 skipped, twice**.

---

## 5. What was preserved (deliberate)

- The env-provider AI path and `/api/v1/ai/*` proxy (backward compatible).
- Every existing route and page; new navigation entries were added, none removed.
- Existing tests: none deleted or weakened to get a green run. Two tests that
  asserted the *old fabricated preference defaults* were updated to assert the new
  honest behaviour and a real round-trip; one consent test was updated for the new
  per-user provider semantics while still asserting 403 on all four AI routes.
- `dev.db`, PostgreSQL data, `.env` files, prior release artifacts, tags, reports.
- The local Ollama configuration/endpoint.

---

## 6. Work performed in this pass (summary)

| Area | Change |
|---|---|
| AI | Fixed routing (no silent substitution, actionable 409s), screening routing, consent against the resolved endpoint, usage status/error metering, provider-id uniqueness + migration, redirect/2xx correctness, probe rate limit, fixed mask, DNS/IPv6/numeric SSRF validation, `kind`/path validation |
| Résumé | 17 parser defects fixed (5 High), parser exceptions surfaced, heading variants, stale-section retirement on re-parse, résumé→profile employment sync |
| Profile | Tab restored and made robust: empty provisioning, honest empty preferences, URL clearing, date/email/experience validation, completion indicator, sticky sidebar, mobile “More” sheet, inline accessible validation, in-place settings error states |
| Product | Tailored-version save + master-vs-version comparison endpoint/UI, search history fixed, duplicate detection verified, analytics/notifications verified |
| Tests | +8 new test modules (~100 new checks) and expanded live/browser E2E; full suite twice |
| Release | Source ZIP + Chrome extension ZIP + SHA-256, migration verified on disposable PostgreSQL |

---

## 7. Reports in this directory

1. `BASELINE.md` (this file)
2. `AI_PROVIDER_REPORT.md`
3. `RESUME_PARSING_REPORT.md`
4. `PROFILE_REPORT.md`
5. `JOBRIGHT_GAP_ANALYSIS.md`
6. `E2E_TEST_REPORT.md`
7. `SECURITY_REPORT.md`
8. `USER_GUIDE.md`

Machine-readable evidence lives under `tmp/` (git-ignored):
`tmp/final_e2e_api.txt`, `tmp/e2e-3.5.0-results.json`,
`tmp/final_browser_e2e.txt`, `tmp/e2e-3.5.0-browser/results.json`,
`tmp/final_resume_review_ui.txt`, `tmp/final_pytest_run1.txt`,
`tmp/final_pytest_run2.txt`, `tmp/ext_cdp_verify.txt`,
`tmp/audit-ai/findings.md`, `tmp/audit-resume/findings.md`,
`tmp/audit-ux/findings.md`.
