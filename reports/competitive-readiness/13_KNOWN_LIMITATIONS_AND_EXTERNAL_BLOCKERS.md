# 13 — KNOWN LIMITATIONS AND EXTERNAL BLOCKERS

**Phase 13/19.** Explicit separation of what is blocked by environment vs. what is simply not built yet.

---

## 1. External blockers (not our code)

| # | Blocker | Impact | Evidence |
|---|---|---|---|
| X1 | No authorized access to real third-party ATS pages / test tenants | Provider adapters cannot be validated; no support claim made | `06_CHROME_ATS_COMPATIBILITY.md` |
| X2 | No authorized provider credentials for live job discovery | `/jobs/discover` cannot be exercised against live sources; registry uses previously ingested data | `03_JOB_DISCOVERY_ENGINE.md` |
| X3 | Web search provider balance error | Jobright research limited to direct public page fetches | `01_JOBRIGHT_PUBLIC_FEATURE_BENCHMARK.md` |
| X4 | No cloud credentials; Render staging unresponsive; no Neon staging DB; no authorized frontend host | Staging remains **NOT DEPLOYED — AUTHORIZATION AND INFRASTRUCTURE BLOCKED** | prior audit |
| X5 | Pushing/tagging requires approval | Work remains local on `competitive/3.2.0` | git state |
| X6 | Redis is a paid/shared dependency requiring approval | Distributed rate limiting deferred | `10_SECURITY_AND_PRIVACY_REMEDIATION.md` |

## 2. Product capabilities not built (internal gaps)

| # | Gap | Competitive impact |
|---|---|---|
| P1 | Ranked "recommended jobs" feed / daily queue | High — Jobright's central experience; per-job matching exists but no prioritized feed |
| P2 | Dedicated Interview Preparation workspace (STAR, mock interview, checklist) | High |
| P3 | Dedicated AI Career Assistant page over authenticated data | High |
| P4 | Job alerts digest scheduler with idempotency | Medium |
| P5 | Side-by-side resume diff + factual consistency checker | Medium |
| P6 | Job provenance surfaced in UI (first discovered / last verified) | Medium |
| P7 | Cross-source fuzzy deduplication | Medium |
| P8 | Application analytics: stage duration, source performance | Low |
| P9 | Extension conflict handling/last-synced/retry | Low |
| P10 | Real ATS adapter validation | Medium (external) |

## 3. Technical limitations

- Local AI CPU latency: ~175 s per cover letter (`qwen2.5:3b`).
- Search uses `ILIKE` scans; `pg_trgm` index not implemented.
- CSP `'unsafe-inline'`; per-process rate limiting; OpenAPI exposed; no MFA.
- Container auto-migration guard remains proposed, not wired.
- Extension sync overwrites local profile entities from backend on each sync (no conflict policy).

## 4. Things deliberately not done

- No auto-submission of applications (product rule).
- No paid AI provider, no cloud resources, no deployment, no push.
- No fabricated jobs, scores, metrics or provider support.

## 5. Classification

| Class | Items |
|---|---|
| Blocked by external access | X1–X6 |
| Not built (internal) | P1–P9, X6-dependent hardening |
| Deliberate policy | no auto-submit, no paid AI, human approval |

## 6. Verdict

The local product is functional; competitiveness is limited more by **unbuilt UX modules and external validation access** than by missing core engines.
