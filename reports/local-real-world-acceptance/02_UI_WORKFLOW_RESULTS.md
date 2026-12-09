# 02 — UI WORKFLOW RESULTS (real Chrome, real backend)

Harness: Playwright + Google Chrome 158 against `http://127.0.0.1:3000`; evidence `tmp/acceptance-3.4.0/evidence.json`, screenshots `resume.png`, `jobs.png`, `overview.png`, `recommended.png`.

| Workflow | Result | Evidence |
|---|---|---|
| Registration (UI) | **PASS** | landed on `/overview`, token stored |
| Login/session | PASS | web E2E 32/32 twice (auth, logout, expiry) |
| Resume upload + parse (UI) | **PASS** | "Parsed" notice; 5 sections extracted (summary, skills, experience, education, certifications) |
| Profile management | PASS | profile PUT + skills persisted |
| Job discovery/search | **PASS** | 50 registry jobs; keyword search and filters |
| Match score | **PASS** | deterministic score 35.5, 15 subscores |
| Save job | **PASS** | HTTP 201 |
| Application tracking | PASS (verified in web E2E J12–J15); acceptance harness sent an invalid status enum (harness defect, fixed) | create/review/submit gate/status |
| Recommendations / dashboard | PASS | `/recommended` + dashboard preview rendered; screenshots |
| Mock interview | **PASS** | start → answer → complete, score 69.1 |
| Job alerts | PASS | digest idempotency verified (first=1, second=0) |
| Console errors | none unexpected (only expected offline-Ollama probe noise) | evidence.json |

## Harness defects (not product defects)

1. Sections were read from `body.items`; the real shape is `body.sections`. Fixed in both acceptance scripts.
2. Application creation used `status: "saved"`; the API enum is `"Saved"`. Fixed.
3. Pre-parse timing: sections polled until available.
