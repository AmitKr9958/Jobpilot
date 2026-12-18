# Security Audit — JobPilot Pro 5.0

**Date:** 2026-12-18 · **Branch:** `feature/links-and-mcp` · **Method:** code review, authenticated API tests, read-only DB/config inspection.
**Not performed:** automated dependency CVE scanning (no scanner installed; would need network) and third-party penetration testing. This report does not claim either.

---

## 1. Executive summary

| Severity | Count | Status |
|---|---|---|
| Critical | 0 | — |
| High | 0 | — |
| Medium | 2 | 1 fixed (submission default), 1 accepted (memory rate limiter) |
| Low | 3 | documented, accepted or scheduled |
| Informational | 4 | verified controls |

The submission-authorisation defect found in the previous audit is **structurally fixed**: automatic
submission now requires a persisted, user-set confirmation timestamp in addition to the boolean flag.
Legacy/restored rows fail closed.

## 2. Verified controls

| Control | Evidence |
|---|---|
| JWT algorithms restricted | HS256/384/512 allow-list in `core/security.py`; unsupported value raises at runtime |
| Token lifetime | `ACCESS_TOKEN_EXPIRE_MINUTES` default 30 |
| Password hashing | bcrypt via `passlib` |
| CORS | default origins are `http://localhost:3000` and `http://127.0.0.1:3000`; wildcard refused outside dev/test (`main.py`) |
| Local binding | uvicorn/backend and browser service bind `127.0.0.1`; no public listener |
| Resume at rest | AES-256-GCM, per-user AAD, `core/encryption.py` |
| Upload limits | 10 MB total, pdf/docx/txt only, DOCX entry/total caps (`resume_router.py`) |
| Rate limiting | Redis when reachable, bounded in-memory fallback; `/health` reports the actual backend |
| Admin surface | audit API is admin-only; verified HTTP 403 for a normal user |
| Secrets | `.env` git-ignored; only `.env.example` tracked; earlier bounded grep found no `sk-`/`AIza`/`ghp_` tokens |
| MCP boundary | stdio only; JWT read per request from a file; **no submit tool**; no public HTTP endpoint |
| Submission gate | worker requires `auto_submit` **and** `auto_submit_confirmed_at`; browser service independently requires `authorized:true` |
| Duplicate prevention | application dedupe by normalised URL + job status blockers |
| Audit trail | append-only `agent_attempts` / activity; admin-only read |
| Backups | `pg_dump` before migration, restore-verified into an isolated DB, then that DB dropped |

## 3. Findings

### Fixed in 5.0
**M1 — Automatic submission could be re-enabled by restoring a pre-4.0.1 backup.** The model default had
been `True`; the worker trusted the raw flag. Fixed by `auto_submit_confirmed_at` (migration
`h4d5e6f7a8b9`, no backfill) and a worker gate that fails closed. Regression tests cover new, legacy
and toggled rows.

### Accepted
**M2 — Rate limiting falls back to in-process memory when Redis is absent.** Correct for a single-user
local deployment; it would be insufficient for multi-worker hosting. `/health` reports the mode rather
than overstating protection. *Recommendation:* set `REDIS_URL` only if the backend is ever multi-worker.

**L1 — Extension requests `<all_urls>`.** Required to detect arbitrary career pages; the mitigation is
that submission requires explicit authorisation, sensitive fields are gated, and no remote code runs.
*Recommendation:* keep Chrome-only and review adapters before broadening.

### Open (documented)
**L2 — CAPTCHA heuristic can flag pages that embed invisible reCAPTCHA.** Conservative: it pauses for a
human rather than bypassing. Changing it risks the opposite failure, so it stays until a scoped test
proves otherwise.

**L3 — Irreversible actions are single-click.** "Automatic submission" toggle and assisted **Submit**
have no confirmation dialog. The backend is safe (consent marker, validation, no retry of uncertain
submissions) but the UI can be clicked by mistake. *Recommendation:* add a typed/confirm dialog — tracked
as P2 UX, not a security defect.

## 4. Threat review

| Threat | Assessment |
|---|---|
| IDOR on user data | Every user-scoped query filters by `user_id`; verified by existing isolation tests; assisted/agent endpoints use `_uid(current)` |
| JWT forgery | HS256 with a 32-char minimum secret; algorithm allow-list prevents `none`/confusion |
| Unauthorised submission | Two independent gates + confirmation marker; MCP has no submit tool |
| Credential leakage in logs | No token/password logging found in bounded review; AI content logging is opt-in |
| Malicious upload | Type allow-list, size caps, DOCX zip-bomb guards, AES-GCM at rest, no execution |
| SSRF via custom AI base URL | Existing hardening (literal-IP checks, no redirects, rate-limited probes); DNS-rebinding window documented as low |
| Supply chain | Not scanned this run; dependencies are pinned by the project's existing lock/requirements |

## 5. Reproduce

```powershell
cd backend
python -m pytest app/tests -q                     # 503 passed / 7 skipped
python -m pytest app/tests/test_agent_orchestrator.py -q   # submission gates
```

Manual checks used: `git ls-files` for tracked secrets, `.gitignore` review, `information_schema`
column/default inspection (read-only), and an authenticated 403 probe against `/api/v1/audit`.

## 6. Verdict

No critical or high-severity issue is known in the current tree. The product is safe to run locally
with the worker, provided the user reviews existing `auto_submit=true` rows (historical backups) before
restoring them. **This is a code-and-configuration audit, not a formal pen test.**
