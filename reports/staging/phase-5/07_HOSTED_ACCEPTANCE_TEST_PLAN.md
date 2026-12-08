# 07 — HOSTED ACCEPTANCE TEST PLAN

**Status: NOT EXECUTED.** No hosted environment exists yet. Every item below is a future gate; none is reported as passing.

Requirements: Google Chrome only, dummy accounts/data, **two complete consecutive hosted E2E runs**, evidence saved (results JSON, traces, screenshots, HTTP captures). Any item not performed is marked **NOT EXECUTED**, never PASS.

---

## 1. Backend

| # | Check | Expected | Status |
|---|---|---|---|
| B1 | `GET /api/v1/health` | 200, `app_status=ok` | NOT EXECUTED |
| B2 | `GET /api/v1/ready` | 200, `status=ready`, `schema=ok` | NOT EXECUTED |
| B3 | `GET /api/v1/version` | `version=3.1.1`, deployed commit if `GIT_COMMIT` set | NOT EXECUTED |
| B4 | Database connectivity | `database=ok` | NOT EXECUTED |
| B5 | Schema compatibility | `schema=ok`; `alembic_version=e3f7a9c1b204` | NOT EXECUTED |
| B6 | Stale/empty schema (isolated test DB) | `/ready` → 503 `schema_*` | NOT EXECUTED |
| B7 | Database unavailable (controlled, isolated) | `/ready` → 503 `database_unavailable`; `/health` 200 | NOT EXECUTED |
| B8 | Version consistency | 3.1.1 in payload and logs | NOT EXECUTED |

## 2. Frontend

| # | Check | Expected | Status |
|---|---|---|---|
| F1 | Correct frontend domain over HTTPS | valid certificate | NOT EXECUTED |
| F2 | Built bundle targets the staging API | `NEXT_PUBLIC_API_URL` = staging HTTPS origin | NOT EXECUTED |
| F3 | No localhost/development references | none in `.next/static` | NOT EXECUTED |
| F4 | Login/logout | works against staging API | NOT EXECUTED |
| F5 | Session persistence across refresh | stays authenticated | NOT EXECUTED |
| F6 | Expired session | `/login?reason=expired`, token cleared | NOT EXECUTED |
| F7 | Dashboard loading | analytics render | NOT EXECUTED |
| F8 | API connectivity/CORS | only the allowlisted origin accepted | NOT EXECUTED |
| F9 | Browser console | zero unexpected errors | NOT EXECUTED |
| F10 | Hydration | no hydration errors | NOT EXECUTED |

## 3. Application journey (two consecutive runs)

| # | Step | Status |
|---|---|---|
| A1 | Register a dummy account | NOT EXECUTED |
| A2 | Log in | NOT EXECUTED |
| A3 | Complete profile | NOT EXECUTED |
| A4 | Upload dummy résumé | NOT EXECUTED |
| A5 | Verify parsing metadata | NOT EXECUTED |
| A6 | Verify encrypted storage (`.enc`, no plaintext) | NOT EXECUTED |
| A7 | Restart backend | NOT EXECUTED |
| A8 | Retrieve résumé after restart | NOT EXECUTED |
| A9 | User-data isolation (user B → 404/empty) | NOT EXECUTED |
| A10 | Configure preferences | NOT EXECUTED |
| A11 | Job search | NOT EXECUTED |
| A12 | Job matching | NOT EXECUTED |
| A13 | Saved jobs create/list/duplicate-409 | NOT EXECUTED |
| A14 | Application record create (no submission) | NOT EXECUTED |
| A15 | Confirmation gate disabled before review/unticked | NOT EXECUTED |
| A16 | Unauthorized submission refused (409) | NOT EXECUTED |
| A17 | Authorized test workflow (record only, no real employer) | NOT EXECUTED |
| A18 | Status update | NOT EXECUTED |
| A19 | Analytics reflect data | NOT EXECUTED |
| A20 | Logout / re-login persistence | NOT EXECUTED |
| A21 | AI disabled-state behavior (honest unavailable) | NOT EXECUTED |

## 4. Chrome extension

| # | Check | Status |
|---|---|---|
| E1 | Google Chrome only | NOT EXECUTED (hosted) |
| E2 | Manifest V3, version 3.1.0 | NOT EXECUTED (hosted) |
| E3 | Loads and service worker starts | NOT EXECUTED (hosted) |
| E4 | Backend connectivity to staging | NOT EXECUTED |
| E5 | Authentication behavior | NOT EXECUTED |
| E6 | No secrets exposed | NOT EXECUTED |
| E7 | No real applications submitted | NOT EXECUTED |

Note: extension load/startup was verified locally via CDP; that is **not** a hosted result.

## 5. Security

| # | Check | Status |
|---|---|---|
| S1 | Authentication enforced (401 without token) | NOT EXECUTED |
| S2 | Cross-user isolation (404/empty) | NOT EXECUTED |
| S3 | Upload validation (type/magic/size) | NOT EXECUTED |
| S4 | 10 MB limit → 413 | NOT EXECUTED |
| S5 | CORS restricted to the staging origin | NOT EXECUTED |
| S6 | Rate limiting (429 after failures) | NOT EXECUTED |
| S7 | Security headers (CSP/HSTS/nosniff/frame-deny) | NOT EXECUTED |
| S8 | No secret leakage in responses/logs | NOT EXECUTED |
| S9 | HTTPS only, no mixed content | NOT EXECUTED |

## 6. Evidence requirements

For each of the two runs:

- `results.json` with per-check status and timestamps;
- Playwright trace and screenshots (failures mandatory; key steps recommended);
- raw HTTP captures for `/health`, `/ready`, `/version`;
- confirmation that the built bundle contains the staging host and no localhost;
- backend log excerpt showing no SQL echo, credentials or résumé content.

## 7. Pass criteria

Both runs: **all applicable items PASS, zero unexpected failures, zero critical skips**. Any skipped/blocked item (e.g. AI) is recorded as BLOCKED, never PASS. Failure of any B/F/A/S item blocks the staging verdict.

## 8. Not executed

No hosted endpoint was called beyond the read-only Render probes (which timed out). No test account, résumé or application was created on any hosted service.
