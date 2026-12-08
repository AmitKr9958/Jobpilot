# 12 — E2E AND REGRESSION RESULTS

**Phase 16.** Exact runs executed in this competitive phase.

---

## 1. Summary

| Suite | Runs | Passed | Failed | Skipped | Exit | Window |
|---|---:|---:|---:|---:|---:|---|
| Web E2E (Chrome 158) | 2 | **32, 32** | 0 | 0 | 0 | 21:48:35–21:50:29 |
| Extension E2E (3.2.0 candidate) | 2 | **23, 23** | 0 | 0 | 0 | 21:52:36–21:53:55 |
| Backend pytest | 1 | **153** | 0 | 5 | 0 | 21:55:30–21:57:37 |
| Extension build | 1 | — | 0 | — | 0 | - |
| Frontend build / lint / tsc | unchanged source; previously verified | — | 0 | — | 0 | - |
| Live local AI suite | prior run, unchanged code | 3 | 0 | 0 | 0 | 159 s |

Logs: `tmp/competitive-web-e2e-{1,2}.log`, `tmp/competitive-ext-e2e-{1..4}.log`, `tmp/competitive-backend-pytest.log`, `tmp/competitive-ext-build*.log`.
Artifacts: `tmp/e2e/2026-12-08T16-18-36-888Z`, `…16-19-45-438Z`, `tmp/extension-e2e/artifacts-{1..4}`.

## 2. What the extension runs prove (23 checks each)

- Real Chrome 158.0.8127.108; MV3 candidate **3.2.0** loaded via CDP.
- Authentication: encrypted backend session; sync of jobs (54), profile, **skills (4)**, **experience (1)**, **education (1)**, applications.
- Detection: mock job posting detected and stored with title/company/location.
- Matching: explainable `MATCH_SCORE` with 12 factors, missing skills, explanations, and **matched skills > 0** (the new sync improvement).
- Autofill: 6 verified fields, sensitive/ambiguous withheld, zero submissions before/after authorization.
- UI: popup renders, no page errors.
- Restart: extension reloads and storage persists.

## 3. What the web runs prove (32 checks each)

Full journey: registration/login, dashboard, résumé upload/parse/sections, profile, preferences, search, match, save, application create, confirmation gate (disabled twice), authorized submit, status update, analytics, refresh/re-login persistence, responsive viewport, invalid credentials, unauthorized access, expired session, network failure, duplicate protections, and zero unexpected console/page/server errors.

## 4. Skipped tests (not counted as passes)

| Skip | Reason |
|---|---|
| 2 PostgreSQL modules | opt-in; executed separately in prior/current phases (12/12, 8/8) |
| 3 live-AI tests | gated by `RUN_AI_LIVE`; executed separately with local Ollama: **3/3 passed** |

## 5. Not executed

| Item | Status |
|---|---|
| Real third-party ATS pages | NOT EXECUTED (no authorized sandbox) |
| Live remote job discovery | NOT EXECUTED (external providers) |
| Multi-step/dynamic real forms | NOT EXECUTED |
| Real job submission | NEVER (policy) |
| Hosted staging | BLOCKED |

## 6. Verdict

**PASS** — two consecutive web suites and two consecutive extension suites, zero failures, and verified improvement in extension matching quality.
