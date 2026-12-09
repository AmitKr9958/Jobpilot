# 08 — PRODUCTION DEPLOYMENT ARCHITECTURE

## Status: NOT DEPLOYED — cloud access/credentials/approval unavailable

No Render/Neon/Vercel project is known to belong to this application, and no cloud credentials are available. Nothing was created, migrated or deployed.

## Target architecture

| Component | Recommendation |
|---|---|
| Frontend | Vercel/Netlify or Node host running `node server.js` (custom server required for hash CSP); build with `NEXT_PUBLIC_API_URL=https://api.example.com` and HTTPS |
| Backend | Render Web Service (Python 3.12+, uvicorn, health `/api/v1/health`), 2+ workers behind shared rate limiting |
| Database | Managed PostgreSQL 16/17 (Neon/RDS); dedicated app role; extensions allowed (`pg_trgm`); migrations via one-off job with backup |
| Resume storage | Persistent encrypted volume or object storage (S3-compatible) with server-side encryption; never public |
| Cache/limits | Redis add-on (paid approval required) for shared rate limiting; deployed mode fails closed without it or explicit single-worker override |
| Background workers | APScheduler in a single dedicated worker (`SCHEDULER_ENABLED=true`); do not run in every web worker |
| AI | Local Ollama only on a private host; **never exposed publicly**; hosted AI only with explicit approval/budget |
| TLS/DNS | HTTPS everywhere; strict CORS to the frontend origin; HSTS already implemented |
| Backups | Daily managed snapshots + PITR; test restore quarterly |
| Monitoring | Health/readiness probes, structured logs + request ids, error tracking, alerting on 5xx/latency/queue |

## Required environment (staging/production)

`ENVIRONMENT=staging|production`, strong distinct `SECRET_KEY`/`RESUME_ENCRYPTION_KEY`/`OAUTH_ENCRYPTION_KEY` (32+ chars, fail-closed), `DATABASE_URL` (SSL), `BACKEND_CORS_ORIGINS` (explicit, no wildcard), `REDIS_URL`, `SCHEDULER_ENABLED`, `ALLOW_INSECURE_LOCAL_API=false`, `NEXT_PUBLIC_API_URL=https://api…`.

## Exact remaining steps (requires authorization)

1. Provision Postgres + Redis + backend host + frontend host; record URLs.
2. Set secrets via the platform's secret manager (never in Git).
3. Run migrations once against the new database (after backup) with a one-off job.
4. Deploy backend; verify `/api/v1/health` 200, `/ready` ready, `/docs` 404.
5. Build frontend with the production API URL; deploy; verify CSP headers and login.
6. Deploy one scheduler worker; verify alert digest idempotency.
7. Run the full E2E suite against the hosted URLs with a synthetic account.
8. Add monitoring/backups; document rollback to the previous image and DB snapshot.

## Blockers

- No cloud account credentials/authorization for Render/Neon/Vercel.
- Redis is a paid/shared dependency requiring approval.
- Hosted AI not authorized; Ollama must remain private.
- Release push requires approval.

This is a deployment **plan and configuration**, not a deployment.
