# 04 — FULL-STACK CONNECTIVITY EVIDENCE

| Layer | Evidence |
|---|---|
| PostgreSQL 17.12 | service listening 5432; `/api/v1/health` -> `database=ok`; `/ready` -> ready |
| Backend | `3.4.0`, schema ok, readiness ready, `GET /api/v1/health` 200 |
| Frontend | `GET http://127.0.0.1:3000/login` 200, title "JobPilot Pro" |
| Chrome | extension installed, popup rendered v3.4.0, service worker alive |
| Extension → backend | health 200 from extension context; full sync (54 jobs, profile, skills, experience, education, applications) in E2E |
| Web → backend | registration/login/profile/resume/jobs/applications/analytics exercised by web E2E |
| Migration head | `f5c2e8a91d03` applied locally; readiness `schema=ok` |

The web E2E suite (32 checks) and extension E2E (23 checks) run twice consecutively — see `07`.
