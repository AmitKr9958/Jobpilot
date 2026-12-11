# JobPilot Pro 3.5.0 — Release Notes

**Release candidate:** 3.5.0
**Date:** 2026-12-10
**Baseline:** 3.4.0 (`d182477`)
**Branch:** `final/production-readiness`
**Cost:** local-only, zero paid services

---

## Highlights

### 1. Universal custom AI providers

- Per-user provider configurations for **Ollama, OpenAI-compatible endpoints,
  DeepSeek, OpenRouter, Google Gemini, Anthropic Claude, Groq and any custom
  endpoint**.
- Multiple independent API keys per account. Keys are encrypted with
  AES-256-GCM and never returned by the API (masked suffix only).
- New **AI Settings** UI with provider templates, API key input, base URL, chat
  path, model entry/discovery, **Test connection (works before save)**,
  save/edit/delete, enable/disable, default selection, per-task routing and
  **usage/request history**.
- Per-task routing for job analysis, job matching, résumé tailoring, cover
  letters, interview prep, mock interviews and career assistant.
- Optional per-task fallback that only runs when explicitly configured.
- Honest attribution: responses and usage history show the provider/model that
  actually served the request.
- SSRF-safe custom base URL validation (HTTPS-only for remote, blocks
  RFC1918/link-local/metadata, rejects URL credentials/query/fragments).

### 2. Résumé parsing

- Fixed the real reason employment history was missing: mojibake-corrupted
  bullet constants and single-line-only job header detection.
- New block-based employment parser handles multi-line headers, DOCX tables,
  multi-page PDFs, mixed date formats, `Title | Company` ordering and
  `•`/`●`/`▪`/U+F0B7 bullets.
- Extracts personal info, headline/summary, employment (company, designation,
  dates, current flag, location, responsibilities, achievements, technologies,
  projects, metrics), skills, education, certifications, projects, awards,
  languages and publications.
- Overlap-safe experience calculation; missing dates reported as unknown
  rather than invented.
- New `POST /resumes/{id}/reparse` and
  `PUT /resumes/{id}/sections/experience` endpoints for review/correction.
- Originals remain encrypted and byte-for-byte untouched.

### 3. Profile

- New **My Profile** page and sidebar entry (the page and nav entry were
  simply missing; backend APIs already existed).
- All 15 requested sections including preferences, salary, work preferences,
  résumé documents and a truthful completion indicator.
- Edit/Save/Cancel, validation, success/error feedback, persistence after
  refresh, logout and login.

### 4. Product and UX

- Grouped navigation with the 12 requested destinations plus preserved
  "More" routes.
- New pages: Saved Jobs, Cover Letters, Analytics, Notifications, and
  Settings/Preferences.
- Mobile bottom navigation fixed to 5 destinations (was overflowing with 17).
- Optional local companion probe is now user-initiated (no more console errors
  on every settings load).
- `POST /jobs/{id}/match/ai` for explainable AI-enhanced matching.

### 5. Quality

- **221 backend tests pass** (6 pre-existing skips); run twice.
- **65/65 live API E2E checks pass** across workflows A–H.
- **21/22 Chrome UI checks pass** on the production build.
- `tsc --noEmit` and `eslint --max-warnings=0` pass.
- Production `next build` passes with CSP hash generation.
- Alembic `upgrade head` verified on a disposable PostgreSQL database
  (41 tables, revision `a6d3f8c04e21`, including the new AI tables).

---

## Breaking / behavioural changes

- Deleting the last AI provider no longer causes Ollama to be re-created on the
  next page load. A tombstone is retained (with the key erased) so the account
  is not silently re-provisioned.
- AI usage history now records the provider/model that actually served the
  request rather than the server-wide `AI_PROVIDER` env value.
- `POST /api/v1/ai/config/{id}/test` now requires a model to be set and uses
  the configured chat path/protocol.

---

## Known limitations

- No paid provider was called (no credits). Anthropic/Gemini/OpenAI/DeepSeek
  adapters are implemented and mock-tested, but need a user key for a real
  connection test.
- Chrome extension E2E (load/service worker/auth/sync/form detection/autofill)
  was **not re-run** in this session; prior 3.4.x CDP evidence stands. No real
  ATS was tested and no compatibility is claimed.
- Live job-board ingestion remains out of scope; jobs come from permitted
  sources, imports and admin-seeded records.
- External notification delivery (email/SMS) is not provided.
- Mock interview scoring is deterministic, not AI-graded.
- DNS-rebinding protection for user-supplied base URLs is limited; a hosted
  deployment should add an egress proxy.

---

## Upgrade steps (operator)

1. Back up the database and existing `data/` artifacts (unchanged requirement).
2. `cd backend && .venv\Scripts\python.exe -m alembic upgrade head`.
3. Restart the backend.
4. Rebuild the frontend with `npm run build` (optionally set
   `NEXT_PUBLIC_API_URL`; local HTTP requires `ALLOW_INSECURE_LOCAL_API=true`).
5. Rebuild the extension with `cd apps/extension && npm run build` and reload
   the unpacked `dist/` in Chrome.

No user credentials, provider keys or previous releases were deleted.