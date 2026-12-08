# 09 - CHROME EXTENSION E2E RESULTS

**Phase H.3.** Two consecutive complete runs with the real extension loaded in Google Chrome 158.

---

## 1. Test environment

| Item | Value |
|---|---|
| Browser | **Google Chrome 158.0.8127.108** (only supported target) |
| Driver | Playwright 1.65.1 over CDP, extension loaded via `Extensions.loadUnpacked` |
| Extension | MV3 **v3.1.0**, `apps/extension/dist` |
| Backend | JobPilot Pro **3.1.1**, `http://127.0.0.1:8000` |
| Frontend | `http://127.0.0.1:3000` (verified in web E2E) |
| Database | PostgreSQL 17 `jobpilot_e2e` |
| Fixtures | Local mock job posting + mock application form on `:8099` (records submits, never posts) |
| AI | Local Ollama available; extension AI-independent checks used deterministic matching |

## 2. Results

| Run | Total | Passed | Failed | Skipped | Duration | Exit |
|---|---:|---:|---:|---:|---|---:|
| 1 | 21 | **21** | 0 | 0 | ~65 s | **0** |
| 2 | 21 | **21** | 0 | 0 | ~34 s | **0** |

No check was skipped or mocked. Artifacts:
`tmp/extension-e2e/results-run-1.json`, `results-run-2.json`, `artifacts-{1,2}/` screenshots, logs `tmp/extension-e2e/run{1,2}.log`.

## 3. Checks executed (per run)

| Group | Check | Result |
|---|---|---|
| Account | backend account + résumé ready | PASS |
| Account | backend application record created | PASS |
| Load | extension loaded in Chrome | PASS |
| Auth | backend session credential saved (encrypted) | PASS |
| Sync | jobs + profile + applications synced from backend | PASS (jobs=54, profile=true, apps>=1) |
| Sync | application record visible via sync | PASS |
| Sync | synced profile visible in extension storage | PASS |
| Detection | mock job detected and stored | PASS |
| Detection | title/company/location extracted | PASS |
| Matching | explainable match (score + 12 factors + skills + reasons) | PASS |
| Autofill | completed with verified fields | PASS (6 verified) |
| Autofill | identity fields populated correctly | PASS |
| Autofill | LinkedIn / portfolio populated | PASS |
| Approval | sensitive/ambiguous fields withheld | PASS (`skipped: not-approved`) |
| Safety | no automatic submission | PASS (submit counter 0) |
| Approval | authorization denied without explicit approval | PASS |
| Safety | authorization does not submit the form | PASS |
| UI | popup renders | PASS |
| UI | no extension page errors | PASS |
| Recovery | extension reloads after full Chrome restart | PASS |
| Recovery | jobs/profile storage persists across restart | PASS |

## 4. Evidence highlights

- Detected job: `Senior Power BI Developer - Northwind Analytics Careers`, company `Northwind Analytics`, location `Noida, India (Hybrid)`.
- Explainable match: `score=50`, `category=low`, **12 factors**, 5 missing skills, 0 matching (synced profile carries identity, not skills - see limitations).
- Autofill: first name `Aarav`, last name `Sharma`, email = test account, phone `+91 98765 43210`, LinkedIn and portfolio URLs filled; work authorization and expected salary **not** filled.
- Submit counter remained **0** before and after the authorization message.
- After a full Chrome kill/relaunch with the same profile, the extension reloaded with the same ID and storage retained the detected job.

## 5. Defects found during E2E

| Finding | Action |
|---|---|
| Initial harness asserted `explain` (a function) survives JSON messaging | Harness defect; corrected to assert serializable explainable fields (factors/skills/reasons). No application change. |
| `Location` withheld as low-confidence mapping | Correct product behaviour (approval gate); harness updated to assert the withholding. No application change. |
| Extension auto-score falls back to neutral 50 when AI device/model unavailable | Documented fallback; deterministic `MATCH_SCORE` is fully explainable. |

## 6. Verdict

**PASS** - two consecutive runs, 21/21 each, zero skips, in real Chrome with the real unpacked extension, including backend authentication/sync, detection, explainable matching, approval-gated autofill, no automatic submission, and restart persistence.
