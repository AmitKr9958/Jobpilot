# 04 — FRONTEND STAGING VALIDATION

**Status: BLOCKED — no legitimate frontend hosting target could be identified, and no deployment was performed.**

---

## 1. What was discovered

| Resource | Observation |
|---|---|
| `https://jobpilot-pro.vercel.app/` | HTTP **200**, title `JobPilot Pro — Intelligence-grade job search`, body references `safeintel` |
| Vercel credentials/CLI | **absent** (`VERCEL_TOKEN` unset, `vercel` not installed) |
| Project enumeration | impossible without token/CLI |

The page brands itself as JobPilot Pro while referencing `safeintel`. Prior investigation classified it as an unrelated application belonging to `safeintel.net`. With the available access this **cannot be disambiguated**, and the instructions forbid deploying to an unrelated project. It is therefore **not an authorized target**.

## 2. Build contract (verified locally)

`frontend/next.config.js` and the CI workflow enforce:

- `NEXT_PUBLIC_API_URL` is **required** for production builds (no localhost fallback);
- absolute **HTTPS** origin only (loopback HTTP only with `ALLOW_INSECURE_LOCAL_API=true`, which must not be set for staging);
- no credentials, query strings or hash in the URL; no `/api/v1` suffix;
- the build **fails** if `127.0.0.1:8000`/`localhost:8000` leaks into `.next/static`;
- the CI workflow builds with `https://jobpilot-pro-api-staging.onrender.com`.

A locally built 3.1.1 bundle exists and passed build/ESLint/TypeScript, but **a local build is not a hosted deployment**.

## 3. Required validation once a host is authorized

| Check | Status |
|---|---|
| HTTPS load with valid certificate | NOT EXECUTED |
| No production API reference | NOT EXECUTED |
| No localhost/development reference in the static bundle | NOT EXECUTED |
| Correct staging API base (`NEXT_PUBLIC_API_URL`) | NOT EXECUTED |
| Authentication against the staging API | NOT EXECUTED |
| CORS accepted for the exact staging origin | NOT EXECUTED |
| Session expiry redirect (`reason=expired`) | NOT EXECUTED |
| Refresh persistence / no hydration errors | NOT EXECUTED |
| Browser console clean | NOT EXECUTED |

## 4. To unblock

Choose one and provide access/authorization:

1. **A dedicated Vercel project owned by you** (new project, `NEXT_PUBLIC_API_URL` set at build time), with a `VERCEL_TOKEN` or dashboard access; **or**
2. A self-hosted/static host for the same Next.js build; **or**
3. Explicit confirmation that `jobpilot-pro.vercel.app` is owned by you and may be reused (not assumed).

Until then, frontend staging remains **BLOCKED** and no hosted end-to-end run is possible.
