# 12 — E2E AND REGRESSION RESULTS

**Phase 16.** Updated after the second implementation pass (recommendations, interview, assistant, provenance).

---

## 1. Final results

| Suite | Runs | Passed | Failed | Skipped | Exit |
|---|---:|---:|---:|---:|---:|
| Backend pytest | 1 | **157** | 0 | 5 | 0 |
| New competitive-pages E2E (Chrome) | 2 | **12, 12** | 0 | 0 | 0 |
| Full web E2E (Chrome) | 2 (final) | **32, 32** | 0 | 0 | 0 |
| Extension E2E (3.2.0 candidate) | 2 | **23, 23** | 0 | 0 | 0 |
| Frontend build / ESLint+tsc | 1 | pass | 0 | — | 0 |
| Live local AI suite (prior run, same code) | 1 | 3 | 0 | 0 | 0 |

Backend: 157 passed includes 4 new recommendation tests. Logs: `tmp/competitive2-backend-pytest.log`, `tmp/competitive-pages-run-{1,2}.log`, `tmp/competitive3-web-e2e-{1,2}.log`, `tmp/competitive-ext-e2e-{1..4}.log`, `tmp/competitive2-frontend-build2.log`, `tmp/competitive2-frontend-lint.log`.

## 2. Transient failure disclosed

During the first regression batch (run concurrently with the new-page suite), the web E2E had **one** failure: `S02_invalid_credentials` timed out waiting for the login alert. A manual wrong-password request immediately after returned the correct `401 {"detail":"Incorrect email or password"}`, and two isolated consecutive re-runs passed **32/32 each**. It is recorded as a transient/load-related flake, not hidden and not used to downgrade assertions.

## 3. New-page E2E checks (12 per run)

1. `/recommended` heading + ranked results or documented empty state.
2. Match evidence rendered (matched/missing skills or rationale).
3. Save action returns a confirmation.
4. Dashboard "Top matches for you" renders.
5. Interview page STAR checklist (≥4 items).
6. Interview target-role form present.
7. Assistant grounded quick prompt present.
8. Assistant chat input present.
9. Job provenance text ("First discovered YYYY-MM-DD") rendered on jobs list.
10. Navigation exposes Recommended / Interview prep / Career assistant.
11. No console errors.
12. No page errors.

## 4. Extension results (unchanged candidate 3.2.0)

Two consecutive 23/23 runs in Chrome 158: load, encrypted session, sync (jobs=54, profile, **skills=4**, **experience=1**, **education=1**, applications), detection, explainable match with matched skills > 0, approval-gated autofill, zero submissions, popup render, restart persistence.

## 5. Not executed

Real ATS pages, multi-step real forms, live job providers (external access blocked); AI-generated interview prep through the UI (CPU latency); alert digests and resume diff (not implemented).

## 6. Verdict

**PASS** on every locally executable suite, with the transient flake disclosed and two clean consecutive final web runs.
