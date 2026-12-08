# FRONTEND ↔ BACKEND INTEGRATION AUDIT — JobPilot Pro

**Method:** static extraction of every `/api/v1/...` reference in `frontend/src` compared against the live backend OpenAPI document (`/openapi.json`), plus unauthenticated probing of protected endpoints. Read-only.

**Tool:** `scripts/integration_audit.py` → `tmp/audit/integration_audit.json`

```
backend routes                 : 95
frontend-referenced routes     : 64   matched=64   missing=0
```

---

## 1. Endpoint contract

Every API path the web client calls exists on the backend. **Zero** frontend calls target a missing route. This includes template-literal calls with path parameters and query strings (the scanner handles `${...}` interpolation).

Representative verified contracts:

| Frontend call | Backend route | Verified |
|---|---|---|
| `loginRequest` → form-encoded `username`/`password` | `POST /api/v1/auth/login` | 200 in E2E + harness |
| `registerRequest` → `{email, password, full_name}` | `POST /api/v1/auth/register` | 201 in E2E + harness |
| `api<Job[]>("/api/v1/jobs/search")` | `POST /api/v1/jobs/search` → **bare array** of `JobRead` | matches (harness asserts `list=True`) |
| `api<{items, total}>("/api/v1/jobs?page=…")` | `GET /api/v1/jobs` → `JobList` | matches paging UI |
| `api<{matches: …}>("/api/v1/jobs/match/batch")` | `POST /api/v1/jobs/match/batch` → `{matches, missing_job_ids}` | matches |
| `api<{items: …}>("/api/v1/saved-jobs")` | `GET /api/v1/saved-jobs` → paginated | matches |
| `api<{items: Application[]}>("/api/v1/applications?page=1&page_size=100")` | `GET /api/v1/applications` | matches |
| `PUT /api/v1/applications/{id}/submit?confirm=true` | requires `confirm` **and** `reviewed` | enforced |
| `PUT /api/v1/users/me/preferences` | `PreferencesUpdate` | matches |
| `GET /api/v1/users/me/preferences` | now **200 with persisted defaults** (was 404) | new contract, regression-tested |
| resume upload (`FormData` with `file`, `title`) | `POST /api/v1/resumes/upload` (multipart) | 201 in E2E |

The earlier suspicion that the frontend asserted the wrong `/jobs/search` shape was **not** a defect: the backend intentionally returns a bare array and the frontend types it as `Job[]`. The mismatch was in a test expectation, not the product.

## 2. Health endpoint contract (the `/health` vs `/api/v1/health` question)

| Path | Status | Owner | Decision |
|---|---|---|---|
| `/api/v1/health` | **200** | FastAPI backend | **canonical** liveness + readiness payload (`database`, `readiness`, `rate_limit_backend`, `scheduler_running`, `uptime`) |
| `/api/v1/ready` | **200** | FastAPI backend | canonical readiness probe (503 when the database is unavailable) |
| `/health` | 404 on the backend | — | belongs to the **separate optional Ollama companion** (`backend/app/companion.py`, port 11435) |

No duplicate `/health` alias was added to the backend. Adding one would create two contracts for one process and hide misconfiguration. The frontend's only `/health` call is `extension-bridge.ts → http://127.0.0.1:11435/health` (the companion), which is correct.

When the database was misconfigured, `/api/v1/health` honestly reported `database: "unavailable"` / `readiness: "degraded"` and `/api/v1/ready` returned 503 — proving the contract distinguishes liveness from readiness.

## 3. Authentication and session handling

- Bearer token in `Authorization: Bearer …`, stored in `sessionStorage` (not `localStorage`, not a cookie) → no ambient credential, so CSRF is not applicable to the API.
- `api()` attaches the token to every request and, on **401**, clears the session and emits `jobpilot:unauthorized`; protected pages then redirect to `/login`.
- Expired-at-bootstrap sessions now redirect to `/login?reason=expired` (fixed this session; regression check `S04`).
- Logout calls `POST /api/v1/auth/logout` (server-side `jti` revocation + `token_version`), clears storage, resets the companion token and hosted-AI consent.
- `.gitignore` keeps `.env` out of Git; only `.env.example` is tracked.

