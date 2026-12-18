# Implementation Status — JobPilot Pro 5.0

**Updated:** 2026-12-18 · **Branch:** `feature/links-and-mcp`
**Rule:** a row says "implemented" only when code exists, is wired end to end, and has test evidence.

Legend: **Existing** = shipped before 5.0 · **New** = added in 5.0 · **Partial** = works with a
documented limitation · **Missing** = no implementation.

---

## 1. Safety and submission control

| Requirement | Status | Evidence |
|---|---|---|
| Manual submission is the default | **New** | `agent_settings.auto_submit=False`; test `test_new_agent_settings_default_to_manual_submit` |
| Explicit consent required for automatic submission | **New** | `auto_submit_confirmed_at`, stamped only by `PUT /agent/settings`; worker gate `worker.py` |
| Restored pre-fix backup cannot auto-submit | **New** | migration `h4d5e6f7a8b9` (no backfill); test `test_worker_refuses_legacy_unconfirmed_auto_submit` |
| Browser refuses unauthorised submit | Existing | `agent/browser-service.mjs` `/submit` requires `authorized:true` |
| MCP cannot submit | Existing | 24 tools, none calls `/submit` |
| Emergency stop | Existing | `worker.py` checked before submit branch |
| Confirmation dialog before irreversible submit | **Missing** | single-click UI; tracked as P2 |

## 2. MCP surface (required list)

| Tool | Status |
|---|---|
| `search_jobs`, `get_recommended_jobs`, `match_score`, `save_job`, `get_profile`, `parse_resume_text`, `tailor_resume`, `dashboard` | Existing |
| `get_job_details`, `get_saved_jobs`, `get_application_status`, `get_application_history`, `get_skills_gap`, `generate_screening_answer`, `generate_cover_letter`, `create_profile_from_resume`, `get_system_health` | **New** (9 tools; 24 total) |
| `parse_links`, `queue_links`, `list_queue`, `queue_counts`, `open_next`, `preview_item` | Existing (queue control) |
| Per-user auth on every user-scoped call | Existing | JWT per request from `JOBPILOT_TOKEN(_FILE)` |
| No shared demo key, no public HTTP endpoint | Existing | stdio only; token file |

## 3. Job intelligence

| Requirement | Status | Note |
|---|---|---|
| Discovery from permitted sources | Existing | Arbeitnow, Remotive, Adzuna, Greenhouse/Lever/Ashby board APIs (`services/job_sources.py`) |
| Normalisation + dedupe + expiration | Existing | `job_dedupe.py`, canonical URLs |
| Job record fields (salary, work mode, source id, verification time) | Partial | schema has most; salary often absent at source |
| Matching with transparent dimensions | Existing | deterministic scorer + `subscores`; evidence per match |
| Skills gap endpoint | **New (MCP)** | `get_skills_gap` wraps `/jobs/{id}/match` |
| Freshness scoring / incremental ingestion | Partial | source adapters + scheduled tasks; no dedicated freshness score |
| No LinkedIn scraping | Existing | public APIs only |

## 4. Resume intelligence

| Requirement | Status |
|---|---|
| PDF/DOCX/TXT parsing, encrypted at rest | Existing |
| Scanned PDF OCR | Missing (documented; never invents text) |
| Versioning + comparison | Existing (`/resumes/{id}/versions`, `/resume/compare`) |
| Review-before-activate tailored version | Existing (`generate-version`, explicit activation) |
| Profile import from resume | **New (MCP)** `create_profile_from_resume`; skips profile without an explicit name |

## 5. Web application

| Page | Status |
|---|---|
| Dashboard `/overview`, Discover `/jobs`, Saved `/saved-jobs`, Applications `/applications` | Existing |
| Recommended `/recommended` with matched/missing skills | Existing |
| Profile `/profile`, Preferences `/settings/preferences` | Existing |
| Resume `/resume`, compare `/resume/compare` | Existing |
| Cover letters `/cover-letters`, Interview `/interview`, mock `/interview/mock` | Existing |
| Assistant `/assistant`, Automation `/automation` | Existing |
| Agent `/agent`, assisted queue `/agent/assisted` | Existing |
| Bulk queue `/queue`, MCP `/mcp`, Operations `/ops`, Analytics `/analytics` | **New (5.0 workstream)** |
| Skills gap page `/skills` | **New** — per-job covered/missing skills + most-requested gaps, from the deterministic matcher |
| Admin `/admin` | **New** — role-gated read-only overview (`/api/v1/admin/overview`); counts only, no user rows, no admin actions. User-management APIs remain out of scope. |
| Activity history page `/activity` | **New** — append-only agent activity feed (`/agent/activity`) |
| MCP settings page | **Partial** — `/mcp` documents connection, no credential management UI |
| System settings | **Partial** — `/settings` covers AI; browser/extension settings are in the extension |

## 6. Chrome extension

| Requirement | Status |
|---|---|
| Job detection, ATS detection, field classification | Existing |
| Autofill with sensitive-field gates, never submits | Existing |
| Match display, save job, popup/side panel | Existing |
| Dynamic + multi-step + shadow DOM + iframe handling | Existing (fixtures) |
| Live ATS classification accuracy | **Measured** 2026-12-18: overall P/R/F1 **0.933**; Lever 1.00, Ashby 0.90, Greenhouse 0.90 (`docs/ATS_CLASSIFICATION_ACCURACY.md`) |
| Workday | **Unverified** — JS shell did not hydrate in the probe |

## 7. AI

| Requirement | Status |
|---|---|
| Ollama local-first, provider gateway, no paid fallback | Existing (14 providers flagged free/paid) |
| Screening grounded in approved facts, hallucination rejection | Existing (25 tests) |
| Latency budget | **Risk** — 147 s cold call measured; async + deterministic fallback required |
| Resume tailoring / cover letters | Existing |

## 8. Operations and security

| Requirement | Status |
|---|---|
| Health/readiness, DB checks, backup drill | Existing + `scripts/backup_drill.py` |
| Audit trail, admin-only audit API | Existing |
| CORS / JWT / upload caps / encryption at rest | Existing |
| Restore safety for auto-submit | **New** |

## 9. Honest summary

- **Implemented in 5.0 so far:** fail-closed consent marker, 9 new MCP tools, baseline document,
  DB migration with verified backup.
- **Not yet implemented:** ATS classification benchmark (precision/recall), AI screening accuracy
  report, performance benchmark under load, skills-gap admin pages, coverage of the full 24-page list.
- **No competitor-superiority claim is made** — the benchmark document will separate verified facts
  from product-positioning language.
