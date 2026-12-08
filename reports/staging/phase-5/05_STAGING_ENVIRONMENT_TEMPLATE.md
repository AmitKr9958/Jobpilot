# 05 — STAGING ENVIRONMENT TEMPLATE AND SECRET HANDLING

**Status: template prepared; no real values exist in this repository.**
Files: `deploy/staging.env.template` (placeholders only), `deploy/render.staging.yaml` (proposed, not applied).

Legend: **Verified** / **Recommendation** / **Not executed**.

---

## 1. Variable matrix

| Variable | Required | Staging value / rule | Secret? |
|---|---|---|---|
| `ENVIRONMENT` | **yes** | `staging` (overrides image `production`) | no |
| `SECRET_KEY` | **yes** | newly generated, ≥32 chars, ≠ encryption keys | **yes** |
| `RESUME_ENCRYPTION_KEY` | **yes** | newly generated, ≥32 chars, distinct | **yes** |
| `OAUTH_ENCRYPTION_KEY` | **yes** | newly generated, ≥32 chars, distinct | **yes** |
| `DATABASE_URL` | **yes** | staging-only URL, `sslmode=require` | **yes** |
| `BACKEND_CORS_ORIGINS` | **yes** | JSON array with the exact frontend origin, no wildcard | no (but owner-specific) |
| `ARTIFACTS_DIR` | **yes** | `/app/data/artifacts` (persistent disk mount) | no |
| `GIT_COMMIT` | recommended | `5460cc08200a9a14c306d8454f238c5f48ec3d6b` | no |
| `CREATE_ALL_ON_START` | yes | `false` | no |
| `SCHEDULER_ENABLED` | yes | `false` | no |
| `TRUSTED_PROXY_COUNT` | recommended | `1` (behind the platform proxy) | no |
| `EMAIL_VERIFICATION_REQUIRED` | staging decision | `false` (no SMTP) — see §4 | no |
| `AI_PROVIDER` | yes | `ollama` (loopback, unreachable from Render → disabled) | no |
| `AI_BASE_URL` | if AI set | `http://127.0.0.1:11434/v1` (never public) | no |
| `AI_PROXY_ALLOWED_HOSTS` | yes | `127.0.0.1,localhost,::1` | no |
| `AI_LOG_CONTENT` | yes | `false` | no |
| `AI_FALLBACK_MODE` | yes | `template` | no |
| `ALLOW_AUTO_MIGRATIONS` | guard only | `false` until migration guard adopted/approved | no |
| `EXPECTED_DB_HOST` / `EXPECTED_DB_NAME` / `EXPECTED_ALEMBIC_REVISION` | guard only | staging host / `jobpilot_staging` / `e3f7a9c1b204` | no |
| `REDIS_URL` | optional | unset for single-worker staging | **yes if used** |
| `SCHEDULER_TOKEN` | only if scheduler enabled | random | **yes** |
| SMTP vars | only if email enabled | unset for staging | **yes** |

No production secret, database credential or encryption key is reused anywhere in this template. No value in this repository is real.

## 2. Persistent storage path is used by the real code — Verified

| Code | Line | Use |
|---|---|---|
| `backend/app/config.py` | 87, 143–144 | `ARTIFACTS_DIR` → `artifacts_path` (resolved) |
| `backend/app/api/resume_router.py` | 71 | upload root (`settings.artifacts_path.resolve()`) |
| `backend/app/api/resume_router.py` | 232 | stores encrypted blob under `resumes/<user_id>/` |
| `backend/app/api/resume_router.py` | 399 | delete path root |
| `backend/app/core/encryption.py` | 98 | development fallback key directory (not used when explicit staging keys are set) |

So `ARTIFACTS_DIR=/app/data/artifacts` must be the **persistent disk mount**; otherwise uploaded résumés are ephemeral.

## 3. Secure secret-entry checklist

- [ ] Generate each secret independently in a local shell; never reuse production values.
- [ ] Enter values **directly** in the Render dashboard (Environment) or a secret manager — never in Git, chat, logs or this report.
- [ ] Use `generateValue: true` where the blueprint supports it (`SECRET_KEY`, `RESUME_ENCRYPTION_KEY`, `OAUTH_ENCRYPTION_KEY`).
- [ ] Set `DATABASE_URL` and `BACKEND_CORS_ORIGINS` as `sync: false` secrets.
- [ ] Confirm the values never appear in build logs or runtime logs (`ENVIRONMENT=staging` disables SQL echo).
- [ ] Record only a fingerprint (e.g. last-8 of a hash) if traceability is needed — never the value.
- [ ] Rotate staging secrets after any suspected exposure; production untouched.
- [ ] Confirm `RESUME_ENCRYPTION_KEY` is **not** rotated after résumés exist unless a rotation plan with `*_PREVIOUS_KEYS` is prepared.

## 4. Staging trade-off: email verification disabled

`EMAIL_VERIFICATION_REQUIRED=false` allows registration without SMTP, which the hosted E2E journey needs. This is acceptable for staging with dummy data and **must not** be carried into production, where verification should be enabled with a real mail provider. Documented as a staging limitation, not a production setting.

## 5. AI disabled by default — Verified by configuration

No API key is set, the provider remains loopback Ollama (unreachable from Render), `AI_LOG_CONTENT=false`, and the fallback is `template`. No paid AI provider is configured.

## 6. Not executed

No environment variable was set, changed or revealed in any provider. No secret was generated or stored.
