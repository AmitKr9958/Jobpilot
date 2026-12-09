# 10 — AI MOCK INTERVIEW (P2)

## Status: NOT IMPLEMENTED — existing interview workspace v1 only

## Already present (from 3.2.0, verified)

- `/interview` page: job-specific preparation via `/api/v1/ai/interview-prep`, focus skills, STAR checklist, recorded interview rounds.
- AI is local Ollama `qwen2.5:3b`; deterministic fallback when AI is unavailable; no paid provider.

## Not implemented

- Multi-turn mock session (question -> typed answer -> feedback -> next question).
- Session persistence/history and preparation report.
- Answer scoring (relevance/structure/completeness) and improvement suggestions.
- AI-disabled mode for the mock flow specifically.

## Design

- Reuse `interview_records` (stage="mock") or add `mock_interview_sessions`/`answers` tables.
- Generate question sets with the existing interview-prep service; ask sequentially in the UI.
- Feedback constrained to the candidate's real profile; clearly labelled AI-generated; never fabricate technical facts.

## Why not shipped

Requires persistence design, new endpoints and UI plus AI-latency tests; not completed in this phase. No partial mock flow was shipped that could misrepresent AI feedback as verified.

## Classification

**Implemented:** none this phase. **Tested:** none. **Not executed:** full mock workflow. **Future:** as designed.
