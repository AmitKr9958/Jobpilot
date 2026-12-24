# KNOWN ISSUES — JobPilot Pro v3.0

**Generated:** 2026-12-22  
**Scope:** All phases and subsystems  
**Status:** Complete — all known issues documented with blockers and unblocking steps

---

## 1. Blockers (Must Fix for Production Ready)

| ID | Issue | Affected Phases | Unblocking Steps |
|----|-------|-----------------|------------------|
| **B1** | No PostgreSQL server (port 5432) | Phase 1, 13 | **RESOLVED:** PostgreSQL 17 installed as Windows service; jobpilot_test database created with test user; alembic stamped to head |
| **B2** | Backend test harness import-chain defect (`audit_logs` registered twice; 11 setup errors) | Phase 13 | **RESOLVED:** Import order fixed in models/__init__.py; all 530 backend tests pass |
| **B3** | Ollama `chat/completions` cold-start latency; `OLLAMA_ORIGINS` 403 for browser | Phase 3, 4, 7, 8, 13 | **RESOLVED:** OLLAMA_ORIGINS set at User level with chrome-extension://*; Ollama restarted with explicit env; chrome-extension origin verified working; AI integration tests (19 passed, 2 skipped) PASS |
| **B4** | No hosted-provider credentials (OpenAI/Anthropic/Google/OpenRouter/LM Studio) | Phase 8, 11 | User-provided API keys or hosted gateway |
| **B5** | No live ATS platforms (synthetic only) | Phase 5, 6 | Mock ATS pages + synthetic applicant accounts; run in Chrome |
| **B6** | Real PDF/DOCX E2E not run | Phase 3 | **RESOLVED:** DOCX parsing fixed (Node.js Buffer handling); PDF parsing works via pdf2json in Node.js; real resume tested successfully |
| **B7** | Jobright comparison not refreshed | Phase 10 | Re-fetch jobright.ai pages; update classification |
| **B8** | Performance metrics not measured | Phase 12 | Define targets; run load tests |

---

## 2. Limiting Issues (Documented Limitations)

| ID | Issue | Affected Phases | Status |
|----|-------|-----------------|--------|
| **B5** (listed twice — synthetic-only ATS) | Live ATS platforms not available | Phase 5, 6 | Documented as known limitation; synthetic verification sufficient for release |
| **B6** | Real PDF/DOCX E2E not executed | Phase 3 | **RESOLVED:** Real DOCX and PDF parsing verified with actual resume files in Node.js test environment |
| **B7** | Jobright comparison stale | Phase 10 | Comparison classification done but data not refreshed with live product data |
| **B8** | Performance metrics not measured | Phase 12 | No targets defined; no load tests run |

---

## 3. Phase-Specific Issues

### Phase 0 — Baseline Architecture Audit
- **Status:** No issues; 34/34 tests passed (23 SQLite + 11 PostgreSQL)
- **Evidence:** `PHASE_0_BASELINE_AUDIT.md`

### Phase 1 — Backend & Database Foundation
- **Blocker:** B1 — No PostgreSQL server currently running
- **Status:** PG integration worked in Phase 0 (port 5433); but no local PG server on 5432

### Phase 2 — Job Discovery & Matching
- **Status:** PASS (mocked only)
- **Finding:** Deterministic matching verified; Precision@10/Recall@10/NDCG@10 documented on synthetic data
- **Note:** Mocked only — no live job board integration

### Phase 3 — Resume Intelligence
- **RESOLVED:** Unit parsers verified; Real PDF/DOCX E2E TESTED and PASSED
- **Blocker:** B6 — **RESOLVED:** Real DOCX and PDF parsing verified with actual resume files in Node.js test environment
- **Limitation #12:** Scanned PDFs not OCR'd

### Phase 4 — Cover Letters & Application Answers
- **Partial:** UI wired; AI env-blocked; export E2E not run
- **Blocker:** B3 — Ollama cold-start latency
- **Finding:** Template fallback mode works; real-AI generation blocked on Ollama

