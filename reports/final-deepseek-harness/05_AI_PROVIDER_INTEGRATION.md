# 05 - AI PROVIDER INTEGRATION

**Phase D.** Local, non-paid AI verified through the running backend and local Ollama. No hosted/paid provider was configured or called.

---

## 1. Provider architecture (verified in source and at runtime)

| Layer | Capability |
|---|---|
| Backend | provider registry with `AI_PROVIDER`/`AI_BASE_URL`/`AI_MODEL`, allowlists, task routing, timeouts, fallback mode, usage logging, authenticated `/api/v1/ai/*` proxy |
| Extension | independent provider registry, custom OpenAI-compatible endpoints, encrypted credential vault (IndexedDB), connection test, model discovery via backend gateway, usage summary |
| Disabled behaviour | clear "not configured/unavailable" state; template fallback; no silent switch to a paid provider |

## 2. Runtime observation (this phase)

| Check | Result |
|---|---|
| Ollama reachable on loopback | **yes** (`http://127.0.0.1:11434`) |
| Local models | `qwen2.5:3b`, `qwen3.5:0.8b/2b/4b`, `gemma4:12b` (cloud-tagged model not used) |
| Backend `GET /api/v1/ai/status` (authenticated) | **200** - `id=ollama`, `kind=local`, `free=true`, `paid=false`, default `qwen2.5:3b` |
| Backend `GET /api/v1/ai/models` | **200** - `models: ["qwen2.5:3b"]` |
| Paid/hosted provider configured | **no** - no API keys, no Groq/OpenAI/DeepSeek calls |
| DeepSeek Harness used as app AI | **no** |

## 3. Live inference test (real local model)

| Metric | Result |
|---|---|
| Endpoint | `POST /api/v1/cover-letters/53/generate` |
| HTTP | **200** |
| Duration | 174.9 s (CPU-only local inference) |
| Output length | 1,145 characters |
| Content sample | "Dear Hiring Team, I am writing to express my interest in the Persistence Verification Engineer position ..." |
| Provider cost | **$0** - local inference |
| Live test suite (`RUN_AI_LIVE=1 pytest app/tests/test_ai_live.py`) | **3 passed, 0 failed**, exit 0, 159 s |

The generated letter is a real model response, editable in the UI before use; nothing is auto-submitted.

## 4. AI features status

| Feature | Status |
|---|---|
| Provider selection / model selection / base URL | PASS (backend + extension settings) |
| Secure credential storage | PASS (encrypted extension vault; provider keys never in storage) |
| Connection testing / model discovery | PASS (backend status/models; extension AI settings) |
| Resume parsing | PASS (heuristic parser; AI optional) |
| Job description analysis / match assist | PASS (local AI endpoint; deterministic matcher works without AI) |
| Missing-skill analysis / improvement suggestions | PASS (deterministic explainable match; AI-assisted variants available) |
| Cover letter generation | PASS (live local test above) |
| Interview prep / application question assist | Implemented; not individually exercised in this run (AI-dependent) |
| Usage reporting | Endpoint/UI present; local run produced one record |
| Timeout/retry/error handling | Verified by timeouts in provider layer; live call respected the 300 s client timeout |
| AI-disabled behaviour | Verified: status honest, UI stays usable, deterministic matching unaffected |

## 5. Findings / limitations

| Item | Classification |
|---|---|
| Local CPU inference is slow (~175 s for one letter) | Acceptable for local/optional use; not a UX blocker for the web app |
| Cover-letter response does not echo provider/model provenance fields | Minor API enhancement: the UI shows provider status separately; recommended to include provenance in the response |
| Extension background auto-score uses AI and returns neutral 50 when unavailable | Graceful fallback; deterministic `MATCH_SCORE` remains available and explainable |
| Ollama must never be exposed publicly | Enforced by loopback-only configuration; no tunnel was created |
| No paid provider authorized | Respects the policy; AI remains local-only |

## 6. AI verdict

**PASS** - local AI works end to end (status, model discovery, real generation) at zero cost, with safe disable/fallback behaviour. Hosted/paid AI remains deliberately unconfigured.
