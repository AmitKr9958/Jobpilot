# 09 — FINAL REGRESSION AND RELEASE ARTIFACTS

## Consecutive final regressions (after the AI fix)

| Suite | Run 1 | Run 2 | Exit |
|---|---|---|---|
| Backend pytest | **178 passed / 0 failed / 5 skipped** | **178 / 0 / 5** | 0 / 0 |
| Web E2E (Chrome, hash CSP) | **32/32** | **32/32** | 0 / 0 |
| Extension E2E (MV3 3.4.0) | **23/23** | **23/23** | 0 / 0 |
| AI guard tests | 4/4 | — | 0 |
| Targeted tailoring recheck | 4/4 (no new metrics, master intact) | — | 0 |
| Targeted cover-letter recheck | 2/2 letters factual, company mentioned | — | 0 |

Windows: backend 17:43:55–17:47:20; web 17:47:52–17:49:02; extension 17:49:02–17:49:49.

## Artifacts (commit `0eaae30`)

| Artifact | SHA-256 | Size |
|---|---|---|
| `releases/jobpilot-pro-3.4.0-real-world-acceptance-source.zip` | `42fbce1625df345b6b84935c1f6e5edd4bc73c844fdb48f73b0cac67ffe1f0c5` | 2,879,258 B |
| `releases/ai-jobpilot-pro-v3.4.0-real-world-acceptance-extension.zip` | `578b69e03024812199784e4580434b7eb2e1709820d33244b80ca7ba083ac2f1` | 370,616 B |

Source rebuilt once more after this report; `.sha256` is authoritative.

## Scans

810 entries; only `.env.example` placeholders; 0 databases/tmp/node_modules; 0 private/API key hits; extension manifest **3.4.0**, 15 entries.

## Preservation

All 3.1.1, 3.2.0, 3.3.0, 3.4.0 candidate/final artifacts and tag `v3.1.1` re-verified unchanged. Rollback: branch `final/production-readiness` @ `858b9c5` (pre-fix), or checkout any earlier commit. Nothing pushed/deployed.
