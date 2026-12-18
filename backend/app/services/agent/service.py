"""API-facing façade for the autonomous application agent.

Keeps the router thin and gives every endpoint a single, testable entry point.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from ... import models
from . import browser_client, eligibility, knowledge, queue, sheets, submission, worker
from .contracts import FactView, JOB_AWAITING_INPUT, JOB_READY  # noqa: F401


def _now() -> datetime:
    return datetime.now(timezone.utc)


def settings_to_dict(row: models.AgentSettings) -> Dict[str, Any]:
    return {
        "auto_submit": bool(row.auto_submit),
        "auto_submit_confirmed": bool(row.auto_submit and row.auto_submit_confirmed_at),
        "paused": bool(row.paused),
        "pause_reason": row.pause_reason,
        "emergency_stop": bool(row.emergency_stop),
        "headless": bool(row.headless),
        "ai_model": row.ai_model or os.environ.get("JOBPILOT_AGENT_MODEL", "qwen3.5:2b"),
        "ai_provider_config_id": row.ai_provider_config_id,
        "max_attempts": int(row.max_attempts or 3),
        "daily_submission_limit": int(row.daily_submission_limit or 25),
        "browser_timeout_seconds": int(row.browser_timeout_seconds or 120),
        "sheets_enabled": bool(row.sheets_enabled),
        "sheets_spreadsheet_id": row.sheets_spreadsheet_id,
        "sheets_tab": row.sheets_tab or "Sheet1",
        "sheets_last_sync_at": row.sheets_last_sync_at.isoformat() if row.sheets_last_sync_at else None,
        "sheets_last_error": row.sheets_last_error,
    }


def agent_status(db: Session, user_id: int) -> Dict[str, Any]:
    settings_row = queue.get_settings(db, user_id)
    health = browser_client.BrowserClient().health()
    browser_payload = {
        "healthy": bool(health.get("healthy")),
        "url": health.get("url") or os.environ.get("JOBPILOT_BROWSER_URL") or "http://127.0.0.1:8791",
        "mode": "online" if health.get("healthy") else "offline",
        "error": health.get("error"),
        "chrome_available": bool(health.get("chrome_available", health.get("chrome"))),
        "playwright": health.get("playwright"),
    }

    sheets_status = None
    try:
        sheets_status = sheets.status(db, user_id)
    except NotImplementedError:
        from .contracts import SheetsStatus

        sheets_status = SheetsStatus(
            configured=bool(settings_row.sheets_spreadsheet_id),
            connected=False,
            spreadsheet_id=settings_row.sheets_spreadsheet_id,
            tab=settings_row.sheets_tab,
            last_sync_at=settings_row.sheets_last_sync_at,
            last_error="Google Sheets integration is not available in this build",
            mode="unconfigured",
        )
    except Exception as exc:  # noqa: BLE001 - status must never 500 the dashboard
        from .contracts import SheetsStatus

        sheets_status = SheetsStatus(
            configured=bool(settings_row.sheets_spreadsheet_id),
            connected=False,
            spreadsheet_id=settings_row.sheets_spreadsheet_id,
            tab=settings_row.sheets_tab,
            last_sync_at=settings_row.sheets_last_sync_at,
            last_error=f"{type(exc).__name__}: {exc}"[:500],
            mode="unconfigured",
        )

    ai_model = settings_row.ai_model or os.environ.get("JOBPILOT_AGENT_MODEL", "qwen3.5:2b")
    ai_provider_name = None
    ai_available = False
    ai_detail = None
    try:
        from ... import models as _models

        provider_query = db.query(_models.AIProviderConfig).filter(
            _models.AIProviderConfig.user_id == user_id,
            _models.AIProviderConfig.is_deleted != True,  # noqa: E712
            _models.AIProviderConfig.enabled == True,  # noqa: E712
        )
        if settings_row.ai_provider_config_id:
            provider = provider_query.filter(
                _models.AIProviderConfig.id == settings_row.ai_provider_config_id
            ).first()
        else:
            provider = provider_query.order_by(
                _models.AIProviderConfig.is_default.desc(), _models.AIProviderConfig.id.asc()
            ).first()
        if provider is not None:
            ai_provider_name = provider.name
            ai_available = True
            ai_detail = f"{provider.kind} endpoint configured"
        else:
            ai_detail = "No AI provider configured; deterministic answers only"
    except Exception as exc:  # noqa: BLE001
        ai_detail = f"{type(exc).__name__}"

    return {
        "worker": worker.worker_status(db, user_id),
        "sheets": sheets_status.to_dict(),
        "browser": browser_payload,
        "ai": {
            "model": ai_model,
            "provider": ai_provider_name,
            "available": ai_available,
            "detail": ai_detail,
        },
        "stats": queue.stats(db, user_id),
        "settings": settings_to_dict(settings_row),
    }


def update_settings(db: Session, user_id: int, payload: Dict[str, Any]) -> models.AgentSettings:
    row = queue.get_settings(db, user_id)
    allowed_bools = {"auto_submit", "headless", "sheets_enabled"}
    allowed_ints = {"max_attempts", "daily_submission_limit", "browser_timeout_seconds"}
    for key in allowed_bools:
        if key in payload and payload[key] is not None:
            if key == "auto_submit":
                enabled = bool(payload[key])
                # Record the deliberate opt-in. Clearing it on disable means a
                # later restore of this row cannot silently re-enable submission.
                row.auto_submit = enabled
                row.auto_submit_confirmed_at = _now() if enabled else None
            else:
                setattr(row, key, bool(payload[key]))
    for key in allowed_ints:
        if key in payload and payload[key] is not None:
            value = int(payload[key])
            if key == "max_attempts":
                value = min(max(value, 1), 10)
            elif key == "daily_submission_limit":
                value = min(max(value, 1), 200)
            elif key == "browser_timeout_seconds":
                value = min(max(value, 30), 600)
            setattr(row, key, value)
    if payload.get("ai_model") is not None:
        row.ai_model = str(payload["ai_model"]).strip()[:128] or None
    if payload.get("ai_provider_config_id") is not None:
        row.ai_provider_config_id = int(payload["ai_provider_config_id"])
    if payload.get("sheets_tab") is not None:
        row.sheets_tab = str(payload["sheets_tab"]).strip()[:128] or "Sheet1"
    if payload.get("sheets_spreadsheet_id") is not None:
        row.sheets_spreadsheet_id = str(payload["sheets_spreadsheet_id"]).strip()[:256] or None
    row.updated_at = _now()
    db.flush()
    return row


def job_to_dict(job: models.AgentJob) -> Dict[str, Any]:
    return {
        "id": job.id,
        "source": job.source,
        "external_job_id": job.external_job_id,
        "company": job.company,
        "title": job.title,
        "url": job.url,
        "location": job.location,
        "employment_type": job.employment_type,
        "salary_range": job.salary_range,
        "priority": job.priority,
        "status": job.status,
        "match_score": job.match_score,
        "match_reason": job.match_reason,
        "attempts": job.attempts,
        "last_error": job.last_error,
        "application_reference": job.application_reference,
        "last_processed_at": job.last_processed_at.isoformat() if job.last_processed_at else None,
        "created_at": job.created_at.isoformat() if job.created_at else None,
    }


def application_to_dict(
    application: models.AgentApplication,
    job: Optional[models.AgentJob] = None,
) -> Dict[str, Any]:
    payload = {
        "id": application.id,
        "agent_job_id": application.agent_job_id,
        "status": application.status,
        "ats_platform": application.ats_platform,
        "ats_confidence": application.ats_confidence,
        "current_url": application.current_url,
        "confirmation_reference": application.confirmation_reference,
        "confirmation_text": application.confirmation_text,
        "evidence_path": application.evidence_path,
        "submitted_at": application.submitted_at.isoformat() if application.submitted_at else None,
        "error_details": application.error_details,
        "created_at": application.created_at.isoformat() if application.created_at else None,
        "updated_at": application.updated_at.isoformat() if application.updated_at else None,
    }
    if job is not None:
        payload["job"] = {
            "id": job.id,
            "company": job.company,
            "title": job.title,
            "url": job.url,
            "location": job.location,
        }
    return payload


def list_applications(db: Session, user_id: int, limit: int = 100) -> List[Dict[str, Any]]:
    rows = (
        db.query(models.AgentApplication)
        .filter(models.AgentApplication.user_id == user_id)
        .order_by(models.AgentApplication.id.desc())
        .limit(min(max(limit, 1), 500))
        .all()
    )
    job_ids = {row.agent_job_id for row in rows}
    jobs = {
        job.id: job
        for job in db.query(models.AgentJob).filter(models.AgentJob.id.in_(job_ids)).all()
    } if job_ids else {}
    return [application_to_dict(row, jobs.get(row.agent_job_id)) for row in rows]


def application_detail(db: Session, user_id: int, application_id: int) -> Dict[str, Any]:
    application = (
        db.query(models.AgentApplication)
        .filter(
            models.AgentApplication.id == application_id,
            models.AgentApplication.user_id == user_id,
        )
        .first()
    )
    if application is None:
        raise LookupError("Application not found")
    job = (
        db.query(models.AgentJob)
        .filter(models.AgentJob.id == application.agent_job_id)
        .first()
    )
    attempts = (
        db.query(models.AgentAttempt)
        .filter(models.AgentAttempt.application_id == application.id)
        .order_by(models.AgentAttempt.id.asc())
        .all()
    )
    questions = (
        db.query(models.AgentQuestion)
        .filter(models.AgentQuestion.application_id == application.id)
        .order_by(models.AgentQuestion.id.asc())
        .all()
    )
    answers = (
        db.query(models.AgentAnswer)
        .filter(models.AgentAnswer.question_id.in_([q.id for q in questions]))
        .all()
    ) if questions else []
    missing = (
        db.query(models.AgentMissingInfo)
        .filter(models.AgentMissingInfo.application_id == application.id)
        .order_by(models.AgentMissingInfo.id.asc())
        .all()
    )
    answer_by_question = {answer.question_id: answer for answer in answers}
    return {
        "application": application_to_dict(application, job),
        "job": job_to_dict(job) if job else None,
        "attempts": [
            {
                "id": row.id,
                "attempt_no": row.attempt_no,
                "action": row.action,
                "result": row.result,
                "error": row.error,
                "started_at": row.started_at.isoformat() if row.started_at else None,
                "finished_at": row.finished_at.isoformat() if row.finished_at else None,
            }
            for row in attempts
        ],
        "questions": [
            {
                "id": row.id,
                "question_text": row.question_text,
                "label": row.label,
                "field_type": row.field_type,
                "required": bool(row.required),
                "category": row.category,
                "answer": (
                    {
                        "id": answer_by_question[row.id].id,
                        "answer_text": answer_by_question[row.id].answer_text,
                        "status": answer_by_question[row.id].status,
                        "generated_by": answer_by_question[row.id].generated_by,
                        "confidence": answer_by_question[row.id].confidence,
                        "approved_by_user": bool(answer_by_question[row.id].approved_by_user),
                    }
                    if row.id in answer_by_question
                    else None
                ),
            }
            for row in questions
        ],
        "answers": [
            {
                "question_id": row.question_id,
                "answer_text": row.answer_text,
                "status": row.status,
                "generated_by": row.generated_by,
                "model": row.model,
                "confidence": row.confidence,
                "approved_by_user": bool(row.approved_by_user),
            }
            for row in answers
        ],
        "missing": [
            {
                "id": row.id,
                "question_text": row.question_text,
                "reason": row.reason,
                "resolved": bool(row.resolved),
                "created_at": row.created_at.isoformat() if row.created_at else None,
            }
            for row in missing
        ],
    }


def missing_info_list(db: Session, user_id: int, *, resolved: Optional[bool] = False, limit: int = 100) -> List[Dict[str, Any]]:
    query = db.query(models.AgentMissingInfo).filter(models.AgentMissingInfo.user_id == user_id)
    if resolved is not None:
        query = query.filter(models.AgentMissingInfo.resolved == resolved)
    rows = query.order_by(models.AgentMissingInfo.id.desc()).limit(min(max(limit, 1), 500)).all()
    return [
        {
            "id": row.id,
            "question_text": row.question_text,
            "reason": row.reason,
            "application_id": row.application_id,
            "question_id": row.question_id,
            "resolved": bool(row.resolved),
            "resolution_answer": row.resolution_answer,
            "resolved_at": row.resolved_at.isoformat() if row.resolved_at else None,
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
        for row in rows
    ]


def resolve_missing_info(
    db: Session,
    user_id: int,
    missing_id: int,
    *,
    answer: str,
    approve_as_fact: bool = False,
) -> Dict[str, Any]:
    row = (
        db.query(models.AgentMissingInfo)
        .filter(
            models.AgentMissingInfo.id == missing_id,
            models.AgentMissingInfo.user_id == user_id,
        )
        .first()
    )
    if row is None:
        raise LookupError("Missing-information entry not found")
    text = (answer or "").strip()
    if not text:
        raise ValueError("Answer cannot be empty")
    row.resolved = True
    row.resolution_answer = text[:8000]
    row.resolved_at = _now()

    fact_id = None
    if row.question_id:
        question = (
            db.query(models.AgentQuestion)
            .filter(models.AgentQuestion.id == row.question_id, models.AgentQuestion.user_id == user_id)
            .first()
        )
        if question is not None:
            answer_row = (
                db.query(models.AgentAnswer)
                .filter(models.AgentAnswer.question_id == question.id)
                .first()
            )
            if answer_row is None:
                answer_row = models.AgentAnswer(user_id=user_id, question_id=question.id)
                db.add(answer_row)
            answer_row.answer_text = text[:8000]
            answer_row.status = "approved"
            answer_row.generated_by = "user"
            answer_row.approved_by_user = True
            answer_row.approved_at = _now()
            db.flush()

    if approve_as_fact:
        try:
            category = "screening_answers"
            key = f"qa_{missing_id}"
            from .contracts import FACT_USER_APPROVED, FactDraft

            fact = knowledge.upsert_fact(
                db,
                user_id,
                FactDraft(
                    category=category,
                    key=key,
                    value=text,
                    display_value=text,
                    status=FACT_USER_APPROVED,
                    source_document="user_answer",
                    provenance={"missing_info_id": missing_id},
                ),
            )
            fact_id = fact.id
        except Exception:  # noqa: BLE001 - resolving must still succeed
            fact_id = None
    db.flush()
    return {"resolved": True, "fact_id": fact_id}


def knowledge_list(
    db: Session,
    user_id: int,
    *,
    category: Optional[str] = None,
    status: Optional[str] = None,
) -> List[Dict[str, Any]]:
    facts = knowledge.list_facts(
        db, user_id, category=category, statuses=[status] if status else None
    )
    return [fact.to_dict() for fact in facts]


def activity_list(db: Session, user_id: int, limit: int = 50) -> List[Dict[str, Any]]:
    rows = (
        db.query(models.AgentActivity)
        .filter(models.AgentActivity.user_id == user_id)
        .order_by(models.AgentActivity.id.desc())
        .limit(min(max(limit, 1), 500))
        .all()
    )
    return [
        {
            "id": row.id,
            "level": row.level,
            "event": row.event,
            "message": row.message,
            "agent_job_id": row.agent_job_id,
            "application_id": row.application_id,
            "created_at": row.created_at.isoformat() if row.created_at else None,
            "detail": json.loads(row.detail_json) if row.detail_json else None,
        }
        for row in rows
    ]


def run_once(db: Session, user_id: int, *, ai_call=None) -> Dict[str, Any]:
    return worker.run_once(db, user_id, ai_call=ai_call)


# ---------------------------------------------------------------------------
# Worker process control (start/stop of the background Python worker)
# ---------------------------------------------------------------------------
def worker_script_path() -> Path:
    return Path(__file__).resolve().parents[3] / "_agent_worker.py"


def start_worker_process(db: Session, user_id: int) -> Dict[str, Any]:
    """Spawn the detached worker process and register its run row."""
    try:
        run = worker.start_run(db, user_id, pid=None)
    except RuntimeError as exc:
        return {"started": False, "detail": str(exc), "worker": worker.worker_status(db, user_id)}
    script = worker_script_path()
    if not script.is_file():
        run.status = "stopped"
        db.flush()
        return {"started": False, "detail": f"Worker script missing: {script}", "worker": worker.worker_status(db, user_id)}
    log_dir = Path(__file__).resolve().parents[3] / "tmp" / "agent-worker"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = open(log_dir / f"worker-{run.worker_id}.log", "ab", buffering=0)
    env = dict(os.environ)
    env.setdefault("JOBPILOT_AGENT_MODEL", os.environ.get("JOBPILOT_AGENT_MODEL", "qwen3.5:2b"))
    creationflags = 0
    if os.name == "nt":
        creationflags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
    process = subprocess.Popen(  # noqa: S603 - fixed local script path
        [sys.executable, str(script), "--user-id", str(user_id), "--worker-id", run.worker_id],
        cwd=str(Path(__file__).resolve().parents[3]),
        env=env,
        stdout=log_file,
        stderr=subprocess.STDOUT,
        creationflags=creationflags,
        close_fds=True,
    )
    run.pid = process.pid
    db.flush()
    submission.record_activity(
        db, user_id, "worker_started", f"Worker {run.worker_id} started (pid {process.pid})"
    )
    return {"started": True, "worker": worker.worker_status(db, user_id)}
