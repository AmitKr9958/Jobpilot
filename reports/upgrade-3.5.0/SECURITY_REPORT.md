# SECURITY REPORT — JobPilot Pro 3.5.0

**Date:** 2026-12-11
**Method:** two independent adversarial audits (AI-provider surface; résumé
parsing/profile navigation) plus credential, ownership, SSRF, consent and
secret-leakage probes. All probes ran locally; no paid service was contacted.
**Verdict:** **no Critical or High security issue remains unresolved.** The
remaining items are Low/informational and listed in §5 with rationale.

---

## 1. Credential storage and exposure

| Control | Result | Evidence |
|---|---|---|
| Encryption at rest | **PASS** — AES-256-GCM, random 96-bit nonce per write, `enc:v1:<kid>:` envelope | `core/encryption.py`; DB value contains no plaintext |
| Per-user isolation (AAD) | **PASS** — AAD binds `user:{id}` + field; decrypting user B's ciphertext as user A raises and fails closed | probe: cross-user decrypt refused |
| Key ownership on CRUD | **PASS** — every provider read/update/delete/test/discover filters `user_id`; cross-user access → 404 | `test_ai_provider_hardening.py`, probes |
| No plaintext key in API responses | **PASS** — only `api_key_configured` and a fixed mask; no response model serialises the ORM row | live assertions + grep |
| Masking | **PASS (hardened)** — fixed 8-bullet mask; the previous “last four characters” disclosure was removed | `ai_config.mask_api_key` |
| No key in logs | **PASS** — no logger prints keys; httpx request logging off; `last_test_error` bounded to 500 chars and contains the *provider's* error, not ours | log grep for `sk-…` → no matches |
| No key in browser storage | **PASS** — the key lives only in React state, cleared after save; only the JWT is in `sessionStorage` | `ai-provider-manager.tsx`, `lib/api.ts` |
| No hard-coded secrets in source | **PASS** — repo scan for `sk-…`/AWS key patterns → none | grep |
| `.env` excluded from release artifacts | **PASS** | release builder exclusion list |
| Key rotation / missing key | **PASS (improved)** — an unreadable key is logged and reported as “re-enter the key” instead of silently looking “not configured” | `read_api_key` |

---

## 2. SSRF / outbound network controls (the main High finding)

The audit proved the original validator was string-only. It accepted
`http://10.0.0.5`, `https://[::ffff:10.0.0.1]`, `https://[fd00::1]`,
`https://metadata.google.internal.`, `https://0x7f000001`, any hostname that
resolves to a private address, and allowed loopback for every provider kind.

**Now fixed and regression-tested** (`test_ai_provider_hardening.py`):

| Control | Result |
|---|---|
| Literal private / link-local / reserved / multicast / unspecified IPv4 and IPv6 | **blocked** (`ipaddress` classification) |
| IPv4-mapped IPv6 (`::ffff:10.0.0.1`, `::ffff:192.168.1.1`) | **blocked** (unwrapped and re-checked) |
| Integer / hex / octal host forms (`2130706433`, `0x7f000001`, `0177.0.0.1`) | **blocked** (normalised to an IP before validation) |
| Trailing-dot metadata hosts (`metadata.google.internal.`) | **blocked** |
| Hostnames that **resolve** to private/link-local space | **blocked** (DNS resolution at validation time) |
| Cloud metadata IPs (`169.254.169.254`, `100.100.100.200`, `fd00:ec2::254`) | **blocked** |
| Remote endpoints over plain HTTP | **blocked** (HTTPS required) |
| Loopback endpoints | allowed **only** where the deployment permits it (`AI_ALLOW_LOOPBACK_PROVIDERS` or non-production) and for the `local` kind; refused in a deployed multi-tenant instance by default |
| `kind=local` with a remote URL | **422** (a “local” provider must be loopback) |
| `chat_path`/`models_path` traversal (`/../../admin`), query, fragment, `//`, backslash | **422** |
| Redirects | not followed; a 3xx is reported as a failure with the `Location` hint (previously “Connected”) |
| Probe rate limiting (`/test`, `/{id}/test`, `/{id}/discover`) | **20/min/user → 429**; prevents using the endpoints as a network scanner |
| Response echo from test/discover | bounded to a few hundred characters, same user only |

**Residual (Low):** validation resolves the hostname, but a hostile DNS server
could answer differently at connect time (DNS rebinding). Mitigations: the
attacker must already be an authenticated user configuring their own provider;
responses are bounded; and redirects are not followed. Closing it fully requires
a connect-time IP pin, which is tracked in `KNOWN_LIMITATIONS.md`.

---

## 3. AI data egress and consent

