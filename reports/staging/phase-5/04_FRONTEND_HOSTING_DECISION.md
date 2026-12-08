# 04 — FRONTEND HOSTING DECISION

**Status: BLOCKED — no authorized frontend host identified. Nothing was created or deployed.**

---

## 1. Verified facts

| Fact | Evidence |
|---|---|
| `https://jobpilot-pro.vercel.app/` | HTTP 200; title “JobPilot Pro — Intelligence-grade job search”; body references `safeintel` |
| Ownership | **ambiguous**; previously classified as an unrelated application belonging to `safeintel.net` |
| Vercel credentials/CLI | absent (`VERCEL_TOKEN` unset, `vercel` not installed) |
| Project enumeration | impossible without access |
| Frontend build contract | `NEXT_PUBLIC_API_URL` required at build; HTTPS only; no credentials/query/hash; no `/api/v1` suffix; build fails if localhost leaks |
| Auth transport | bearer token in `sessionStorage` (no cookies) → cross-origin API works with correct CORS; no SameSite/domain coupling |

**Decision:** `jobpilot-pro.vercel.app` is **not authorized** and must not be used.

## 2. Options

| Option | Requirements | Cost | Notes |
|---|---|---|---|
| **A. Vercel project you control** (recommended) | `VERCEL_TOKEN` or dashboard access; new project linked to the repo; `NEXT_PUBLIC_API_URL` set for **Production/Preview** builds | Hobby **$0** (or Pro) | Next.js-native; per-deployment rollback; easy HTTPS |
| B. Render Static Site / Web Service | Render access; separate frontend service; build `npm ci && npm run build`; static publish | Starter ~$7/mo (static sites free) | Same provider as API; must not reuse the API service |
| C. Cloudflare Pages | Cloudflare account; build command; `NEXT_PUBLIC_API_URL` env | Free tier | Static output; confirm the app’s routes work as a static export |
| D. Netlify | Netlify account | Free/paid | Similar to C |
| E. Self-hosted Node (`next start`) | A server you control + TLS | Varies | Most operational overhead |

**Recommendation:** Option A with a **new project under your account**. If Vercel access is unavailable, Option B (static) keeps hosting in one provider.

## 3. Required configuration

| Item | Value |
|---|---|
| `NEXT_PUBLIC_API_URL` | `https://<staging-api-host>` — HTTPS, no trailing path, no `/api/v1` |
| Build command | `npm ci && npm run build` (in `frontend/`) |
| Output | Next.js standard (`.next`) or static export if the chosen host requires it |
| Node | 22.x (matches CI) |
| HTTPS | required; no mixed content |
| CORS | backend `BACKEND_CORS_ORIGINS` must contain the **exact** frontend origin (`https://<frontend-host>`) |
| Localhost guard | build must not contain `127.0.0.1:8000` or `localhost:8000` |
| Auth | bearer token; frontend must call the API over HTTPS only |

## 4. Allowlisting

- `BACKEND_CORS_ORIGINS` — JSON array with the exact origin, no wildcard (deployed mode rejects wildcards).
- No cookies are used, so no third-party-cookie or SameSite work is required.
- API origin must not include a path; the frontend appends `/api/v1/...`.

## 5. Validation once a host is authorized

| Check | Status |
|---|---|
| HTTPS with valid certificate | NOT EXECUTED |
| Correct staging API base in the built bundle | NOT EXECUTED |
| No production API reference | NOT EXECUTED |
| No localhost/development reference | NOT EXECUTED |
| Login/logout against staging API | NOT EXECUTED |
| Session persistence and expiry (`reason=expired`) | NOT EXECUTED |
| Dashboard loads, no hydration errors | NOT EXECUTED |
| CORS accepted for the exact origin | NOT EXECUTED |
| No console errors | NOT EXECUTED |

## 6. Blockers

| Blocker | Needed |
|---|---|
| No project under owner control | Vercel/Cloudflare/Netlify access, or explicit confirmation of an owned domain/project |
| Ambiguous existing Vercel app | Do not use it; no access to disambiguate |
| No deployment approval | Explicit authorization per the approval checklist |

## 7. Not executed

No Vercel/Cloudflare/Netlify project was created, modified or deployed; no DNS or domain change was made.
