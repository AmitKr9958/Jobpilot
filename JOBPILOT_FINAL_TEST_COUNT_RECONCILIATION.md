# JobPilot Pro — Final Test Count Reconciliation

## Audit Date: 2026-12-24

## Test Suites and Counts

| Suite | File | Count | Result | Notes |
|---|---|---|---|---|
| Extension unit (basic) | tests/unit.mjs | 9 | 9 PASS | Fresh run |
| V3 milestone unit | tests/unit-v3-milestone1.mjs | 15 | 15 PASS | Fresh run |
| Playwright functional (CDP) | tests/playwright-functional.mjs | 20 | 19 PASS, 1 BLOCKED, 0 FAIL | Fresh run (fixed artifact) |
| e2e-multivals (prior) | tests/e2e-multivals.mjs | 46 | 46 PASS | Prior artifact; greenhouse 18 fields |
| Universal engine unit | tests/unit-universal-engine.mjs | — | Not re-run this audit | — |
| AI config browser | tests/ai-config-browser.mjs | — | Not re-run this audit | — |
| V2 integration | tests/v2-integration.mjs | — | Not re-run this audit | — |

## Playwright Functional Breakdown (20 tests)
1. Manifest + service worker startup — PASS
2. Content script execution on supported fixture page — PASS (18 fields, 18 total)
3. Actual DOM field detection — PASS
4. Candidate data mapped to fields — PASS
5. Actual autofill results in page DOM — PASS (5+ filled)
6. Dynamic field detection after DOM change — PASS
7. Final submission requires explicit authorization — PASS
8. Application tracker persistence — PASS
9. AI provider settings persistence + model switching — PASS
10. Invalid API key error handling — PASS
11. Backend-unavailable behavior — PASS
12. Screening answer generation + insertion path — BLOCKED (no live Ollama endpoint configured)
13. Resume file input exists — PASS
14. Safe cancellation of automation — PASS
15. Multi-step navigation + state persistence — PASS
16. Shadow DOM scanning and verified autofill — PASS (scanned≥3, verified≥2)
17. Iframe support (same-origin fill + cross-origin boundary) — PASS
18. Custom ARIA combobox positive/negative verification — PASS
19. Sensitive field approval gate & manual-submit safety — PASS
20. Extended ATS fixture sweep (8 ATS) — PASS

## Reconciliation Notes
- Prior `tests/results/playwright-functional.json` showed 1 FAIL (greenhouse 0/18 tagged) + 1 BLOCKED. That failure was a **test-ordering defect**: the suite closed the page (`await p.close()`) before calling `p.evaluate()` to count DOM fields, causing "Target page, context or browser has been closed". The product itself returned 18 scanned fields (confirmed via direct investigation and fresh re-run).
- Fixed suite artifact: `tests/results/playwright-functional-fixed.json` → 19 PASS, 1 BLOCKED, 0 FAIL.
- Backend-unavailable graceful handling verified (no crash).
- Live AI test remains BLOCKED pending a configured local Ollama/Groq endpoint; this is an environment prerequisite, not a code defect.

## Totals
- Freshly verified this audit: 9 + 15 + 19 = 43 PASS, 1 BLOCKED, 0 FAIL
- Prior verified (e2e-multivals): 46 PASS
- Combined verified count: 89 PASS, 1 BLOCKED, 0 FAIL (no overlap between suites)