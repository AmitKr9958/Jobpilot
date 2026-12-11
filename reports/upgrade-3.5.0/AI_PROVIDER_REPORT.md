# AI PROVIDER REPORT — JobPilot Pro 3.5.0

**Date:** 2026-12-11
**Scope:** universal multi-provider AI configuration, independent credentials,
per-task model routing, usage attribution, credential security.
**Status vocabulary:** PASS (implemented and exercised), PARTIAL (usable with a
stated limitation), FAIL (attempted, not working), NOT TESTED.

> **Zero-cost statement.** Every test in this report used a **local mock
> OpenAI-compatible provider** on `127.0.0.1`. No paid API, credit, subscription
> or external AI call was made. Real external providers (OpenAI, DeepSeek,
> OpenRouter, Gemini, Anthropic) are *configurable* by the user but were **not
> contacted** during this work.

---

## 1. What changed from 3.4.0

| Before (3.4.0) | After (3.5.0) |
|---|---|
| One server-wide provider from env vars (`AI_PROVIDER`, `AI_BASE_URL`, `AI_API_KEY`, `AI_MODEL`), read-only `GET /ai/providers` | Per-user provider table, full CRUD, encrypted keys, enable/disable/default, model discovery, task routing |
| "Only Ollama visible" — no UI to add a provider | AI Settings page: provider template, custom base URL, API key, model (manual + discovered), test, save, edit, delete, default, enable |
| One API key for whatever the server was configured with | Unlimited independent providers, each with its own key/model/endpoint |
| One model for every task | 8 routable tasks, each with its own provider+model and optional explicit fallback |
| Usage log hard-coded `provider=settings.AI_PROVIDER` | Usage rows record the provider/model that actually served each request, plus status/error |

Backwards compatibility: the env-provider path and the `/api/v1/ai/*` proxy are
unchanged and still work; no existing route was removed.

---

## 2. Provider support

`GET /api/v1/ai/config/catalog` exposes templates (no secrets, no user data):

| Template | Kind | Default base URL | Key required | Wire protocol |
|---|---|---|---|---|
| Ollama (local) | `local` | `http://127.0.0.1:11434/v1` | no | Ollama native `/api/chat`, discovery `/api/tags` |
| OpenAI | `openai` | `https://api.openai.com/v1` | yes | OpenAI chat completions |
| DeepSeek | `openai` | `https://api.deepseek.com/v1` | yes | OpenAI-compatible |
| OpenRouter | `openai` | `https://openrouter.ai/api/v1` | yes | OpenAI-compatible |
| Google Gemini | `gemini` | `https://generativelanguage.googleapis.com/v1beta/openai` | yes | Gemini OpenAI-compat layer |
| Anthropic Claude | `anthropic` | `https://api.anthropic.com/v1` | yes | `x-api-key` + `anthropic-version`, `/messages` shape translated |
| Groq | `openai` | `https://api.groq.com/openai/v1` | yes | OpenAI-compatible |
| Custom OpenAI-compatible | `openai` | *(user-supplied)* | yes | `chat_path` configurable |

Templates are starting points only: **name, base URL, chat path, models path and
model id are all user-editable**, so any OpenAI-compatible or Anthropic-compatible
gateway (vLLM, LM Studio, LiteLLM, Together, Fireworks, …) can be configured.

**Tested:** the mock provider exercised the `openai` kind end to end.
**NOT TESTED:** live calls to the paid/real providers — deliberately, to respect
the zero-cost constraint. Their adapters are implemented and unit-covered
(wire-shape tests in `test_ai_router`/`test_ai_routing_used`).

---

## 3. AI Settings interface (15 required capabilities)