Unauthenticated probes (all protected endpoints):

```
/users/me            401
/jobs                401
/applications        401
/saved-jobs          401
/analytics/dashboard 401
```

## 4. Loading / empty / error states (verified in the browser)

| State | Evidence |
|---|---|
| Loading | `Loading` component with `role="status"` used on jobs, applications, resume, overview |
| Empty | Applications "No application records", jobs "No jobs yet", dashboard "No applications yet"/"No jobs in the registry" |
| Error | `ErrorBanner` with `role="alert"` — verified by aborting `/api/v1/jobs` (`S05` showed "Cannot reach the backend…") |
| Invalid input | Wrong password surfaces the backend message "Incorrect email or password" (`S02`) |
| Unauthorized | `/applications` without a token → `/login` (`S03`) |
| Data refresh | Save/update actions re-fetch and re-render without a full reload |
| Navigation | All shell routes (`/overview`, `/jobs`, `/resume`, `/applications`, `/automation`, `/settings`) resolve; no 404 route observed |
| Hydration | Zero page errors in the whole E2E journey (`D02`) |
| Console | **No unexpected console errors** on the main journey after fixing the favicon and preferences 404 (`D01`). The single remaining main-journey entry is the optional Ollama companion probe to `127.0.0.1:11435` (`ERR_CONNECTION_REFUSED`), which the UI is designed to report as offline. Other contexts log only deliberate failures (wrong-password 401, forced network abort, duplicate 409). |

## 5. Backend routes not referenced by the web UI

The audit lists 37 backend routes with no direct web-client reference. These are **not defects**; they are consumed by other surfaces or are infrastructure endpoints:

- the Chrome extension / local companion (`/ai/chat/completions`, `/ai/*`),
- platform operations (`/version`, `/ready`, `/audit`, `/tasks/run`, `/subscriptions`, `/integrations`),
- endpoints the SPA reaches indirectly through the extension bridge, plus admin-only routes (`/jobs/bulk`).

`/api/v1/applications/{id}/submit` and `/api/v1/jobs/recent/me` do appear in the frontend; the static matcher normalizes template paths, and the first audit pass under-counted them before the scanner was corrected. The corrected run reports **64/64 matched, 0 missing**.

## 6. Data-shape spot checks

Performed against the live backend while authenticated; all shapes matched the TypeScript interfaces:

- `GET /jobs` → `{total, page, page_size, items[]}`
- `POST /jobs/search` → `Job[]`
- `POST /jobs/match/batch` → `{matches[], missing_job_ids[]}` where each match carries `job_id`, `match_percent`, `subscores`
- `GET /applications` → `{total, page, page_size, items[]}` with `job_title`, `job_company`, `status`, `reviewed`, `submission_date`
- `GET /analytics/dashboard` → aggregate object consumed by the dashboard charts (no `undefined` reads observed in the browser)
- `GET /users/me/preferences` → full preference object with defaults on first read

## 7. Residual integration risks

1. **Search performance at scale** — `/jobs/search` performs case-insensitive `ILIKE '%…%'` scans. At 50 rows this is <80 ms; at 100k+ rows it will need `pg_trgm` indexes or full-text search. Documented in `reports/PERFORMANCE_REPORT.md`.
2. **CSP `'unsafe-inline'` for scripts/styles** — required by the Next.js inline bootstrap; acceptable but noted in `reports/SECURITY_AUDIT.md`.
3. **Optional companion offline** — the SPA probes `127.0.0.1:11435`; when absent it logs a browser-level connection error by design and renders "offline". Classified as expected noise in the E2E gate.
