# 08 — DEFECTS FOUND AND FIXED

| # | Severity | Defect | Root cause | Fix | Verification |
|---|---|---|---|---|---|
| D1 | **Critical** | Cover letter described senior candidate as “recent graduate” | Prompt omitted structured experience/education; no seniority constraint | Facts-rich prompt + anti-fabrication rules + runtime guard (retry → template fallback) | 4 unit tests; regenerated letters factual |
| D2 | High | Cover letter omitted company name for one job | Prompt did not require company mention | Explicit company/role rule | Both letters mention company |
| D3 | Test | Sections returned as `body.sections`, harness read `body.items` | Wrong response key | Harness fixed | Sections extracted (5) |
| D4 | Test | Application create 422 | invalid status enum `"saved"` (API expects `"Saved"`) | Harness fixed; product behaviour unchanged (web E2E passes) | n/a |
| D5 | Test | Extension detection check raced async storage | fixed wait | poll up to 10 s (assertion unchanged) | 23/23 twice |
| D6 | Product (earlier in this phase) | Dashboard preview scored 100 jobs for `limit=3`, causing timeouts | Endpoint ignored limit while scoring | bounded `scan` parameter; preview uses scan=25 | web E2E 32/32 twice |

No assertion was weakened; no failure was hidden.