| # | Capability | Where | Status |
|---|---|---|---|
| 1 | Provider selection (template) | `ai-provider-manager.tsx` template select | PASS |
| 2 | Provider name | same | PASS |
| 3 | API key input (password field, cleared after save) | same | PASS |
| 4 | Custom Base URL | same | PASS |
| 5 | Model selection (dropdown from discovery) | same | PASS |
| 6 | Manual model ID entry | same | PASS |
| 7 | Model discovery where supported | `POST /ai/config/{id}/discover` | PASS |
| 8 | Test Connection (before saving, and saved) | `POST /ai/config/test`, `/{id}/test` | PASS — returns real provider reply / honest error |
| 9 | Save Configuration | `POST/PUT /ai/config` | PASS |
| 10 | Edit and Delete provider | `PUT`, `DELETE` (soft delete + tombstone) | PASS |
| 11 | Default provider/model selection | `POST /{id}/default` | PASS |
| 12 | Enable/disable provider | `PUT {enabled}` | PASS |
| 13 | Per-task model routing | `PUT /ai/config/routing/rules` | PASS |
| 14 | Usage and request history | `GET /ai/config/usage` | PASS — provider, model, status (ok/fallback/template/error), tokens, latency |
| 15 | Connection status and meaningful errors | `last_test_status`, `last_test_error`, HTTP 409/422/429/503 messages | PASS |

---

## 4. Multiple independent API keys

Verified in `scripts/e2e_3_5_0_workflows.py` (live server) and
`test_ai_provider_hardening.py` (unit/API):

- Provider A (`sk-mock-a-secret-111`, model `mock-model-a`) and provider B
  (`sk-mock-b-secret-222`, model `mock-model-b`) coexist for one user.
- Each request carries the **owning provider's** key: the mock recorded
  `Authorization: Bearer sk-mock-a-secret-111` for resume tailoring and
  `Bearer sk-mock-b-secret-222` for cover letters — in the same session.
- Keys are stored per user and per provider (AES-256-GCM, per-user AAD). A key is
  never valid for another provider by construction; nothing assumes a shared key.
- `null` on update keeps the stored key; `""` clears it.

---

## 5. Per-task routing

Routable tasks (`TASK_IDS`): `job_analysis`, `job_matching`, `resume_tailoring`,
`cover_letter`, `interview_prep`, `mock_interview`, `career_assistant`,
`screening_answers`.

| Requirement | Result | Evidence |
|---|---|---|
| User selects provider+model per task | PASS | routing rules API + UI |
| Global default model configurable | PASS | `is_default` on a provider; unassigned tasks use it |
| Optional fallback provider/model | PASS | fallback columns on the rule only |
| Fallback **only** when explicitly enabled | PASS | E2E A2: without a fallback the app returns a clearly labelled `template` result or a 503 — never another provider; unit test `test_no_silent_ollama_fallback_without_explicit_fallback` |
| Selected model genuinely used | PASS | mock captured the exact model id and key for tailoring (A) and cover letters (B) |
| Track who served each request | PASS | `/usage` shows provider + model + status; resume optimize returns `provider`/`model`/notes |
| No silent Ollama fallback | PASS | removed the auto-substitute; disabled routed provider → 409 with an actionable message |
| No silent model change | PASS | a route pointing at a disabled provider no longer keeps its stale model against another vendor |

**Important behavioural fix.** Previously, if the provider selected for a task
was disabled/deleted, routing silently picked the default provider **but kept the
stale route's model id** — sending a model that only exists on the other vendor.
Now that state raises HTTP 409: *"The provider selected for 'cover letters' is
disabled or deleted. Pick another provider for this task in AI Settings."*

---

## 6. Error handling (user-understandable, not opaque 500s)

| Situation | HTTP | Message |
|---|---|---|
| No provider enabled (e.g. user deleted all) | 409 | "No AI provider is enabled. Add or enable one in AI Settings." |
| Routed provider disabled/deleted | 409 | names the task and tells the user to pick another provider |
| Key rejected by provider | 502/503 | "The API key was rejected." + provider body excerpt |
| Wrong base URL / chat path | 502/503 | "The base URL or chat path may be wrong." |
| Provider unreachable | 503 | "Could not reach … Check the URL, that the service is running, and your network." |
| Rate/quota limited | 502 | "The provider rate-limited or quota-limited this key." |
| 3xx redirect from endpoint | reported as **failure** with the `Location` hint (previously reported "connected") |
| Too many probe attempts | 429 | "Too many connection tests in a short time…" |

`ProviderValidationError` now maps to HTTP 409 through a dedicated FastAPI
exception handler instead of falling through to the generic 500 handler.

---

## 7. Security

Full detail in `SECURITY_REPORT.md`. Summary of the AI-specific controls:

