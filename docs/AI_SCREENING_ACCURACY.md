# AI Screening Accuracy — JobPilot Pro 5.0

**Measured:** 2026-12-18 · **Model:** local Ollama `qwen2.5:3b` · **Scope:** screening/answer generation only
**Command:** `RUN_AI_LIVE=1 python -m pytest app/tests/test_ai_live.py app/tests/test_agent_screening.py -q`

---

## 1. Result

| Metric | Value |
|---|---|
| Screening/AI test assertions | **67 passed**, 1 skipped (live smoke) without `RUN_AI_LIVE` |
| Same suites with `RUN_AI_LIVE=1` | **71 passed**, 0 failed (4m14s) |
| Unsupported-claim (hallucination) cases | pass — invented values are rejected |
| Contradiction cases | pass — conflicting facts surface as questions |
| Missing personal facts | pass — returned as clarification, never guessed |
| Salary / work-authorisation | pass — never guessed; unknown stays a question |
| Model failure path | pass — deterministic fallback, no automatic submission |
| Paid fallback | none exist; providers carry explicit `paid` flags |

This is a **contract-assertion pass rate**, not an independent accuracy benchmark. It proves the
behaviours the suite encodes; it does not prove accuracy on unseen questions.

## 2. What the suite actually covers

- 17-category question classification (identity, experience, salary, notice, authorisation,
  education, certification, consent, legal declarations, …).
- Deterministic-first answering: facts from the approved profile are used before any model call.
- Hallucination rejection: a model answer containing a value absent from approved facts is discarded.
- Contradiction detection between answers.
- Unknown personal facts become `needs_input` rather than a fabricated answer.
- Character-limit handling and select-option matching.
- Provider failure/timeout path: deterministic draft, never a submission.

## 3. Latency

| Operation | Measured |
|---|---|
| Cold `qwen2.5:3b`, 2 tokens | **147.6 s** (CPU-only) |
| Warm model (after load) | not separately measured in this run |
| Deterministic screening answer | milliseconds (no model call) |

**Consequence:** the UI and worker must not block on the model. The architecture already runs
screening deterministically first and uses the model only for phrasing; a synchronous AI call in the
application path would be unusable on this hardware.

## 4. Honest gaps

1. **No labelled evaluation set.** Accuracy on 50–100 unseen real questions with human-verified
   answers has not been measured. The 71 assertions are behavioural, not statistical.
2. **Warm-model latency** is unmeasured; only the cold start was timed.
3. **Non-English questions** and very long descriptions are not covered.
4. **Model choice effects**: results are for `qwen2.5:3b`; larger models were not run (no GPU, and the
   brief forbids automatic large downloads).

## 5. Next measurement (planned)

Create a 30-question synthetic set with expected answers (salary, authorisation, notice, experience,
certification, why-us), run it through `/screening/{job_id}/draft-answers`, and report exact-match /
acceptable-answer / must-clarify rates. Until that exists, this document reports **behavioural
coverage**, not a precision figure.
