# 07 — HOSTED END-TO-END RESULTS

**Status: NOT EXECUTED.**
No hosted frontend or backend exists in a deployable state, so no hosted browser run was possible. Local runs are **not** counted as hosted tests.

---

## 1. Prerequisites for a hosted run

| Prerequisite | Status |
|---|---|
| Backend deployed at an HTTPS staging URL | NOT MET (service times out; nothing deployed) |
| Staging PostgreSQL at migration head | NOT MET (no staging DB) |
| Frontend deployed at an authorized HTTPS URL with staging API base | NOT MET (no authorized project) |
| Persistent artifact disk | NOT MET |
| Test accounts on the staging database | NOT MET (no staging DB) |

Because every prerequisite is unmet, running the journey would be meaningless; no attempt was made and nothing is reported as passing.

## 2. Planned hosted journey (25 steps, two consecutive runs)

Run with `JOBPILOT_WEB_URL=<staging frontend>`, `JOBPILOT_API_URL=<staging backend>`, Google Chrome only, dummy accounts, no real employer submissions.

1. Open the staging frontend over HTTPS.
2. Register a dummy account.
3. Log in.
4. Complete the profile.
5. Upload a dummy résumé.
6. Verify parsing metadata.
7. Verify encrypted storage (`.enc`, no plaintext).
8. Restart the backend.
9. Verify résumé retrieval/decryption after restart.
10. Configure job preferences.
11. Search the registry.
12. Inspect match scores.
13. Save a job.
14. Verify the saved-jobs view.
15. Create an application record (no submission).
16. Verify the human-confirmation gate is disabled.
17. Attempt an unauthorized submission (expect refusal).
18. Complete an authorized test workflow (record only, no real employer).
19. Update the application status.
20. Verify analytics.
21. Log out.
22. Log in again.
23. Verify persistence.
24. Verify the expired-session redirect (`reason=expired`).
25. Simulate a database-unavailable condition in an isolated staging test setup and confirm `/api/v1/ready` returns 503.

Requirements: **two complete consecutive passing runs**, with screenshots/traces on failure. Step 25 must never be performed by breaking the shared staging DB for other tests; use a separate disposable database/instance.

## 3. What must be captured

- `results.json` per run, trace/screenshots for any failure.
- Browser console and failed-request lists (unexpected entries only).
- Response captures for `/api/v1/health`, `/api/v1/ready`, `/api/v1/version` from the staging host.
- Evidence that the static bundle contains the staging API host and no localhost references.

## 4. Local results — for context only, **not** hosted evidence

| Local check | Result |
|---|---|
| Expired-session probe | 20/20 |
| Authentication lifecycle | 10/10 |
| Full Chrome E2E | 32/32 in three consecutive runs |
| Backend / PostgreSQL / schema readiness | 153 passed, 12/12, 45+18, 8/8 |

These prove the application logic; they say nothing about Render, Neon, Vercel or network topology.

**Hosted E2E: NOT EXECUTED.**
