# Production Readiness Validation — JobPilot Pro 4.0

**Date:** 2026-12-18 · **Branch:** `feature/links-and-mcp` · **Baseline commit:** `47e7feb`
**Environment:** Windows 11, ~12 GB RAM, Intel HD 5500 (CPU inference), Chrome 159, Python 3.14.9,
Node 26, Ollama `qwen2.5:3b` local.
**Scope:** validation of the existing build. Non-destructive first; two verified defects fixed with
regression tests. No push, no licence change, no real application submitted, no paid service.

---

## Phase 1 — Baseline verification

| Item | Result |
|---|---|
| Branch / HEAD | `feature/links-and-mcp` / `47e7feb` |
| Working tree before audit | clean |
| Backend suite | **501 passed, 7 skipped** (after the fixes below; 500/7 before) |
| Frontend types / lint | `tsc --noEmit` clean · `eslint --max-warnings=0` clean |
| Frontend build | **30 pages**, 86 CSP hashes |
| Extension units | `unit.mjs` 9/9 · `unit-universal-engine.mjs` 6/6 · `unit-job-matching.mjs` 9/9 |
| Extension CDP (real Chrome) | **19 pass / 0 fail / 1 opt-in blocked / 20** |
| MCP handshake + tools | protocol `2025-06-18`, server `jobpilot-pro`, **15 tools** |
| SQLite integrity | `integrity_check=ok`, `foreign_key_check` = 0 violations, 54 tables, 0.96 MB |
| Backend startup | ~19.5 s cold (SQLite `create_all`, 54 tables) |
| Backend memory | **134.4 MB** RSS in the app process |
| Browser service startup | ~4.3 s |

The 7 skips are the pre-existing opt-in groups (PostgreSQL ×2, live AI ×5 unless `RUN_AI_LIVE=1`).

## Phase 2 — Live ATS form accuracy

Probe: public posting → normal page load → locate an Apply control → optional click → count visible
application controls. No login, no CAPTCHA bypass, no filling, no submission.

| Platform | Posting | Landed | Apply control | Visible fields after Apply | CAPTCHA | Login |
|---|---|---|---|---|---|---|
| **Greenhouse** | `job-boards.greenhouse.io/gitlab/jobs/8985068002` | application page (direct) | present | 28 inputs + 1 textarea | no | no |
| **Lever** | `jobs.lever.co/leverdemo/ad208490-…` (Lever demo tenant) | `/apply` after click | present | 52 inputs + 3 selects | no | no |
| **Ashby** | `jobs.ashbyhq.com/techtorch/dfe148dd-…` | `/application` | not needed | 10 visible inputs | no | no |
| **Workday** | `genpact.wd108.myworkdayjobs.com/…JR10038858-1` | generic shell | absent | 0 — JS shell did not hydrate within 45 s | n/a | n/a |

**Defect found and fixed (P1):** through the product's own path, the Ashby posting reported **0 fields**
while the same page had **10 visible inputs**. Root cause: the browser service analysed immediately
after `domcontentloaded`, before React committed the form. Fix in
[agent/browser-service.mjs](C:/Users/amitk/jobpilot-pro/agent/browser-service.mjs): wait for
`networkidle`, wait for a non-hidden control to attach (3 s cap), then settle 700 ms. After the fix the
product reports **10 fields** on the same page; `browser-service.test.mjs` still **42/42**.

**Accuracy measurement:** field *classification* accuracy against live forms was **not** measured —
that requires running the extension's classifier on each live form, which is a larger harness. What is
measured: fixture classification (unit 9/9), CDP autofill (19/20 with the AI test gated). Live ATS
breadth remains the weakest evidence area.

Workday stayed inconclusive: the page returned HTTP 200 with an empty title and no controls, which is
consistent with a JS-gated tenant rather than a failure of the product.

## Phase 3 — AI screening accuracy

`RUN_AI_LIVE=1 pytest app/tests/test_ai_live.py app/tests/test_agent_screening.py` → **71 passed**
(4m14s) against local Ollama.

Covered by that suite: 17-category question classification, employment dates, salary/notice/authorisation,
select options, character limits, hallucination rejection, invented-value rejection, contradictory
answers, and the live smoke path. Deterministic answers are used before any model call; unknown
personal facts are returned as questions for the user.

**Published fact check:** no paid provider is selected automatically — providers carry explicit
`paid: true` flags and the gateway has no fallback route.

**Latency warning:** a single cold `qwen2.5:3b` call for 2 tokens took **147.6 s** on this CPU-only
machine. Screening must stay asynchronous with a deterministic fallback; a synchronous LLM call in the
application path would be unusable.

## Phase 4 — Automation resilience

Drill: real backend + browser service, two queued postings, one application opened per state.