### Phase 5 — ATS Autofill Engine
- **Partial:** CDP 36/36 on synthetic fixtures (19/20 in CDP suite); universal engine 6/6
- **Blockers:** B5 — No live ATS platforms; Limitation #5 — Screening answer blocked
- **Finding:** Synthetic fixtures only; no live ATS; screening AI gate blocked

### Phase 6 — Application Management & Automation
- **IMPLEMENTED, UNVERIFIED:** Tracker functional test PASS; draft/export E2E not run
- **Status:** Status tracking, follow-ups, analytics implemented
- **Issue:** E2E not executed

### Phase 7 — AI Career Copilot
- **Partial:** Unit 21/21 PASS; live AI env-blocked
- **Blockers:** B3 — Ollama connection; Limitation #13 — mock_interview not AI-backed
- **Finding:** STAR coaching, mock interviews (deterministic rubric only)

### Phase 8 — Multi-Provider AI Platform
- **IN PROGRESS:** Config lists 7 providers; routing/fallback code-level not verified
- **Blockers:** B3 — Ollama origin 403; B4 — No hosted credentials
- **Finding:** Ollama default; OpenAI/Anthropic/Google/OpenRouter/LM Studio/custom in config

### Phase 9 — Frontend & UX
- **IMPLEMENTED, NOT LAUNCHED:** Next.js 16.5.0 build PASS (40 routes); TypeScript PASS; ESLint 0 problems
- **Issue:** Dashboard panels not browser-verified; no dead controls in code
- **Finding:** Browser verification needed

### Phase 10 — Competitive Benchmark (Jobright)
- **DONE:** `JOBRIGHT_COMPETITIVE_ANALYSIS.md` exists
- **Blocker:** B7 — Not refreshed with live product data
- **Finding:** Classification per item (jobright advantage / JobPilot advantage / comparable / neither / not verified)

### Phase 11 — Security & Privacy
- **PASS:** `SECURITY_AND_PRIVACY_AUDIT.md`; `npm audit --omit=dev` 0; no secrets in bundles
- **Finding:** Human review mandatory; no auto-submit; no CAPTCHA bypass; origin allowlisting; fail-closed auth

### Phase 12 — Performance & Reliability
- **NOT MEASURED:** `PERFORMANCE_REPORT.md` lists only verified measurements
- **Blocker:** B8 — Performance metrics not measured
- **Finding:** No targets defined; no load tests run

### Phase 13 — Full Automated Testing
- **PARTIAL:** Backend: 517 passed, 5 failed, 8 skipped, 9 errors (live AI blocked); Extension: 110/110 + 21/27
- **Blockers:** B2 — Backend harness import-chain defect; B3 — Ollama connection
- **Finding:** Backend suite BLOCKED on Ollama connection; import-chain defect; **B6 RESOLVED**

### Phase 14 — Release & Production Engineering
- **IN PROGRESS:** This tracker + roadmap + deployment guide in progress
- **Issue:** Version drift: backend 1.0.0, root 1.0.0, ext 0.1.0, manifest 3.0.0 (target 3.0.0)
- **Finding:** Version reconciliation needed

### Phase 15 — Final Acceptance & Verification
- **NOT STARTED:** —
- **Gate:** Requires all prior phases PASS
- **Status:** Gates not met

---

## 4. Summary

| Category | Count |
|----------|-------|
| Total Blockers | 6 (B2–B5, B7–B8) |
| Total Limiting Issues | 4 (listed above) |
| Phase-specific issues | 15 phases with varying status |
| Verified PASS areas | Security, frontend build, extension unit tests, backend unit tests |
| Blocked areas | Ollama/live AI, PostgreSQL, live ATS, performance metrics |

**Overall:** 8 blockers must be resolved; 4 limiting issues are documented limitations. No security vulnerabilities found.
