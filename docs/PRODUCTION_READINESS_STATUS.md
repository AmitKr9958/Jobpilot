# Production Readiness â€” JobPilot Pro 5.0

**Updated:** 2026-12-18 Â· **Branch:** `feature/links-and-mcp` Â· **HEAD:** see `git log -1`
**Status:** local release candidate. **Not** validated for public hosting or multi-tenant use.
Detailed evidence: `RELEASE_CANDIDATE_5.0.md`, `SECURITY_AUDIT.md`, `PERFORMANCE_BENCHMARK.md`.

---

## 1. Current evidence

| Area | Result |
|---|---|
| Backend | **511 passed, 7 skipped** |
| Frontend | tsc + eslint clean; **32-page** build |
| Extension | units 9/9 Â· 6/6 Â· 9/9; Chrome CDP **19 pass / 0 fail / 1 opt-in blocked** |
| MCP | **24 tools**, stdio, JWT per request, no submit tool |
| ATS classification | **P 0.933 / R 0.933 / F1 0.933** (Lever 1.00, Greenhouse 0.90, Ashby 0.90) |
| AI screening | 67 contract assertions (71 with `RUN_AI_LIVE=1`); accuracy on unseen questions unmeasured |
| Database | head `h4d5e6f7a8b9`; pre-migration dump restore-verified into an isolated DB |
| Security | 0 critical / 0 high known in review; no dependency CVE scan |
| Performance | backend 135 MB, 5.3 s warm; frontend 88 MB; Ollama cold 147 s |

## 2. Submission safety

- Default is manual; automatic submission needs `auto_submit` **and** a user-set confirmation timestamp.
- Legacy/restored `true` rows fail closed (no backfill).
- Worker and browser service each enforce independently; MCP cannot submit.

## 3. Open limitations (carried, not hidden)

1. Admin UI and MCP credential UI are not implemented (no backing API for admin).
2. CAPTCHA heuristic can pause on invisible reCAPTCHA pages.
3. Single-click toggle/Submit lack a confirmation dialog.
4. Workday unverified; classification *meaning* and unseen-question AI accuracy are unmeasured.
5. No public-hosting hardening or multi-user concurrency testing.

## 4. History

- 4.0.0 baseline: 442 backend tests, 20 CDP checks, synthetic-ATS only.
- 4.0.1 audit: P0 auto-submit default fixed; P1 hydration fix.
- 5.0: consent marker, 24 MCP tools, measured ATS accuracy, skills/activity pages, benchmark + security
  + performance + RC reports.

## 5. Verdict

**Safe to use locally with the agent worker** after reviewing any pre-existing `auto_submit=true`
settings. **Not a production service** â€” no hosted deployment, no pen test, no CVE scan.

