# E2E ROOT CAUSE REPORT — JobPilot Pro

**Browser:** Google Chrome `158.0.8127.108` (explicit executable path; Microsoft Edge was present on the host and was deliberately **not** used)
**Driver:** Playwright `1.65.1` (`chromium.launch({ executablePath: <Chrome> })`)
**Frontend under test:** production build (`next build` → `next start` on `127.0.0.1:3000`)
**Backend under test:** `uvicorn app.main:app` on `127.0.0.1:8000` against PostgreSQL 17.12 (`jobpilot_e2e`)
**Suite:** `scripts/e2e_release_gate.mjs` — 32 checks
**Final result:** **32 passed / 0 failed / 0 skipped** (exit code 0)

Artifacts: `tmp/e2e/<run-id>/` — `results.json`, `journey-trace.zip`, failure screenshots.

---

## 1. The decisive root cause: a stale PostgreSQL schema

Every earlier "Playwright failure" was a symptom. The actual cause was found before touching a single Playwright selector.

```
alembic_version in jobpilot_e2e : f4b8d2e6c910
alembic head in the repository  : e3f7a9c1b204
```

With the schema 3 revisions behind, the ORM's `User` mapping failed on every lookup:

```
sqlalchemy.exc.ProgrammingError: (psycopg2.errors.UndefinedColumn)
column users.token_version does not exist
```

Consequences, in order:

1. `POST /api/v1/auth/register` → **HTTP 500**.
2. `POST /api/v1/auth/login` → **HTTP 500**.
3. No session could be created, so every authenticated page redirected to `/login`.
4. Every later E2E step failed with a timeout against a login screen.

No assertion change could fix this, and none was made. The fix was to bring the database to head (`alembic upgrade head`). The database now has 39 public tables and `users.token_version`; the harness asserts the Alembic revision so this cannot silently regress.

## 2. Second root cause: the backend could not authenticate to PostgreSQL

`backend/.env` connected as role `jobpilot_e2e`, which **did not exist**; the actual test database is owned by `jobpilot_test`.

```
psycopg2.OperationalError: password authentication failed for user "jobpilot_e2e"
```

`/api/v1/health` correctly reported `database: unavailable`, `readiness: degraded`, and `/api/v1/ready` returned 503 — the application told the truth; the local configuration was wrong. The `.env` is git-ignored, so this was an environment defect, not a committed-code defect. The role was corrected and health now reports `database: ok`, `readiness: ready`.

## 3. Real application defects found *by* the E2E suite (all fixed)

These were only discoverable once the application could actually run end to end. Each is a product bug, not a test bug.

| ID | Symptom observed by the browser | Root cause | Fix | Regression check |
|---|---|---|---|---|
| D4 | `GET /api/v1/users/me/preferences` → **404** on the first visit to Settings for every new account (console error) | Endpoint raised 404 when no preferences row existed, forcing every client to special-case a normal state | Endpoint lazily provisions and persists the documented default preference set; second read returns the same row | E2E `D01_no_console_errors`; `test_users.py` + `test_postgres_integration.py` assert 200 and single-row idempotency |
| D5 | Expired session landed on `/login?next=/overview` instead of the session-expired screen | Bootstrap expiry cleared storage before any request, so the following 401 was treated as an anonymous visit and overwrote the `reason=expired` redirect | `markExpiredSession()` records that the tab had a session before storage is cleared | E2E `S04_expired_token_redirects` asserts `reason=expired` |
| D6 | `Failed to load resource: 404` on every page load | `icon.svg` existed but no icon metadata was declared, so browsers requested `/favicon.ico` | `icons: { icon: "/icon.svg" }` in `layout.tsx` | E2E `D01_no_console_errors` (zero errors) |
| — | `Record submission` was clickable without confirmation | UI gated only on `reviewed`; server correctly required `confirm=true` | Button additionally requires the explicit confirmation checkbox; server gate retained | E2E `J13` proves disabled before review *and* while unticked; `J14` proves the authorized path; `S07` proves it cannot be re-submitted |

## 4. Test-harness defects found and corrected (no gate was weakened)

The first two E2E runs exposed problems in the *suite itself*. They were fixed by making the selector or assertion more precise, never by relaxing a requirement.

