# 06 — AI MOCK INTERVIEW (P2)

## Implemented

Backend (`backend/app/api/interview_router.py`, persisted in `interview_records`, no migration needed):

| Endpoint | Behaviour |
|---|---|
| `POST /api/v1/interviews/mock/start` | role/difficulty/type → 5-8 deterministic questions, persisted session (stage `mock_interview`) |
| `GET /api/v1/interviews/mock/{id}` | session state (ownership enforced) |
| `POST /api/v1/interviews/mock/{id}/answer` | persists typed answer per question; index validated |
| `POST /api/v1/interviews/mock/{id}/complete` | deterministic rubric: keyword relevance, STAR structure, completeness; per-question score, feedback, suggestions, honest note that it is not verified technical correctness |

Frontend: `/interview/mock` page (start form, sequential questions, answer save, finish/report), linked in navigation.

## Tests

`test_mock_interview.py` — **2 passed**: full workflow (questions, answer, complete, score/feedback), ownership 404/401, bad index 422, invalid difficulty 422.

## AI behaviour

Deterministic; local Ollama is optional and never called automatically with paid providers. No AI feedback is fabricated as verified fact.

**Classification:** Implemented + Tested/Passed. Not executed: AI-generated free-form evaluation (latency), voice.
