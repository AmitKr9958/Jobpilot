"""Interviews router."""

from __future__ import annotations

import json
import re
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import models, schemas, services
from ..core import dependency
from ..db.session import get_db

router = APIRouter(prefix="", tags=["Interviews"])


@router.get("", response_model=List[schemas.InterviewRecordRead])
def list_interviews(current: dict = Depends(dependency.get_current_user), db: Session = Depends(get_db)):
    return services.interview_list_by_user(db, current["user"].id)


@router.post("", response_model=schemas.InterviewRecordRead, status_code=status.HTTP_201_CREATED)
def create_interview(payload: schemas.InterviewRecordCreate, current: dict = Depends(dependency.get_current_user), db: Session = Depends(get_db)):
    job = services.job.get_by_id(db, payload.job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    if payload.application_id is not None:
        app_row = services.application_get_by_id(db, current["user"].id, payload.application_id)
        if app_row is None:
            raise HTTPException(status_code=404, detail="Application not found")
        if app_row.job_id != payload.job_id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Application does not belong to the specified job_id",
            )
    item = services.interview_create(db, current["user"].id, payload)
    db.commit()
    db.refresh(item)
    return item


@router.patch("/{interview_id}", response_model=schemas.InterviewRecordRead)
def update_interview(
    interview_id: int,
    payload: schemas.InterviewRecordUpdate,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    item = services.interview_get_by_id(db, current["user"].id, interview_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Interview not found")
    services.interview_update(db, item, payload)
    db.commit()
    db.refresh(item)
    return item


@router.delete("/{interview_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_interview(
    interview_id: int,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    item = services.interview_get_by_id(db, current["user"].id, interview_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Interview not found")
    item.soft_delete()
    db.commit()
    return None

# ---------------------------------------------------------------------------
# Mock interview (persisted in interview_records; no schema migration needed)
# ---------------------------------------------------------------------------

class MockStartIn(BaseModel):
    job_title: str = Field(min_length=2, max_length=200)
    job_description: str = ""
    difficulty: str = Field(default="medium", pattern="^(easy|medium|hard)$")
    interview_type: str = Field(default="mixed", pattern="^(technical|behavioral|mixed)$")


class MockAnswerIn(BaseModel):
    question_index: int = Field(ge=0)
    answer: str = Field(min_length=1, max_length=8000)


class MockSessionOut(BaseModel):
    id: int
    job_title: str
    difficulty: str
    interview_type: str
    status: str
    questions: List[str]
    answers: List[str]
    report: Optional[dict] = None


def _extract_keywords(text: str) -> List[str]:
    words = re.findall(r"[A-Za-z][A-Za-z0-9+#.-]{2,}", text or "")
    stop = {
        "the", "and", "with", "for", "you", "your", "are", "will", "have", "has",
        "that", "this", "from", "our", "who", "what", "when", "where", "how", "not",
        "can", "all", "any", "may", "use", "using", "work", "team", "role", "job",
        "experience", "years", "skills", "ability", "strong", "must", "plus",
    }
    seen: List[str] = []
    for word in words:
        key = word.lower()
        if key not in stop and key not in seen:
            seen.append(key)
    return seen


def _build_questions(job_title: str, job_description: str, interview_type: str) -> List[str]:
    keywords = _extract_keywords(f"{job_title} {job_description}")[:8]
    questions: List[str] = []
    if interview_type in {"technical", "mixed"}:
        for keyword in keywords[:4]:
            questions.append(f"Walk through a project where you used {keyword}. What was your specific contribution and outcome?")
        questions.append(f"How would you design a solution for the most complex requirement in the {job_title} role?")
    if interview_type in {"behavioral", "mixed"}:
        questions.extend([
            "Tell me about a time you disagreed with a stakeholder. How did you resolve it?",
            "Describe a situation where you had to learn a new technology quickly. What did you do?",
            f"Why are you interested in the {job_title} role, and how does your verified experience fit?",
        ])
    questions.append(f"What questions do you have about the {job_title} role and its success measures?")
    return questions[:8]


def _mock_notes(item) -> dict:
    try:
        payload = json.loads(item.notes or "{}")
        return payload if isinstance(payload, dict) else {}
    except (TypeError, ValueError):
        return {}


def _load_mock(db: Session, user_id: int, session_id: int):
    item = services.interview_get_by_id(db, user_id, session_id)
    if item is None or item.stage != "mock_interview":
        raise HTTPException(status_code=404, detail="Mock interview session not found")
    return item


def _score_answer(answer: str, keywords: List[str]) -> dict:
    text = (answer or "").lower()
    words = re.findall(r"[a-z0-9+#.-]{2,}", text)
    overlap = sum(1 for keyword in keywords if keyword in text)
    relevance = min(100.0, 25.0 + overlap * 15.0) if keywords else 60.0
    star_hits = sum(1 for marker in ("situation", "task", "action", "result") if marker in text)
    structure = min(100.0, 30.0 + star_hits * 20.0)
    completeness = min(100.0, len(words) * 2.5)
    score = round(0.45 * relevance + 0.30 * structure + 0.25 * completeness, 1)
    feedback: List[str] = []
    if overlap == 0:
        feedback.append("Connect the answer to the role's required skills and tools.")
    if star_hits < 2:
        feedback.append("Use the STAR structure (Situation, Task, Action, Result) explicitly.")
    if len(words) < 40:
        feedback.append("Add concrete detail: context, your action, and a measurable outcome.")
    if len(words) > 120:
        feedback.append("Tighten the answer; keep the strongest example and trim repetition.")
    if not feedback:
        feedback.append("Good specificity and structure. Keep the evidence tied to your real experience.")
    return {
        "relevance": round(relevance, 1),
        "structure": round(structure, 1),
        "completeness": round(completeness, 1),
        "score": score,
        "feedback": feedback,
    }


@router.post("/mock/start", response_model=MockSessionOut, status_code=status.HTTP_201_CREATED)
def start_mock_interview(
    payload: MockStartIn,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    questions = _build_questions(payload.job_title, payload.job_description, payload.interview_type)
    item = models.InterviewRecord(
        user_id=current["user"].id,
        stage="mock_interview",
        status="in_progress",
    )
    db.add(item)
    db.flush()
    notes = {
        "kind": "mock_interview",
        "job_title": payload.job_title,
        "difficulty": payload.difficulty,
        "interview_type": payload.interview_type,
        "questions": questions,
        "answers": ["" for _ in questions],
        "report": None,
    }
    item.notes = json.dumps(notes)
    db.commit()
    db.refresh(item)
    return {
        "id": item.id,
        "job_title": payload.job_title,
        "difficulty": payload.difficulty,
        "interview_type": payload.interview_type,
        "status": item.status,
        "questions": questions,
        "answers": notes["answers"],
    }


@router.get("/mock/{session_id}", response_model=MockSessionOut)
def get_mock_interview(
    session_id: int,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    item = _load_mock(db, current["user"].id, session_id)
    notes = _mock_notes(item)
    return {
        "id": item.id,
        "job_title": notes.get("job_title", ""),
        "difficulty": notes.get("difficulty", "medium"),
        "interview_type": notes.get("interview_type", "mixed"),
        "status": item.status,
        "questions": notes.get("questions", []),
        "answers": notes.get("answers", []),
        "report": notes.get("report"),
    }


@router.post("/mock/{session_id}/answer", response_model=MockSessionOut)
def answer_mock_question(
    session_id: int,
    payload: MockAnswerIn,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    item = _load_mock(db, current["user"].id, session_id)
    notes = _mock_notes(item)
    questions = notes.get("questions", [])
    if payload.question_index >= len(questions):
        raise HTTPException(status_code=422, detail="question_index out of range")
    answers = notes.get("answers") or ["" for _ in questions]
    answers[payload.question_index] = payload.answer
    notes["answers"] = answers
    item.notes = json.dumps(notes)
    db.commit()
    return {
        "id": item.id,
        "job_title": notes.get("job_title", ""),
        "difficulty": notes.get("difficulty", "medium"),
        "interview_type": notes.get("interview_type", "mixed"),
        "status": item.status,
        "questions": questions,
        "answers": answers,
        "report": notes.get("report"),
    }


@router.post("/mock/{session_id}/complete", response_model=MockSessionOut)
def complete_mock_interview(
    session_id: int,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    item = _load_mock(db, current["user"].id, session_id)
    notes = _mock_notes(item)
    questions = notes.get("questions", [])
    answers = notes.get("answers") or []
    keywords = _extract_keywords(f"{notes.get('job_title', '')} {' '.join(questions)}")
    per_answer = [
        _score_answer(answers[index] if index < len(answers) else "", keywords)
        for index in range(len(questions))
    ]
    answered = [score for score, answer in zip(per_answer, answers) if answer]
    overall = round(sum(score["score"] for score in answered) / len(answered), 1) if answered else 0.0
    suggestions = sorted({line for score in answered for line in score["feedback"]})[:6]
    report = {
        "overall_score": overall,
        "answered": len(answered),
        "total": len(questions),
        "per_question": per_answer,
        "suggestions": suggestions,
        "provider": "deterministic",
        "note": "Deterministic rubric based on keyword relevance, STAR structure and completeness. It is not a verified technical correctness judgement.",
    }
    notes["report"] = report
    item.notes = json.dumps(notes)
    item.status = "completed"
    db.commit()
    return {
        "id": item.id,
        "job_title": notes.get("job_title", ""),
        "difficulty": notes.get("difficulty", "medium"),
        "interview_type": notes.get("interview_type", "mixed"),
        "status": item.status,
        "questions": questions,
        "answers": answers,
        "report": report,
    }