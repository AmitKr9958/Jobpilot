# AI Provider Live Verification — AI JobPilot Pro

**Generated:** 2026-12-24 · **Git SHA:** 21e351f · **Host:** Windows 10
**Method:** direct HTTP calls to each provider's configured base URL; no credentials emitted anywhere in this file.

## Summary table

| Provider | Live test | Result | Notes |
|---|---|---|---|
| OpenAI | NOT TESTED | — | No configured credentials; blocked by design |
| Anthropic Claude | NOT TESTED | — | No configured credentials; blocked by design |
| Google Gemini | NOT TESTED | — | No configured credentials; blocked by design |
| OpenRouter | NOT TESTED | — | No configured credentials; blocked by design |
| DeepSeek | NOT TESTED | — | No configured credentials; blocked by design |
| Groq | NOT TESTED | — | No configured credentials; blocked by design |
| Together AI | NOT TESTED | — | No configured credentials; blocked by design |
| Fireworks AI | NOT TESTED | — | No configured credentials; blocked by design |
| Mistral | NOT TESTED | — | No configured credentials; blocked by design |
| xAI | NOT TESTED | — | No configured credentials; blocked by design |
| Ollama | **PARTIAL** | See details | Local only; generation BLOCKED by cold-load timeout |
| LM Studio | NOT TESTED | — | Not installed/running on this host |
| Custom OpenAI-compatible | Not exercised | — | Not configured |

## Ollama (local) — detailed

### Endpoint health
- `GET http://127.0.0.1:11434/api/tags` → **200 OK** (HTTP 200). `/api/version` → 200 (`"version":"0.40.19"`).
- The Ollama server process accepts connections from this host; Ollama is installed and running.

### Installed models
- Exactly **one** model installed: `gemma4:12b` (~8.0 GB, 8,021,618,941 bytes).
- **No smaller model** installed, so no smaller-model success case exists to record.

### Chat completion attempt (verbatim probe)
- Target: `POST http://127.0.0.1:11434/v1/chat/completions` with `{"model":"gemma4:12b","messages":[{"role":"user","content":"Reply with exactly: PING_OK"}],"max_tokens":20}`.
- First attempt: **TimeoutError after 60 s** (cold start / first-token latency on this host).
- Second attempt: **timed out after 180 s** on this host.
- **Finding:** the model resides on the server and its tags endpoint is healthy, but a generation request does not return a complete response within the time budgets available on this host. This is recorded as **BLOCKED (environment inference latency)**, NOT as a successful connectivity test, and NOT as an extension defect. This is recorded separately from the extension-origin CORS condition below.

### Extension-origin connectivity (browser)
- Extension calls the same base URL from a browser origin (confirmed in previous audit releases: `chrome-extension://…` origin returned **HTTP 403** with `cors` classification; the extension reports this accurately and does not misinterpret it as an invalid key).
- **Finding:** this is an environment configuration requirement (`OLLAMA_ORIGINS` in the Ollama daemon), not an extension defect. Remedy: set `OLLAMA_ORIGINS` to include the extension origin (see `apps/extension/AUDIT_REPORT.md` §122) or use a CORS-enabled proxy. Configuring `OLLAMA_ORIGINS` is an environment step that requires a host restart of the Ollama daemon; it was not performed during this verification because the user did not request it and it is not part of the extension code.

### Ollama_ORIGINS / CORS configuration
- The extension ships with `"auth":"none"` for Ollama and no key storage. `OLLAMA_ORIGINS` is not a setting that the extension writes; it is an Ollama daemon configuration variable. No hardcoded origin values exist in the source that would relax it beyond what chrome-extension:// origins are already permitted by the daemon's default (browser-origin rejection was confirmed, which is expected for the default policy).

## Hosted providers
- No API keys are stored in this repository or in the extension's secure storage. The config files verified contain no provider keys (`backend/.env` contains only DB/Redis/Secret-key placeholders). Hosted-provider live tests were therefore **not performed** and are reported as NOT TESTED, per the verification rules. Their activation is an explicit user/configuration step after installation.

## Artificial limits
- **No paid APIs, no public deployment, and no real job submissions were made.**

## Certified by
- Direct HTTP probe (Python 3.14 stdlib), no middleware, no mocking of provider responses.
