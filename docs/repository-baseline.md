# Repository Baseline Report
**Date:** 2026-12-21
**Session:** Phase L Implementation

## 1. Repository Audit
- **Primary Path:** `D:\jobpilot-pro`
- **Current Branch:** `feature/links-and-mcp`
- **Git User:** Amit Kumar
- **Git Status:** 2 commits ahead of origin. Modified files in `apps/extension`, `backend`, and root.

## 2. Existing Functionality
- **Chrome Extension:** MV3 architecture. Build process exists via `npm run build` in `apps/extension`.
- **ATS Detection:** Supports Greenhouse, Lever, Workday, Ashby, SmartRecruiters, iCIMS, Taleo, BambooHR, Workable, Jobvite, Custom.
- **Resume Parsing:** Logic in `apps/extension/src/lib/resume-parser.ts` and `backend/app/services/resume.py`. Uses regex and section splitting.
- **AI Integration:** Configured for Ollama (local) as primary provider.

## 3. Baseline Test Results
- **Integration Tests:** 47/47 passed (Playwright)
- **E2E Multi-ATS Tests:** 46/46 passed
- **Total Form Fields Tested:** 748 fields
- **ATS Fictional Companies:** 39 identified in `fixtures/fictional_companies/`.

## 4. Resource Identification
- **Original Resume (Dataset B):** `C:\Users\amitk\OneDrive\Desktop\Resume\Amit_Kumar_Team Lead.docx`
- **Synthetic E2E Resume (Dataset A):** `apps/extension/tests/fixtures/resume.txt`
- **ATS Fixtures:** `apps/extension/tests/fixtures/fictional_companies/`

## 5. Identified Gaps
- Candidate name extraction confuses job titles (e.g., "Analytics Engineer") for names.
- All-caps names (e.g., "AMIT KUMAR") require better pattern matching.
- Compact single-line employment/education entries are not reliably parsed.
- Missing field-level provenance and confidence metadata.
- Dataset A/B separation is not strictly enforced in the parser code.

## 6. Original Resume Integrity
- **Source:** `C:\Users\amitk\OneDrive\Desktop\Resume\Amit_Kumar_Team Lead.docx`
- **Initial SHA-256:** [TO BE CALCULATED]
- **Status:** Read-only access established.
