# 13 - FINAL RELEASE CANDIDATE

**Phase J.** Local validation only. Nothing pushed, deployed or promoted.

---

## 1. Did the application change?

**No application source code was changed in this phase.** The verified 3.1.1 build was launched and tested as-is. The only additions are verification tooling, local operations scripts and documentation:

| Added/updated | Purpose |
|---|---|
| `scripts/extension_e2e.mjs` | Real Chrome extension E2E (21 checks) |
| `scripts/check_jobpilot.ps1` (new) | Idempotent health check |
| `scripts/start_jobpilot.ps1` (rewritten) | Duplicate-safe startup with health waits |
| `scripts/stop_jobpilot.ps1` (rewritten) | Safe, repo-scoped shutdown |
| `README_LOCAL_RUN.md` (new) | Local run, extension load, testing, troubleshooting |
| `tmp/extension-e2e/site/*` | Local mock career site (test fixture, not shipped) |
| `reports/final-deepseek-harness/*` | This report set |

Therefore **no new application version or release ZIP is required**. The verified artifacts remain authoritative:

| Artifact | SHA-256 | Status |
|---|---|---|
| `releases/jobpilot-pro-3.1.1-source.zip` | `2adbd581…c90fe` | unchanged (re-verified at end) |
| `releases/ai-jobpilot-pro-v3.1.0-extension.zip` | `a0930f78…1da66f` | unchanged |
| Tag `v3.1.1` → `5460cc0…` | - | unchanged |

If the operator wants a distributable archive of this validation tooling, the new local-validation commit can be archived separately; it must not replace the verified 3.1.1 artifacts.

## 2. Candidate identity

| Item | Value |
|---|---|
| Application version | **3.1.1** (unchanged) |
| Extension version | **3.1.0** (unchanged) |
| Verification branch | `local-validation/3.1.1` (to be created from the current docs state; release tag untouched) |
| Base release commit/tag | `5460cc0…` / `v3.1.1` |
| Migration revision | `e3f7a9c1b204` |
| Chrome | 158.0.8127.108 |

## 3. Deliverables checklist

| Deliverable | Status |
|---|---|
| Web app running locally | PASS |
| Backend health/readiness | PASS |
| Local persistence | PASS (45 + 18 restart harness) |
| Authentication | PASS |
| Résumé management | PASS |
| Job discovery | PASS for registry/search; live external providers documented as unavailable |
| Job matching | PASS (explainable) |
| Saved jobs / application tracker | PASS |
| AI | PASS (real local Ollama inference; no paid provider) |
| Chrome extension loads and runs | PASS |
| Job detection | PASS on local mock posting |
| Autofill | PASS with approval gating |
| Human approval | PASS (never auto-submits) |
| Web/extension integration | PASS (same backend/account/data) |
| Security | PASS (no Critical/High) |
| Two consecutive web E2E | PASS (32/32 each) |
| Two consecutive extension E2E | PASS (21/21 each) |
| Repeatable Windows start/stop | PASS |
| Documentation | PASS (this report set + README_LOCAL_RUN.md) |

## 4. Environment configuration used

- Local `.env` → PostgreSQL `jobpilot_e2e`; `ENVIRONMENT=development`; no cloud secrets.
- Frontend built with `NEXT_PUBLIC_API_URL=http://127.0.0.1:8000` and `ALLOW_INSECURE_LOCAL_API=true` (local only).
- AI: local Ollama `qwen2.5:3b`; no API key.
- Extension loaded unpacked from `apps/extension/dist`.

## 5. What must not be done

- Do not overwrite the 3.1.1 artifacts or move the tag.
- Do not push without approval.
- Do not deploy to staging; it remains blocked pending infrastructure and authorization.
- Do not enable a paid AI provider without explicit authorization and budget.

## 6. Verdict

**No new release candidate artifact is needed**; the 3.1.1 release is validated locally. The validation evidence lives in this report set and `tmp/` logs, on a dedicated branch.
