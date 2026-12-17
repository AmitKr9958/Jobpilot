# JobPilot Pro 4.0 — Security Report

**Date:** 2026-12-16 · **Scope:** the autonomous application agent (browser
automation, Google Sheets OAuth, credentials, submissions, prompt injection,
webpage trust boundary) on top of the 3.5.0 security baseline.
**Verdict:** no new **Critical/High** issue found in the implemented scope. The
items below marked PARTIAL/BLOCKED are honest limitations, not hidden failures.

---

## 1. Credentials and secrets

| Control | Result |
|---|---|
| Google OAuth tokens | **PASS** — stored via the existing AES-256-GCM `user_integrations` envelope (platform `google_sheets`); never returned by the API, never logged, never in git |
| AI provider keys | **PASS** — unchanged 3.5.0 per-user encrypted store; the agent reads them through the routing layer only |
| Password requests | **PASS** — JobPilot never asks for a Google or employer password |
| Signed OAuth state | **PASS** — HMAC-signed state with user id + nonce + TTL; tampered/expired state rejected (tests) |
| Masking | **PASS** — fixed bullet mask; no key suffix |
| Logs | **PASS** — no token/secret logging; browser errors are bounded to 300–500 chars |
| Release artifacts | **PASS** — `.env`, databases, `tmp/`, evidence and logs excluded from the source ZIP |

## 2. Browser trust boundary (untrusted web pages)

| Control | Result |
|---|---|
| URL schemes | **PASS** — only `http`/`https`; `file:`, `data:`, `javascript:` refused |
| Page-provided instructions | **PASS** — the service only reads DOM/form data; it never executes page text as instructions or code beyond the page's own normal JS |
| Credentials in pages | **PASS** — the agent never types passwords, bypasses logins or completes MFA; login walls are reported and the job stops |
| CAPTCHA / anti-bot | **PASS (policy)** — detected and never solved or bypassed |
| File upload | **PASS** — only files under the repo/tmp roots; the résumé is decrypted to a private temp file and deleted after the session |
| Session isolation | **PASS** — one BrowserContext per session; no shared cookies; 3-session cap; idle cleanup |
| Evidence | **PASS** — screenshots/JSON written locally under `tmp/agent-browser/evidence/` |
| Prompt injection | **PARTIAL** — webpage text (labels/questions) is included as data in the screening prompt. Mitigations: deterministic-first answers from approved facts; the model has no tools; every AI draft is validated against approved facts and invented years/amounts/claims are rejected; final submission still requires local validation. A hostile page can at worst cause a `needs_input` stop, not an unauthorized submission. |

## 3. Submission safety

| Control | Result |
|---|---|
| Explicit authorization | **PASS** — the browser service refuses `/submit` unless the worker sends `authorized: true`; `/click` refuses submit-like controls |
| Validation before submit | **PASS** — required fields, consequential categories (salary, notice, work authorization, certifications, legal declarations), duplicates, daily limit, pause/emergency |
| Legal declarations | **PASS** — only an explicitly user-approved answer is accepted; otherwise the job stops |
| Confirmation | **PASS** — `submitted` means the click occurred; `unconfirmed` when no independent evidence; **no blind retry** of a possible submission |
| Duplicate prevention | **PASS** — canonical URL at queue and application level; exactly one submission in controlled tests |
| Emergency stop | **PASS** — checked before every submission; verified via API and dashboard |
| Real employer submission | **NOT TESTED** — no real application was submitted in this release |

## 4. Remediation of 3.5.0 findings still relevant

The 3.5.0 fixes remain in force and are regression-tested: DNS/IPv6/numeric SSRF
validation for custom AI providers, consent judged against the resolved endpoint,
fixed credential mask, provider-id uniqueness, AI failure metering, 409s instead of
opaque 500s, search-history 500 fix, and the résumé-parser crash fixes.

## 5. Residual risks (explicit)

1. **Local browser service has no authentication.** It binds `127.0.0.1:8791`; any
   process running as the same user on this machine can drive it. Acceptable for a
   single-user local desktop; do not expose the port or share the machine with
   untrusted users. Recommended hardening (not implemented): a per-run bearer token
   in a file only the worker reads.
2. **Ollama has no authentication by default** (loopback). Same shared-machine
   caveat.
3. **AES keys protect the database, not the host.** Anyone who can read both the DB
   and `backend/.env` can decrypt stored credentials.
4. **Google OAuth real-account flow not exercised** (no user credentials). The flow
   is implemented and mock-tested; a bad client/redirect configuration fails closed
   with a clear error.
5. **Prompt-injection resistance is defence-in-depth, not absolute.** See §2.
6. **Windows Task Scheduler install requires elevation.** The Startup-folder
   fallback is used otherwise; no privilege escalation is attempted.

## 6. Privacy

- Résumé/profile data is sent to a hosted AI provider **only** if the user
  configured one and consented (3.5.0 gate, still enforced).
- The agent's local mode (deterministic + local Ollama) keeps job/application data
  on the machine; only the job URL and the employer's site see the application.
- Google Sheets contains the queue and statuses the user chooses to put there.
- Evidence files and logs stay in `backend/tmp/` (git-ignored).