| Check | Original failure | Why it was a harness defect | Correction |
|---|---|---|---|
| `J03` | "pipeline funnel section missing" | Read the DOM before the dashboard finished loading | Wait for the funnel heading with an explicit timeout |
| `J05` | `getByLabel(/^Summary$/)` timed out | The accessible-name lookup was unreliable for that wrapped `<textarea>` | Target the profile inputs by their stable placeholders/CSS |
| `J06` | "parsed sections missing skills" | Assertion scoped to the panel header, not the `<pre>` containing the JSON | Assert on the `<pre>` content |
| `J08` | Search "narrowed" to 25 results | Counted the pre-filter list before the request resolved | Wait for the "*n* matching records" notice and assert the rendered count equals the reported count and is `< 25` |
| `J11/J12` | strict-mode violation: two buttons match `/^Saved/i` | The per-job "Saved" button and the "Saved (n)" filter both matched | Use the exact numbered-filter name `/^Saved( only)? \(\d+\)$/` |
| `J13–J15`, `S07` | application card resolved to the wrong `<section>` | The interview-scheduling card's `<select>` contains every job title as an `<option>`, so `section:has-text(title)` matched it | Identify the application card **by the submission control it contains** (`applicationCard()` helper) |
| `J17/J19` | waited on a hidden `<option>` | `getByText(title)` matched the interview `<option>` | Wait on the card's heading (accessible role) instead |
| `S02/S05/S06` | `getByRole("alert")` strict-mode violation / empty text | Next.js route announcer also has `role="alert"` | Filter alerts by their expected message |
| `D01/D04` | console 404 + `ERR_CONNECTION_REFUSED`, aborted requests | One 404 was D6 (real); the rest are the optional local Ollama companion probe on `127.0.0.1:11435` (intentionally absent) and requests aborted by the test's own navigation | D6 fixed in the app; remaining entries are explicitly classified by `isExpectedNoise()` and counted (`D05`), never silently ignored |

## 5. Final check matrix

| Area | Checks | Result |
|---|---|---|
| Browser identity | Chrome-only enforcement | PASS |
| Journey | open → register → dashboard → profile → resume upload/parse/selection → preferences → search → match → save → saved view → track → gate → submission → status → analytics → refresh → logout → re-login | **19/19 PASS** |
| Responsive | 390×844 viewport, no horizontal overflow | PASS |
| Invalid input | wrong password shows the server's message | PASS |
| Unauthorized | `/applications` without a token redirects to `/login` | PASS |
| Expired auth | tampered/expired JWT → `/login?reason=expired` | PASS |
| Network failure | aborted job API surfaces an error banner, not a blank page | PASS |
| Duplicate application | second `Track` → "already exists" | PASS |
| Duplicate submission | submitted record cannot be re-submitted from the UI | PASS |
| Diagnostics | **0 unexpected** console errors (the only main-journey entry is the documented optional-companion `ERR_CONNECTION_REFUSED` on `127.0.0.1:11435`), 0 page errors, 0 5xx, 0 unexpected failed requests (navigations aborts classified) | **4/4 PASS** |

Raw diagnostic tally for transparency: 5 console entries across all three browser contexts — 1 optional-companion probe (main journey), 1 deliberate wrong-password **401** (`S02`), 2 deliberately aborted job requests (`S05`) and 1 deliberate duplicate-application **409** (`S06`). None originate from a normal user action on the main journey, and `D01`/`D04` assert specifically that the **unexpected** sets are empty.

**Nothing was mocked, skipped, or bypassed.** Live discovery against external job providers was intentionally *not* part of the gate (it depends on third-party uptime and is not required to prove the product journey); the registry already contained 50+ real ingested records.

## 6. Evidence

- `tmp/e2e/2026-12-08T07-59-46-022Z/results.json` — final run, 32/32 (committed revision `85d9c57`).
- `tmp/e2e/2026-12-08T07-59-46-022Z/journey-trace.zip` — Playwright trace.
- `tmp/e2e/2026-12-08T07-23-48-014Z/results.json` — first fully green run (same suite).
- `tmp/e2e/2026-12-08T07-59-46-022Z/responsive_390x844.png` — responsive screenshot.
- `tmp/logs/e2e_run1.log`, `e2e_run2.log`, `e2e_run3.log` — progression 15/31 → 24/32 → 32/32.
- `tmp/e2e/fatal.json` — absent (no fatal error occurred).
