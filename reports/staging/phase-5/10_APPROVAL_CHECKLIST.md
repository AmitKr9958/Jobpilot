# 10 — APPROVAL CHECKLIST

**Nothing below has been approved or executed.** Silence, partial answers or implied consent are **not** approval. Reply to each numbered item explicitly.

---

## A. Decisions required

| # | Decision | Options | Recommendation | What approval enables |
|---|---|---|---|---|
| 1 | Render architecture | **Repair** existing `srv-dc9ea4rm8hqs7394h6gg` **or create** new `jobpilot-pro-api-staging-v311` from `deploy/render.staging.yaml` | **Create new** (clean isolation, disk, AI disabled, no auto-deploy) | Service creation or modification |
| 2 | Render plan + disk | Authorize **Starter + 1 GB disk ≈ $7.25/month** | Approve | Paid resource, persistent storage |
| 3 | Staging database | Provide/create a **separate Neon project** (recommended) or a verified data-free branch | Separate project | DB creation, staging credentials |
| 4 | Frontend host | Identify a **Vercel project you control**, or choose Cloudflare Pages / Netlify / Render static / self-hosted | New Vercel project | Frontend deployment, CORS origin |
| 5 | Git push | Authorize pushing `remediation/v3.1.1` **and** tag `v3.1.1` | Approve (required for Render auto/manual deploy of the exact commit) | Remote deployment capability |
| 6 | Cloud secrets | Authorize entering **staging-only** secrets directly in the provider dashboard | Approve, values never shared in chat | Runtime configuration |
| 7 | Migrations | Authorize `alembic upgrade head` on the **verified isolated** staging DB (currently the image auto-runs it) | Approve only with Option A (no auto-migrate) or the guard adopted | Schema creation on staging |
| 8 | AI | Keep **disabled** (recommended) or authorize a named provider + hard budget | Keep disabled | Any AI configuration/spend |
| 9 | Third-party discovery | Keep **disabled** (recommended) or authorize named providers/terms | Keep disabled | Discovery integration |

## B. Access still missing (independent of approvals)

| Access | Needed for | Current state |
|---|---|---|
| Render API key or dashboard | repair/create/deploy/configure | **missing** |
| Neon API key or console | create staging project/branch, backups | **missing** |
| Vercel token/account (or chosen host) | frontend deploy | **missing** |
| Provider secret entry | env configuration | requires dashboard session |

Without these, even full approval cannot be executed from this workstation.

## C. Approval template (copy/paste and complete)

```
1. Render:            [ repair-existing | new-service ]
2. Plan/disk:         [ approve $7.25/mo | decline ]
3. Neon staging:      [ separate-project: <name> | branch: <name> | provide-access ]
4. Frontend host:     [ vercel-project: <name> | cloudflare | netlify | render-static | other ]
5. Git push:          [ approve | decline ]
6. Secrets entry:     [ approve | decline ]
7. Staging migrations:[ approve | decline ]
8. AI:                [ disabled | provider: <name>, budget: <amount> ]
9. Discovery:         [ disabled | providers: <names> ]
Access provided:      [ render key/CLI | neon key/CLI | frontend token | none ]
```

## D. What happens after approval

1. Push branch + tag (if approved).
2. Create staging DB/branch; verify isolation with the documented SQL; take a backup.
3. Create/repair Render service, set secrets, attach disk.
4. Run migration under the approved mode; verify revision and `/ready`.
5. Deploy the exact commit; verify `/health`, `/ready`, `/version`.
6. Deploy the frontend with the staging API URL; verify CORS/auth.
7. Two complete hosted Chrome E2E runs + hosted security checks.
8. Produce the hosted staging verdict.

## E. Explicit non-approvals

No deployment, push, cloud resource creation, secret change, database creation/migration or AI activation has been performed. Phase 5 stops here.
