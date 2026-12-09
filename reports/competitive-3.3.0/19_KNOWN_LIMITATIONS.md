# 19 — KNOWN LIMITATIONS AND BLOCKERS

## External / authorization blocked

| Item | Status |
|---|---|
| Staging deployment | **NOT DEPLOYED — CLOUD ACCESS AND EXPLICIT AUTHORIZATION STILL REQUIRED** |
| Real third-party ATS validation | External permission required |
| Live job-provider discovery | Credentials/authorization required |
| Redis shared rate limiting | Paid/shared dependency; approval required |
| Email delivery | No authorized SMTP/integration |

## Not implemented (internal)

| Item | Impact |
|---|---|
| Nonce/hash CSP for static pages | Security hardening incomplete (medium) |
| MFA (TOTP + recovery) | Optional feature missing |
| Job-alert digest scheduler | P1 missing |
| Mock interview workflow | P2 missing |
| Résumé comparison UI | Backend only |
| pg_trgm indexes + benchmarks | P2 missing |
| Extension cross-provider ATS validation | External |

## Known behaviour / caveats

- Dedupe precision measured on a small labelled set (8 pairs), not production volume.
- Résumé comparison is section-level text diff, not visual PDF/DOCX fidelity.
- `GET /jobs/recommended` computes up to 100 matches per request; performance not benchmarked at scale.
- Rate limiting is process-local unless Redis is configured.
- Local AI is CPU-bound (~175 s per long generation).

## Deliberate safety choices

- No auto-merge of duplicate jobs, no auto-submit, no auto-accept of AI résumé edits.
- No paid AI or cloud resource was activated.
