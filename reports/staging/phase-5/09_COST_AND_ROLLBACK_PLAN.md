# 09 — COST AND ROLLBACK PLAN

**No resource has been created, so no cost has been incurred. Figures are estimates to approve before provisioning.**

---

## 1. Estimated recurring cost

| Resource | Spec | Estimated cost | Notes |
|---|---|---|---|
| Render backend — **new** service | Starter instance (disk-capable) | **≈ $7.00/month** | Free plan cannot attach a persistent disk |
| Render persistent disk | 1 GB at `/app/data/artifacts` | **≈ $0.25/month** | Required for résumé persistence |
| Render backend — **repair existing** | Starter + disk | **≈ $7.25/month** | Same, reusing the existing service |
| Neon staging | PostgreSQL 17, free tier | **$0** | Paid tier only if limits exceeded |
| Frontend | Vercel Hobby / Cloudflare Pages / Netlify free | **$0** | Pro/paid only if required |
| Redis | **omitted for staging** | **$0** | Required before multi-worker production |
| AI | **disabled** | **$0** | Any authorized provider would add per-token cost |

**Total for the planned single-worker staging stack: ≈ $7–$8/month.**
Prices must be confirmed on the providers' current pricing pages; nothing was purchased.

## 2. One-time effort / risk

| Item | Estimate |
|---|---|
| Provision + first deploy | 30–60 min |
| Database creation + migration | 10–20 min |
| Frontend project + build | 15–30 min |
| Hosted E2E (2 runs) + security checks | 45–90 min |
| First-deploy downtime | none for users (no staging traffic); build/start ≈ 3–6 min |

## 3. Rollback by layer

| Layer | Rollback | Blast radius |
|---|---|---|
| Backend (Render) | roll back to previous deploy, or suspend/delete the service | staging only |
| Persistent disk | snapshot/restore or recreate; dataset is dummy | staging only |
| Database (Neon) | restore pre-deploy backup, or delete/recreate the staging project/branch | staging only; production untouched |
| Frontend | promote previous deployment, or delete the project | staging only |
| Secrets | rotate staging secrets; production untouched | staging only |
| Git | revert the staging branch; **no force-push**; tag remains `v3.1.1` | repository only |

## 4. Data retention

- Staging holds **dummy** data only (no real résumés, no real applications).
- Staging backups are short-lived; delete them with the staging project at teardown.
- No production data is copied into staging.

## 5. Security implications of spending

- Paid plans enable the persistent disk; the disk must not be publicly readable and is scoped to the service.
- A hosted AI provider would introduce per-token spend and outbound data transfer — hence disabled by default with a hard budget cap required before enabling.
- No paid resource is activated by this plan; each is behind the approval checklist.

## 6. Rollback triggers

Roll back if any of the following occurs after a future deploy:

- `/api/v1/ready` returns 503 for schema reasons;
- migration revision ≠ `e3f7a9c1b204`;
- résumé files do not survive a restart;
- CORS/auth fails for the staging frontend;
- any secret or PII appears in logs;
- hosted E2E fails critically.

## 7. Not executed

No cost was incurred; no resource was provisioned; no rollback was required or performed.
