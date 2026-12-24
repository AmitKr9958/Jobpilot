# AI Provider Compatibility Report

**Date:** 2026-12-24 · **Git SHA:** 21e351f

| # | Provider | Implemented | UI-configurable | Verified live | Notes |
|---|---|---|---|---|---|
| 1 | OpenAI | Yes | Yes | **No** | Bearer auth, `/chat/completions`, `/models`; needs a real key. Invalid-key path verified structurally. |
| 2 | Anthropic Claude | Yes | Yes | **No** | `x-api-key` + `anthropic-version`, `/messages`, Anthropic chat style. |
| 3 | Google Gemini | Yes | Yes | **No** | Query-key auth, Gemini chat style. |
| 4 | OpenRouter | Yes | Yes | **No** | OpenAI-compatible aggregator; acceptance workflow (steps 2–7) is UI-ready, needs a real key. |
| 5 | DeepSeek | Yes | Yes | **No** | OpenAI-compatible. |
| 6 | Groq | Yes | Yes | **No** | OpenAI-compatible. |
| 7 | Together AI | Yes | Yes | **No** | OpenAI-compatible. |
| 8 | Fireworks AI | Yes | Yes | **No** | OpenAI-compatible. |
| 9 | Mistral | Yes | Yes | **No** | OpenAI-compatible. |
| 10 | xAI | Yes | Yes | **No** | OpenAI-compatible. |
| 11 | Ollama | Yes | Yes | **Partial** | No key needed. Model discovered earlier (`gemma4:12b`). Browser generation blocked: HTTP 403 for extension origin unless `OLLAMA_ORIGINS` allows it. Error correctly classified as `cors`. |
| 12 | LM Studio | Yes | Yes | **No** | No key needed when server allows; typical base URL `http://127.0.0.1:1234/v1`. |
| 13 | Custom OpenAI-compatible | Yes | Yes | **Partial** | Full UI form added this milestone: name, ID, base URL, paths, auth type, chat style, default model, timeout, safe custom headers. Registration/removal/persistence verified live with a synthetic gateway; no real custom endpoint contacted. |
| — | `local` descriptor | Yes | Yes | **No** | Existing descriptor retained. |

## What "verified" means here

- **Partial (Ollama):** model discovery and request construction verified; the actual generation request is blocked by the provider's origin policy, not by extension code.
- **Partial (Custom):** lifecycle verified end-to-end with a synthetic descriptor through real extension APIs; the configured URL was not contacted.
- **No:** no real key or authorized session was available; these are implemented and UI-configurable but not live-tested. Do not treat them as proven integrations.

## Error classification verified

`classifyAIError` distinguishes: `invalid_key`, `insufficient_credits`, `rate_limit`, `model_not_found`, `cors`, `timeout`, `context_limit`, `invalid_json`, `provider_unavailable`, `unknown`. A 401/403 from a no-auth provider is classified as `cors`, not `invalid_key`. Test-connection results are displayed with the error kind — never the key.

## Not invented
- No model availability, context window, capability or cost is fabricated. Provider health shows `estimatedCost: null` until reliable pricing data exists.