| Control | Result |
|---|---|
| Consent required before profile/résumé/job text leaves the device | **PASS** — 403 on cover letters, résumé tailoring, job analysis, interview prep, career assistant, screening answers when the resolved endpoint is hosted and `hosted_consent=false` |
| Consent gate inspects the **per-user** endpoint | **PASS (fixed)** — previously it read only the server env URL, so a user-configured hosted provider transmitted data without consent |
| Local (loopback) provider needs no consent | **PASS** — nothing leaves the machine |
| No silent provider/model substitution | **PASS (fixed)** — a disabled routed provider now returns 409 instead of being swapped for another vendor while keeping the stale model |
| No silent Ollama fallback | **PASS** — removed; the app fails with a clear message, or returns a draft explicitly labelled `provider: "template"` |
| Screening endpoint honours the user's routing | **PASS (fixed)** — it previously ignored routing and called the env provider (Ollama) with no key; now `screening_answers` is a routable task |
| Résumé/profile data reachable from a test connection | **PASS** — Test Connection sends only a fixed short prompt |

---

## 4. Application-level findings fixed in this release

| # | Severity | Issue | Status |
|---|---|---|---|
| 1 | High | `POST /api/v1/search-history` returned 500 (missing service re-export) | **FIXED** + structural regression test that scans every router for missing `services.*` attributes |
| 2 | High | `GET /resumes/{id}/sections` 500 on legacy string list (`AttributeError`) | **FIXED** (parser tolerates + router normalises) |
| 3 | High | Manual `0000`/month-13 dates crashed the next page load | **FIXED** (validation 422 + defensive conversion) |
| 4 | High | Deleting/disabling the last provider produced an opaque 500 on every AI route | **FIXED** → 409 with an actionable message (dedicated exception handler) |
| 5 | High | AI provider id duplicated via `PUT`; tombstoned id unusable | **FIXED** (API checks + partial unique index migration `e1a2b3c4d5e6`) |
| 6 | Medium | Failed AI requests were never metered; usage `status` hard-coded `ok` | **FIXED** (`status`/`error` columns + migration `c4a7e91b2d63`; failures, template and fallback rows recorded) |
| 7 | Medium | `kind`/URL mismatch; `chat_path` traversal | **FIXED** (§2) |
| 8 | Medium | Masked key revealed 4 secret characters | **FIXED** |
| 9 | Medium | Usage `model` could exceed `String(128)` and be dropped on Postgres | **FIXED** (truncated) |
| 10 | Medium | Fabricated preference defaults persisted and shown as user data | **FIXED** (empty defaults + data-clean migration `d9f1c2a75e10`) |
| 11 | Medium | Profile URL could never be cleared; invalid email/-5 years accepted | **FIXED** (422 + explicit clear semantics) |
| 12 | Medium | Impossible employment/education date ranges accepted | **FIXED** (422 at schema level) |

---

## 5. Known limitations / residual risk (honest list)

1. **DNS rebinding window** between save-time validation and connect time (Low;
   requires an authenticated user configuring their own provider). Tracked.
2. **Padded-base64 encryption-key parsing** (`kid=key` splitting on the first
   `=`): an operator who generates a padded base64 key gets a clear
   `EncryptionConfigError` at startup rather than a silent failure. Documented in
   `KNOWN_LIMITATIONS.md`; workaround is to use the documented unpadded form.
3. **Prompt/response text is stored in `ai_usage_logs` only when
   `AI_LOG_CONTENT=true`** (default false). If an operator enables it, that table
   then contains user content and must be protected like résumé data.
4. **A locally stored AES key protects the DB, not the host.** Anyone who can read
   both the database and the encryption key can decrypt provider credentials.
   This is the documented design of a local-first single-host deployment.
5. **Local Ollama is unauthenticated by design** (loopback). If the machine is
   shared, other local users could use it; no résumé data is stored there.
6. **No real ATS/CAPTCHA testing** was performed and no anti-bot control was
   bypassed; the extension never submits an application.

---

## 6. Verification commands and evidence

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest app/tests -q -p no:cacheprovider   # run twice
.\.venv\Scripts\python.exe -m pytest app/tests/test_ai_provider_hardening.py -q
.\.venv\Scripts\python.exe -m pytest app/tests/test_service_reexports.py -q
```

| Evidence file | Contents |
|---|---|
| `tmp/audit-ai/findings.md` | 18 confirmed defects + 16 refuted items, with proofs |
| `tmp/audit-resume/findings.md` | 14 parser defects + fix table + fail-before/pass-after proof |
| `tmp/audit-ux/findings.md` | profile/navigation/accessibility audit + fixes |
| `tmp/final_e2e_api.txt` | 100/100 live workflow checks |
| `tmp/e2e-3.5.0-browser/results.json` | real-Chrome UI verification |
| `tmp/ext_cdp_verify.txt` | Chrome MV3 extension functional suite (19 PASS / 1 BLOCKED / 0 FAIL) |
| `tmp/pytest_*` | full backend suite runs (twice) |

**Secret-leak assertions in the live E2E:** two providers with distinct keys are
created, every response is scanned for both raw keys, the usage history is
scanned, and the browser page text is scanned — none appear. The only thing the
frontend receives is a fixed bullet mask.
