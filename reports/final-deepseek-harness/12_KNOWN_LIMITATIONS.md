# 12 - KNOWN LIMITATIONS

**Phase J.** Honest boundaries of this local verification. None is hidden or presented as passing.

---

## 1. Environment-bound (cannot be validated locally)

| # | Limitation | Why | Impact |
|---|---|---|---|
| L1 | **Real third-party ATS pages** were not tested (detection/autofill on Greenhouse, Lever, Workday, etc.) | No authorized sandbox and automation against live employer sites is out of scope; a local mock career page was used instead | Extension logic is validated, but site-specific adapters may need field mapping fixes per ATS |
| L2 | **Live remote job-provider discovery** was not exercised against external providers | Provider uptime/credentials and terms; the registry contains 54 previously ingested jobs | `/jobs/discover` honestly reports unavailable sources; no fabricated jobs |
| L3 | **Hosted/staging validation** | Render unresponsive, no Neon staging database, no authorized frontend host, no cloud credentials, deployment not approved | Staging remains **NOT DEPLOYED - AUTHORIZATION AND INFRASTRUCTURE BLOCKED** |
| L4 | **Real application submission** | Prohibited by policy; never performed | The product intentionally requires a human to submit on the employer page |

## 2. Product / integration limitations

| # | Limitation | Detail | Mitigation |
|---|---|---|---|
| L5 | Extension backend sync imports identity/contact but not skills/experience | Autofill filled 6 identity/contact fields; skills/experience must be entered in the extension profile editor | Web app owns the full profile; a future patch can import skills/experience |
| L6 | Extension background auto-score falls back to neutral 50 when no AI model is reachable | Deterministic `MATCH_SCORE` remains fully explainable (12 factors, skills, reasons) | Use the explainable matcher; enable local AI for AI scores |
| L7 | Multi-step real application forms | Step detector and review UI exist; only single-page mock validated | Manual review remains required; no auto-submit |
| L8 | Local AI is CPU-bound (~175 s for one cover letter with `qwen2.5:3b`) | Hardware limit | Optional feature; deterministic workflows unaffected |
| L9 | AI-generated content is a draft | Letter contains generic phrasing/placeholders in one sample | User must review/edit before use (by design) |

## 3. Security/operations limitations (known, non-critical locally)

| # | Limitation | Classification |
|---|---|---|
| L10 | Rate limiting is per-process (no Redis) | Medium; production blocker for multi-worker |
| L11 | CSP allows `'unsafe-inline'` | Low; no injection sink found |
| L12 | OpenAPI/Swagger exposed | Low; restrict in production |
| L13 | No MFA | Low; optional hardening |
| L14 | Container auto-runs migrations without the proposed fail-closed guard | Known; guard proposed, not wired; local DB verified before use |
| L15 | Test credentials in test fixtures | Informational; test databases only |

## 4. Performance limitations

| # | Limitation | Classification |
|---|---|---|
| L16 | Job search uses `ILIKE` sequential scans | Production scaling item; add `pg_trgm`/full-text |
| L17 | Dashboard cold load can be multi-second due to optional companion probes | UX optimisation |
| L18 | ~400 KB charting bundle in shared JS | Optimisation |

## 5. Not applicable

- Microsoft Edge/Safari/Firefox compatibility - Chrome is the only supported target by design.
- CSRF/cookie flags - bearer token in `sessionStorage`, no cookies.

## 6. Verdict

These limitations are documented and do not invalidate the verified local workflows. They do prevent an unconditional "A" verdict: external integrations (real ATS, live discovery) and hosted staging remain unverified.