| Scenario | Observed |
|---|---|
| Open with browser service up | `paused_human`, 10 fields detected |
| Browser service killed mid-run | `HTTP 503`, backend stays healthy |
| Open after browser restart | `paused_human`, 51 fields detected |
| Duplicate queue of same links | `created=0, updated=2` |
| Emergency stop | accepted (`stop=true`) |
| Audit endpoint as non-admin | `HTTP 403` (admin-only, as designed) |

**Defect found and fixed (P0):** a fresh agent settings row defaulted to `auto_submit = True`
([backend/app/db/models/agent.py](C:/Users/amitk/jobpilot-pro/backend/app/db/models/agent.py)), and the
worker path calls `browser.submit(authorized=True)` when that flag is true. That contradicts the
product promise "Nothing is submitted automatically" and the brief's human-confirmed requirement.
Default changed to `False`; explicit opt-in is still available. A regression test now pins the default
(`test_new_agent_settings_default_to_manual_submit`), and the existing autonomous-submit test was
updated to opt in explicitly.

*Note for existing databases:* rows created before this change may still store `true`. They are user
settings and were **not** modified; review them before enabling the worker.

## Phase 5 — Security audit

| Area | Finding |
|---|---|
| JWT | HS256/384/512 only; algorithm allow-list enforced; expiry configured |
| Secret strength | `SECRET_KEY` minimum 32 chars; separate AES-256-GCM keys for resume/OAuth |
| CORS | explicit origins; wildcard refused outside dev/test; credentials only with explicit origins |
| Local binding | backend and browser service bind `127.0.0.1`; no public listener |
| Uploads | pdf/docx/txt only, 10 MB cap, DOCX entry/total caps, encrypted at rest |
| Secrets in git | `.env` ignored; only `.env.example` tracked; earlier token grep found none |
| MCP | queue tools require a JWT read per request from a token file; `parse_links` is offline; **no submit tool**; no public HTTP endpoint |
| Extension | MV3, Chrome-only; `<all_urls>` is required to detect arbitrary career pages — documented risk, no remote code, no eval |
| Logs | token/password logging not found in a bounded grep; content logging is opt-in (`AI_LOG_CONTENT`) |
| Audit trail | admin-only (403 for normal users), append-only attempts table |

**Residual risk:** `<all_urls>` + form writing on any site is powerful; the mitigation is that submit
requires explicit authorisation and sensitive fields are gated. This is inherent to the product, not a
new defect.

## Phase 6 — Performance (this machine)

| Metric | Value |
|---|---|
| Backend RSS | 134.4 MB |
| Backend cold start | ~19.5 s (SQLite `create_all`; repeated starts are faster once the DB exists) |
| Browser service start | ~4.3 s |
| Open + analyse (Ashby) | ~2.2 s before the settle fix; roughly +1 s after |
| Ollama cold latency | 147.6 s for 2 tokens (CPU-only) |
| Concurrent load | backend + headless Chromium + Ollama 3B fits comfortably in 12 GB |
| GPU | none used; `gemma4:12b` (8 GB) should not be loaded alongside Chrome |

Chrome memory could not be isolated: the user's own Chrome (35 processes, ~3.5 GB) was running during
the audit, so a clean figure for the automation context is not available.

## Phase 7 — Release recommendation

**Defects found:** 2 (1 P0, 1 P1), both fixed with regression evidence.
**Open findings:** 2 — CAPTCHA heuristic can flag pages that embed *invisible* reCAPTCHA as walls
(conservative, may pause unnecessarily); Workday JS-gated pages unverified.
**Production readiness score: 8/10.** Strong backend, clean security posture, honest gates, verified
recovery. Held back by live ATS breadth, unmeasured live classification accuracy, CAPTCHA false
positives, and the missing LICENSE decision.

**Recommended version:** `4.0.1` (patch) — safety-default correction + navigation settle fix; no schema
or API break.

**Rollback:** `git switch feature/links-and-mcp && git reset --hard 47e7feb` returns to the audited
baseline. Database: stop the backend, restore the SQLite file from `tmp/backup-drill/` or the Phase 5
backups, restart. The `auto_submit` default change is code-only; no data was migrated.

## Changed files in this validation

| File | Change |
|---|---|
| `agent/browser-service.mjs` | wait for hydration before analysis (P1 fix) |
| `backend/app/db/models/agent.py` | `auto_submit` default `True` → `False` (P0 fix) |
| `backend/app/tests/test_agent_orchestrator.py` | new default regression test; submit test opts in explicitly |

Evidence scripts used (temporary, under `backend/tmp/`): `validate_measure.py`, `ats_probe.mjs`,
`resilience.py`, plus the committed `scripts/ats_matrix.py` and `scripts/backup_drill.py`.
