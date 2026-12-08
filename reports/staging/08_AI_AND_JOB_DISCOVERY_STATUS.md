# 08 — AI AND JOB DISCOVERY STATUS

**Status: AI inference BLOCKED on staging. No paid AI provider was contacted or configured.**
No third-party job discovery was tested against a hosted provider.

---

## 1. Provider configuration found

| Source | Configuration |
|---|---|
| `backend/.env.example` (default) | `AI_PROVIDER=ollama`, `AI_BASE_URL=http://127.0.0.1:11434/v1`, `AI_MODEL=qwen2.5:3b`, `AI_LOG_CONTENT=false`, `AI_PROXY_ALLOWED_HOSTS=127.0.0.1,localhost,::1` |
| `render.yaml` blueprint | `AI_PROVIDER=groq`, `AI_BASE_URL=https://api.groq.com/openai/v1`, `AI_MODEL=openai/gpt-oss-20b`, `AI_API_KEY` expected as a secret |
| Local workstation | Ollama is bound to loopback on the developer machine |

## 2. Why staging AI is blocked

1. **Local Ollama is unreachable from Render by design.** Render cannot reach `127.0.0.1:11434` on the developer machine, and exposing Ollama publicly is explicitly forbidden. No tunnel/proxy has been configured or approved.
2. **Groq is a hosted, potentially billable provider.** The instruction forbids activating paid AI without explicit authorization; no `AI_API_KEY` was set, no call was made, and the blueprint's `groq` setting must **not** be applied to staging as-is.
3. Therefore no hosted model discovery, inference, fallback test or usage-reporting test can run.

## 3. Status matrix

| Capability | Status | Note |
|---|---|---|
| AI provider configuration (hosted) | **BLOCKED** | No authorized provider |
| API key handling | **NOT EXERCISED** | No key configured; code path not touched |
| Model discovery (`/api/v1/ai/models`) | **BLOCKED** | Requires a reachable provider |
| AI connection test (`/api/v1/ai/test`) | **BLOCKED** | Same |
| Inference (cover letter, assistant, screening) | **BLOCKED** | Same |
| Fallback behaviour without a provider | Locally verified earlier | Returns template/error without fabricating output; not a hosted test |
| Usage reporting | **NOT EXERCISED** on staging | No inference occurred |
| Live third-party job discovery | **NOT TESTED (hosted)** | Requires authorized source credentials and provider uptime |
| Local AI (Ollama) | Not applicable to staging | Loopback only; must not be exposed |

## 4. Safe staging default

For staging, leave AI disabled/unconfigured:

- do **not** set a paid provider key;
- leave `AI_PROVIDER` unset or set to a value that fails closed rather than reaching a paid endpoint;
- keep `AI_LOG_CONTENT=false`;
- verify the UI reports the AI connection honestly as unavailable (no fabricated results).

## 5. To unblock (requires explicit decision)

1. **Authorize a hosted provider** (e.g. Groq) with a budget/quota limit and a data-handling review, then set the key in Render secrets; or
2. Deploy an approved, secured Ollama endpoint (not the developer laptop) reachable only by the staging backend; or
3. Accept AI as unavailable for staging.

Until one is chosen, AI remains **BLOCKED** and is never reported as working.

## 6. Third-party job discovery

No provider credentials or authorization were supplied for hosted discovery. Nothing was scraped, no rate limits or authentications were bypassed, and no live discovery result is claimed.
