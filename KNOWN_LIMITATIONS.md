# KNOWN LIMITATIONS — JobPilot Pro

**Updated:** 2026-12-07 (IST) · **Branch:** `feature/production-hardening`

---

## P0 / Cloud Release Blockers

1. **Render Staging Backend Unreachable (`srv-dc9ea4rm8hqs7394h6gg`):**
   - Live probes to `https://jobpilot-pro-api-staging.onrender.com/api/v1/health`, `/api/v1/ready`, and `/api/v1/version` all timed out (`HTTP 000`, `curl exit 28`, `0` bytes received).
   - Because Render API keys, CLI, and dashboard access are unavailable in this execution environment, restoring the service, confirming environment variables (`SECRET_KEY`, `RESUME_ENCRYPTION_KEY`, `OAUTH_ENCRYPTION_KEY`, `DATABASE_URL`, `BACKEND_CORS_ORIGINS`), running `alembic upgrade head` (`e3f7a9c1b204`), and running live Vercel -> Render E2E requires dashboard operator action.

## P1 / Architectural & Operational Considerations

2. **Redis Not Running Locally (In-Process Fallback Active):**
   - Local tests exercise the in-process fixed-window rate limiter fallback and database-backed `revoked_tokens` + `User.token_version` revocation. Multi-worker cloud production deployments should provision `REDIS_URL` for shared distributed throttling and lock coordination.
3. **Ephemeral Container Filesystem for Encrypted Resumes (`ARTIFACTS_DIR`):**
   - `backend/Dockerfile` writes encrypted `.enc` resume blobs to `/app/data/artifacts`. On ephemeral containers (such as Render Free tier), restarts or redeploys wipe local disk unless a persistent volume is mounted or external object storage is configured.
4. **Vercel Preview SSO Protection (`job-auto-fill-frontend`):**
   - `job-auto-fill-frontend` has Vercel team SSO enabled (`all_except_custom_domains`), requiring authenticated team access when testing preview deployments directly. (`jobpilot-pro.vercel.app` is a separate unrelated app and remains untouched.)
5. **Chrome Extension Screening AI Acceptance Gate (`1 BLOCKED` in CDP Suite):**
   - In `apps/extension/tests/playwright-functional.mjs`, 19/20 Chrome CDP checks pass deterministically while check #18 (`Screening answer generation + insertion path`) remains `BLOCKED` without an active authenticated AI backend session (`JOBPILOT_AI_TEST_ENABLED=true` + valid session token in AI Settings).
6. **CPU-Only Local Ollama Cold-Start Latency:**
   - Local Ollama (`qwen3.5:0.8b` verified via `RUN_AI_LIVE=1` in `149.48s`) and larger models experience multi-minute cold starts on CPU-only hosts. Cloud backend containers also cannot directly reach a user's `127.0.0.1:11434` Ollama daemon without a local Companion bridge or cloud model provider.

## P2 / Scope & Coverage Boundaries

7. **ATS Portal Coverage & Extension Permissions:**
   - Chrome MV3 universal autofill and multi-step form detection are verified against synthetic DOM fixtures (`unit.mjs` `9/9`, `unit-universal-engine.mjs` `6/6`, `run-chrome-cdp.mjs` `19/20`) rather than live third-party vendor portals with anti-bot protections. `<all_urls>` host permission is required solely to detect arbitrary career pages; form submission always requires manual user action.
8. **Preserved Local Untracked Artifacts & Docker Compose:**
   - Pre-existing untracked helper files (`scripts/qa_*`, `scripts/route_diff.py`, `tmp/*`) remain preserved untouched outside Git. `infra/docker-compose.yml` was not rebuilt in this release cycle (focus was direct PostgreSQL 17, Vercel preview, and Render staging targets).

---

## 3.5.0 additions (2026-12-11)

7. **SSRF: DNS-rebinding window (Low).** Custom Base URLs are validated with
   literal-IP, IPv4-mapped-IPv6, numeric/hex/octal and DNS-resolution checks, but a
   hostile DNS server could return a different (private) address at connect time.
   Mitigations: the attacker must be an authenticated user configuring their own
   provider, redirects are not followed, probe endpoints are rate-limited, and
   response echo is bounded. A connect-time IP pin is the future hardening.
8. **Padded-base64 encryption keys.** `RESUME_ENCRYPTION_KEY` / `OAUTH_ENCRYPTION_KEY`
   use a `kid=key` format and split on the first `=`. A standard padded base64 key
   (ending in `=`) is rejected at startup with a clear `EncryptionConfigError`;
   use the documented unpadded base64/base64url form.
9. **AI usage content logging is opt-in.** Prompt/response text is stored only when
   `AI_LOG_CONTENT=true` (default false). If enabled, that table contains user
   content and must be protected like résumé data.
10. **Template fallback.** With `AI_FALLBACK_MODE=template` (default) a failed
    provider yields a clearly labelled deterministic draft (`provider: "template"`)
    rather than an error. Set `AI_FALLBACK_MODE=none` to turn failures into errors.
11. **Profile sub-records are add/delete, not edit-in-place.** The API exposes only
    `POST`/`DELETE` for work experience, education and certifications, so the UI
    offers delete + re-add. No fake update path was added.
12. **Scanned PDFs are not OCR'd.** Image-only résumés produce an empty extraction
    (never invented text). No paid OCR service is used.
13. **`mock_interview` is routable but not AI-backed.** The mock-interview page uses
    a deterministic rubric; its routing row currently has no effect.
14. **No live job-board aggregation or real-ATS verification.** Jobs come from the
    local registry/imports; the Chrome extension was verified against synthetic
    fixtures only, and no real ATS compatibility is claimed.
