# 02 - ARCHITECTURE AND INTEGRATION

**Phase B.** Verified against the running system and source, not assumed from documentation.

---

## 1. System diagram (verified components)

```
                    +-------------------------------------+
                    |  Google Chrome 158 (only target)    |
                    |                                     |
                    |  Web app (Next.js, :3000)           |
                    |      |  fetch + Bearer JWT           |
                    |      v                              |
                    |  Backend API (FastAPI, :8000)       |
                    |      |                              |
                    |      v                              |
                    |  PostgreSQL 17 (:5432, jobpilot_e2e)|
                    |                                     |
                    |  MV3 extension (apps/extension/dist)|
                    |   background.js  <-> content.js     |
                    |   popup / side panel / dashboard    |
                    |   AI settings (encrypted vault)     |
                    |        | fetch + Bearer JWT          |
                    |        +--> same backend :8000       |
                    +-------------------------------------+
```

Both products share one backend, one user identity and one database. The extension authenticates with the same JWT issued by `/api/v1/auth/login` and stores it in an encrypted local credential vault (`backend_session`), never in web-accessible storage.

## 2. Component inventory

| Component | Location | Verified |
|---|---|---|
| Web app (Next.js 16, React 19) | `frontend/src` | 14 routes; production build; 32-check Chrome E2E |
| Backend (FastAPI) | `backend/app` | 95 OpenAPI routes; 153 tests; health/readiness/version |
| Database | PostgreSQL 17 `jobpilot_e2e` | migrations at `e3f7a9c1b204`; 39 tables; persistence harness |
| Extension (MV3) | `apps/extension` | built `dist`; loaded into Chrome; 21-check E2E |
| AI provider abstraction | `backend/app/services/ai*`, extension `lib/ai-*` | local Ollama path + disable/fallback |
| File storage | `ARTIFACTS_DIR` (`data/artifacts`) | encrypted résumé blobs; ownership checks |
| Background scheduler | `backend/app/services/scheduler.py` | disabled by default |

## 3. Data flow (verified request paths)

| Flow | Path | Evidence |
|---|---|---|
| Registration/login | `POST /api/v1/auth/register`, `/login` → JWT | E2E + extension sync |
| Profile | `PUT/GET /api/v1/users/me/profile` | web E2E; extension sync pulled profile |
| Preferences | `PUT /api/v1/users/me/preferences` | web E2E |
| Résumé | `POST /api/v1/resumes/upload` → encrypted blob + sections | web E2E; backend tests |
| Jobs | `GET /api/v1/jobs`, `POST /jobs/search`, `POST /jobs/discover` | web E2E; registry (54 jobs) |
| Matching | `GET /jobs/{id}/match`, `POST /jobs/match/batch` | web E2E; deterministic backend scorer |
| Saved jobs | `POST/GET/DELETE /api/v1/saved-jobs` | web E2E |
| Applications | `POST/PUT /applications`, `PUT /applications/{id}/submit?confirm=true` | web E2E; human-confirmation gate |
| Analytics | `GET /api/v1/analytics/dashboard` | web E2E (charts render) |
| AI | `/api/v1/ai/*` (status, models, chat proxy) | local Ollama probe |
| Extension sync | `JOBPILOT_SYNC_WITH_BACKEND` → backend jobs/profile/applications | extension E2E (jobs=54, profile=true, apps>=1) |
| Extension detection | content script → `JOB_DETECTED` → background store | extension E2E (mock job page) |
| Extension autofill | background → content `UNIVERSAL_AUTOFILL` | extension E2E (6 verified fields, sensitive withheld) |

## 4. Security boundaries

- All user-scoped endpoints require a Bearer JWT; extension and web share it.
- User data is filtered by `user_id` server-side; cross-user access returns 404 (verified).
- Extension privileged messages (credentials, storage export, backend sync) require an extension-UI origin; content scripts cannot invoke them (code + runtime behaviour).
- Résumés are AES-256-GCM encrypted at rest; downloads are ownership-checked.
- Final application submission is never automatic: the extension workflow requires `finalSubmitAuthorized` and never clicks submit; the backend requires `confirm=true` + `reviewed=true`.

## 5. Integration defects found and assessed

| Observation | Assessment |
|---|---|
| Extension profile sync writes a flat `profile` key while the profile manager reads `candidate_profile` | **Not a defect in practice**: the background `getProfile()` merges both, so synced identity fields are used by autofill and matching (verified end to end). Documented as a non-obvious design. |
| Synced profile does not import skills/experience from the backend | Real (minor) gap: extension autofill fills identity/links from sync; skills/experience require the extension's own profile editor. The web app manages the full professional profile. Listed in known limitations. |
| AI-disabled detection path returns a neutral 50 match in the background | Correct graceful fallback; the deterministic explainable matcher (`MATCH_SCORE`) still returns full factor/skill detail and was verified. |
| `Location` field withheld during autofill | **Correct**: low-confidence mapping requires explicit approval (verified as `skipped: not-approved`). |

## 6. Ports and URLs

| Purpose | URL |
|---|---|
| Web app | http://127.0.0.1:3000 |
| Backend API | http://127.0.0.1:8000 |
| Health / readiness / version | `/api/v1/health`, `/api/v1/ready`, `/api/v1/version` |
| Mock career site (tests only) | http://127.0.0.1:8099 |
| PostgreSQL | 127.0.0.1:5432 (`jobpilot_e2e`) |

## 7. Architecture verdict

**PASS** - the two products are genuinely integrated through one authenticated backend and one database; no disconnected mock layers were found.
