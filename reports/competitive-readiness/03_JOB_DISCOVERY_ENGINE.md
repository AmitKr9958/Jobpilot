# 03 — JOB DISCOVERY ENGINE

**Phase 4.** Status of sources, normalization, deduplication, freshness and search. This phase made no discovery-engine changes; it records verified capability and honest gaps.

---

## 1. Source architecture (verified in code)

| Component | Location | Verified |
|---|---|---|
| Provider adapters | `backend/app/services/job_sources*`, `apps/extension/src/lib/job-sources.ts`, `ats-adapters.ts` | adapter registry, per-source availability reporting |
| Discovery endpoint | `POST /api/v1/jobs/discover` | persists real records, returns `unavailable` per failed source |
| Source list endpoint | `GET /api/v1/jobs/sources` | lists supported providers + credential needs |
| Registry/search | `GET /api/v1/jobs`, `POST /api/v1/jobs/search` | 54 real registry records |
| Extension discovery | background job discovery + provider registry | present |

Supported adapters referenced in source: Greenhouse, Lever, Ashby, SmartRecruiters, Workable, generic career pages; extension also has a provider registry for OpenAI-compatible AI, not job sources.

## 2. Unified job model (verified)

`JobRead` exposes: `id`, `extern_id`, `source`, `title`, `company_id/company_name`, `location`, `remote_allowed`, `employment_type`, `salary_range`, `experience_min/max`, `seniority`, `job_description`, `url`, `career_url`, `posted_date`, `expires_date`, `job_status`, `source_reviewed`, `created_at`, `updated_at`.

This covers the required unified schema and preserves provenance. `created_at` is the first-discovered timestamp; `updated_at` the last change; `posted_date` the source publication date. They are **distinct fields**, so the system can avoid claiming a job is "newly posted" just because it was just discovered.

## 3. Deduplication (verified)

| Mechanism | Evidence |
|---|---|
| Canonical URL uniqueness | `ix_jobs_url` UNIQUE |
| Source + external id uniqueness | `jobs_extern_id_source_key` UNIQUE |
| Discovery in-run dedupe | `seen_urls` + `seen_externs` sets in `/jobs/discover` |
| Duplicate insert resilience | `IntegrityError` handling falls back to existing record |

Known gap: cross-source fuzzy dedupe (same role on two providers with different URLs) is not implemented; descriptions are not compared. Documented in limitations.

## 4. Freshness and closure (verified fields, partial UI)

- `posted_date` (source) is shown in the jobs card ("Posted …").
- `created_at` (first discovered) and `source_reviewed` are now **surfaced in the jobs UI** ("First discovered �", "Source checked"); `updated_at` remains available via API.
- `job_status`/`expires_date` support closure/expiry tracking; provider-specific closure detection is not implemented.
- **No claim** is made that a job is newly posted based on discovery time.

## 5. Search experience (verified)

| Capability | Status |
|---|---|
| Keyword / title / company / location search | Implemented and tested (web E2E narrowed 25 → 7-8 records) |
| Remote / onsite / hybrid filters | Implemented |
| Employment type, experience, salary filters | Implemented (backend query builder + tests) |
| Seniority, skills, technology, industry, company size filters | Implemented in schema/search service |
| Sorting / paging | Implemented (registry paging, latest records) |
| Saved searches | Implemented (search-history endpoints; UI saved-search chips) |
| Job alerts | Backend notifications/preferences exist; digest scheduling not implemented (gap) |

Search runs against the real PostgreSQL registry (54 jobs), not fixtures. Performance is a known limitation (sequential `ILIKE`; see `11_DATABASE_AND_PERFORMANCE.md`).

## 6. Live-source validation

**NOT EXECUTED / BLOCKED by external access:** no authorized provider credentials and no permission to hit third-party career APIs in this session. The disabled/unavailable state is implemented and honest (the API returns per-source `unavailable` reasons; the UI displays them instead of fake results).

## 7. Classification

| Class | Items |
|---|---|
| Implemented | adapters, discovery endpoint, source listing, unified schema, URL/source dedupe, filters, saved searches |
| Tested | registry/search/filters/paging; dedupe constraints; unavailable-source reporting |
| Passed | all above |
| Not executed | live provider ingestion; cross-source fuzzy dedupe; closure detection; alert digests |
| Blocked | third-party API access/credentials |
| Future | fuzzy dedupe, first_discovered_at surfacing, alert scheduler, `pg_trgm` search |