| Control | Status |
|---|---|
| AES-256-GCM at rest, per-user AAD (`user:{id}`), key rotation support | PASS |
| No plaintext key in any API response, log, export or browser storage | PASS (verified by grep + live assertions) |
| Masked display | PASS — fixed 8-bullet mask, **does not reveal the last 4 characters** anymore |
| Ownership isolation (user A cannot read/edit/test/delete B's provider) | PASS |
| SSRF: literal IPv4/IPv6, IPv4-mapped IPv6, integer/hex/octal forms, trailing-dot hosts, private/link-local/metadata ranges, **DNS answers** | PASS (new: resolution-aware validation) |
| Remote providers must use HTTPS; loopback only where the deployment allows it | PASS |
| `kind=local` must point at loopback (no remote "local" provider) | PASS |
| `chat_path`/`models_path` traversal, query, fragment, `//` | PASS (422) |
| Redirects | Not followed (httpx default) and reported as errors |
| Probe rate limit (SSRF amplification / port scanning) | PASS (20/min/user) |
| Hosted-consent gate judged against the **resolved per-user endpoint** | PASS (was env-only) |
| No résumé/profile data sent to a hosted provider without explicit consent | PASS (403 otherwise) |

**Residual risks (documented, not hidden):** prompt/response content is stored in
`ai_usage_logs` only when `AI_LOG_CONTENT=true` (default false); a provider that a
user deliberately configures can of course receive the user's data — that is the
feature, gated by consent. DNS rebinding between save-time validation and
connect-time is reduced by resolution checks at validation/test/discovery but not
eliminated; the SSRF surface requires an authenticated user to configure a
provider. See `SECURITY_REPORT.md` §5.

---

## 8. Verification evidence

| Evidence | Result |
|---|---|
| `scripts/e2e_3_5_0_workflows.py` against a real uvicorn server | **100/100 checks PASS** (`tmp/final_e2e_api.txt`, `tmp/e2e-3.5.0-results.json`) |
| `app/tests/test_ai_routing_used.py` | 8 PASS — real mock provider records model+auth |
| `app/tests/test_ai_provider_config.py` | 6 PASS |
| `app/tests/test_ai_provider_hardening.py` | 27 PASS — SSRF, kind/URL, path traversal, mask, id uniqueness, 409s, consent, redirect, rate limit |
| `app/tests/test_ai_usage_metering.py` | 9 PASS — status/error rows, fallback attribution, migration chain |
| Real Chrome UI (`scripts/browser_e2e_3_5_0.mjs`) | 22/22 PASS — two providers with independent masked keys, pre-save Test Connection, per-task routing saved |

### Acceptance criteria walk-through (from the task)

1. Open AI Settings — PASS (browser E2E).
2. Add a custom provider — PASS.
3. Enter its API key — PASS (password field, never echoed back).
4. Enter its Base URL — PASS (validated, SSRF-safe).
5. Enter or discover its model — PASS (both).
6. Test the connection — PASS (pre-save and saved).
7. Save it — PASS.
8. Add another provider with a different API key — PASS.
9. Select a different model for résumé tailoring — PASS (routed model used at the wire).
10. Select another model for cover letters — PASS (different provider, different key).
11. Change the default model — PASS.
12. Verify the selected model is actually used — PASS (mock recorded the exact model + key).

---

## 9. Known limitations

- **Real hosted providers were not called** (zero-cost constraint). Their wire
  adapters exist and are unit-tested; a user with their own free/paid key can
  configure and test them from AI Settings.
- **Model discovery depends on the provider.** Ollama exposes `/api/tags`;
  OpenAI-compatible gateways usually expose `/models`; Anthropic has no public
  model-list endpoint — manual model entry is always available.
- **`mock_interview` is routable but the mock-interview page does not call an AI
  provider yet** (it uses a deterministic rubric). Documented in the gap matrix;
  the route is harmless but currently has no effect.
- **Template fallback**: when a provider fails and `AI_FALLBACK_MODE=template`
  (default), the app returns a clearly labelled deterministic draft instead of an
  error (`provider: "template"`). Set `AI_FALLBACK_MODE=none` to turn failures
  into errors. This is env policy, not a silent model switch.
