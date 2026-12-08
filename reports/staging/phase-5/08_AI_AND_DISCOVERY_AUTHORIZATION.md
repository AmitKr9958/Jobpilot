# 08 — AI AND JOB DISCOVERY AUTHORIZATION

**Status: AI remains DISABLED for staging. No provider configured, no key set, no call made.**
Third-party job discovery remains **disabled** pending authorized credentials.

---

## 1. Verified facts

| Fact | Evidence |
|---|---|
| Default provider | `ollama` at `http://127.0.0.1:11434/v1` (loopback) |
| Render reachability | Render cannot reach the developer laptop's loopback; exposing Ollama publicly is forbidden |
| Blueprint (root) | configures **Groq** (`https://api.groq.com/openai/v1`) with `AI_API_KEY` as a secret |
| Proposed staging blueprint | **removes** Groq, keeps loopback defaults, `AI_LOG_CONTENT=false`, fallback `template` |
| API key present | **no** `AI_API_KEY` anywhere in this environment |
| Local AI test status | 3 `test_ai_live.py` tests remain **BLOCKED** (no local Ollama), never counted as passes |
| Third-party discovery | no provider credentials or authorization exists |

## 2. Staging decision

**Keep AI disabled.** Rationale:

- no authorized provider;
- paid providers cannot be enabled without explicit approval and budget;
- local Ollama must not be exposed to the internet;
- the UI already reports an unavailable AI connection honestly and generation falls back safely.

Expected staging behaviour: AI endpoints return a clear "not configured/unavailable" state; no fabricated output; no secret visible.

## 3. Optional future integration plan (not executed)

| Option | Description | Requirements | Cost/risk |
|---|---|---|---|
| **A. Self-hosted private AI gateway** | Run Ollama/vLLM in a private network reachable only by the staging backend (private service/VPN), loopback or mTLS | private networking, hardened endpoint, resource limits, no public ingress | infra cost; security review |
| **B. Authorized hosted provider** | Groq/OpenAI/Anthropic with a dedicated staging key | written authorization, budget/quota cap, data-handling review, key stored in provider secret store | per-token cost; data leaves the boundary |
| **C. Keep disabled** | No provider | none | none (recommended until needed) |

For B, the required controls are:

1. **Budget/quota** hard limit and alerting.
2. **Key storage** in the provider secret manager; never in Git or images.
3. **Rotation** schedule and immediate rotation on exposure; separate staging key.
4. **Usage monitoring** via the app's usage endpoints/logs (no content logging: `AI_LOG_CONTENT=false`).
5. **Graceful fallback** to the template response with an explicit "AI unavailable" indicator.
6. **Data policy** review for résumé/job text sent to the provider.

## 4. Third-party job discovery

- Remains disabled: no authorized provider credentials are present.
- When authorized, use only official APIs/feeds within their terms; no scraping of restricted services, no auth bypass, no rate-limit circumvention.
- Record the provider, quota and attribution requirements before enabling.

## 5. Blockers

| Item | Blocker |
|---|---|
| Hosted AI | No authorized provider; local Ollama inaccessible and must not be exposed |
| Hosted model discovery/inference/usage tests | Depend on an authorized provider |
| Live discovery | No authorized credentials/terms |

## 6. Not executed

No provider was configured, no key was set, no inference or discovery call was made.
