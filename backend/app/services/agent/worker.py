"""Sequential autonomous-agent state machine.

One job at a time (as specified). Every step is persisted so a crash can resume
safely: the queue row is claimed with a conditional update, the application row
tracks the current stage, and every action is appended to ``agent_attempts``.

The worker deliberately does **not** swallow policy failures: CAPTCHA, login
walls, missing facts and unapproved legal declarations stop the job and create a
missing-information entry for the dashboard.
"""

from __future__ import annotations

import json
import logging
import os
import re
import socket
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from ... import models
from . import eligibility, knowledge, queue, screening, submission
from .browser_client import BrowserClient, BrowserClientProtocol, BrowserError, BrowserUnavailable
from .contracts import (
    ANSWER_APPROVED,
    ANSWER_NEEDS_INPUT,
    BrowserField,
    JOB_AWAITING_INPUT,
    JOB_BLOCKED,
    JOB_FAILED,
    JOB_PENDING,
    JOB_PROCESSING,
    JOB_READY,
    JOB_SKIPPED,
    SubmissionResult,
)

logger = logging.getLogger(__name__)

STALE_AFTER_SECONDS = 30 * 60
DEFAULT_AI_MODEL = os.environ.get("JOBPILOT_AGENT_MODEL", "qwen3.5:2b")

_IDENTITY_PATTERNS: List[Tuple[str, "re.Pattern[str]"]] = [
    ("personal.first_name", re.compile(r"\b(first\s*name|given\s*name)\b", re.I)),
    ("personal.last_name", re.compile(r"\b(last\s*name|family\s*name|surname)\b", re.I)),
    ("personal.full_name", re.compile(r"\b(full\s*name|your\s*name|name)\b", re.I)),
    ("contact.email", re.compile(r"\b(e-?mail)\b", re.I)),
    ("contact.phone", re.compile(r"\b(phone|mobile|contact\s*number)\b", re.I)),
    ("personal.location", re.compile(r"\b(location|city|current\s*address)\b", re.I)),
    ("profile.linkedin_url", re.compile(r"\b(linkedin)\b", re.I)),
    ("profile.portfolio_url", re.compile(r"\b(portfolio|website|github)\b", re.I)),
]

_SKIP_FIELD_TYPES = {"file", "hidden", "submit", "button", "image"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# Settings / worker lifecycle helpers
# ---------------------------------------------------------------------------
def pause(db: Session, user_id: int, reason: Optional[str] = None) -> models.AgentSettings:
    row = queue.get_settings(db, user_id)
    row.paused = True
    row.pause_reason = (reason or "Paused by user")[:500]
    db.flush()
    return row


def resume_worker(db: Session, user_id: int) -> models.AgentSettings:
    row = queue.get_settings(db, user_id)
    row.paused = False
    row.pause_reason = None
    row.emergency_stop = False
    db.flush()
    return row


def emergency_stop(db: Session, user_id: int) -> models.AgentSettings:
    row = queue.get_settings(db, user_id)
    row.emergency_stop = True
    row.paused = True
    row.pause_reason = "Emergency stop activated"
    db.flush()
    return row


def current_run(db: Session, user_id: int) -> Optional[models.AgentWorkerRun]:
    return (
        db.query(models.AgentWorkerRun)
        .filter(
            models.AgentWorkerRun.user_id == user_id,
            models.AgentWorkerRun.is_deleted != True,  # noqa: E712
        )
        .order_by(models.AgentWorkerRun.id.desc())
        .first()
    )


def heartbeat(db: Session, run: models.AgentWorkerRun) -> None:
    run.heartbeat_at = _now()
    db.flush()


def start_run(
    db: Session, user_id: int, *, worker_id: Optional[str] = None, pid: Optional[int] = None
) -> models.AgentWorkerRun:
    """Register a worker run, superseding a crashed/stale run."""
    existing = current_run(db, user_id)
    if existing is not None and existing.status == "running":
        age = None
        if existing.heartbeat_at is not None:
            heartbeat_at = existing.heartbeat_at
            if heartbeat_at.tzinfo is None:
                heartbeat_at = heartbeat_at.replace(tzinfo=timezone.utc)
            age = (_now() - heartbeat_at).total_seconds()
        if age is None or age < 90:
            raise RuntimeError("A worker is already running for this account")
        existing.status = "crashed"
        existing.stopped_at = _now()
    run = models.AgentWorkerRun(
        user_id=user_id,
        worker_id=worker_id or uuid.uuid4().hex[:12],
        pid=pid or os.getpid(),
        hostname=socket.gethostname()[:128],
        status="running",
        heartbeat_at=_now(),
        started_at=_now(),
        config_json=json.dumps({"model": DEFAULT_AI_MODEL}),
    )
    db.add(run)
    db.flush()
    return run


def stop_run(db: Session, run: models.AgentWorkerRun) -> None:
    run.status = "stopped"
    run.stopped_at = _now()
    db.flush()


def worker_status(db: Session, user_id: int) -> Dict[str, Any]:
    run = current_run(db, user_id)
    settings_row = queue.get_settings(db, user_id)
    if run is None:
        return {
            "running": False,
            "worker_id": None,
            "pid": None,
            "paused": bool(settings_row.paused),
            "emergency_stop": bool(settings_row.emergency_stop),
            "heartbeat_age_seconds": None,
            "last_job_id": None,
            "started_at": None,
            "status": "stopped",
        }
    age = None
    if run.heartbeat_at is not None:
        heartbeat_at = run.heartbeat_at
        if heartbeat_at.tzinfo is None:
            heartbeat_at = heartbeat_at.replace(tzinfo=timezone.utc)
        age = round((_now() - heartbeat_at).total_seconds(), 1)
    running = run.status == "running" and age is not None and age < 300
    return {
        "running": running,
        "worker_id": run.worker_id,
        "pid": run.pid,
        "paused": bool(settings_row.paused),
        "emergency_stop": bool(settings_row.emergency_stop),
        "heartbeat_age_seconds": age,
        "last_job_id": run.last_job_id,
        "started_at": run.started_at,
        "status": run.status if not running else "running",
    }


# ---------------------------------------------------------------------------
# Recovery
# ---------------------------------------------------------------------------
def recover_stale(db: Session, user_id: int) -> int:
    """Return jobs/application stages abandoned by a killed worker to the queue."""
    cutoff = _now() - timedelta(seconds=STALE_AFTER_SECONDS)
    recovered = 0
    stale_jobs = (
        db.query(models.AgentJob)
        .filter(
            models.AgentJob.user_id == user_id,
            models.AgentJob.status == JOB_PROCESSING,
            models.AgentJob.last_processed_at.isnot(None),
            models.AgentJob.last_processed_at < cutoff,
        )
        .all()
    )
    for job in stale_jobs:
        job.status = JOB_PENDING
        job.last_error = "Recovered from an interrupted worker run"
        job.next_attempt_at = None
        recovered += 1
    stale_apps = (
        db.query(models.AgentApplication)
        .filter(
            models.AgentApplication.user_id == user_id,
            models.AgentApplication.status.in_(["analyzing", "filling", "submitting"]),
            models.AgentApplication.updated_at < cutoff,
        )
        .all()
    )
    for application in stale_apps:
        # 'submitting' is special: the click may have happened. Never auto-resubmit.
        application.status = (
            "unconfirmed" if application.status == "submitting" else "queued"
        )
        recovered += 1
    db.flush()
    return recovered


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _get_or_create_application(
    db: Session, user_id: int, job: models.AgentJob
) -> models.AgentApplication:
    application = (
        db.query(models.AgentApplication)
        .filter(models.AgentApplication.agent_job_id == job.id)
        .first()
    )
    if application is None:
        application = models.AgentApplication(
            user_id=user_id, agent_job_id=job.id, status="queued"
        )
        db.add(application)
        db.flush()
    return application


def _identity_values(facts: Dict[str, str]) -> Dict[str, str]:
    """Map usable facts to common application-form values."""
    out: Dict[str, str] = {}
    mapping = {
        "personal.full_name": "full_name",
        "personal.first_name": "first_name",
        "personal.last_name": "last_name",
        "contact.email": "email",
        "contact.phone": "phone",
        "personal.location": "location",
        "profile.linkedin_url": "linkedin",
        "profile.portfolio_url": "portfolio",
    }
    for fact_key, field in mapping.items():
        value = facts.get(fact_key)
        if value:
            out[field] = str(value)
    return out


def _match_identity(label: str, field_name: str) -> Optional[str]:
    haystack = f"{label} {field_name}".strip()
    for fact_key, pattern in _IDENTITY_PATTERNS:
        if pattern.search(haystack):
            return fact_key
    return None


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (value or "").lower()).strip("_")


def _persist_questions(
    db: Session,
    user_id: int,
    application: models.AgentApplication,
    fields: List[BrowserField],
) -> List[models.AgentQuestion]:
    created: List[models.AgentQuestion] = []
    for field in fields:
        if field.field_type in _SKIP_FIELD_TYPES or not field.visible:
            continue
        label = (field.label or "").strip()
        if not label and not field.name:
            continue
        category = "other"
        try:
            category = screening.classify_question(label, label=label)
        except NotImplementedError:
            category = "other"
        except Exception:  # noqa: BLE001 - classification must never abort a job
            category = "other"
        question = models.AgentQuestion(
            user_id=user_id,
            application_id=application.id,
            field_selector=field.selector[:1024],
            label=label[:1024],
            question_text=label[:4000],
            field_type=field.field_type or "text",
            options_json=json.dumps(field.options or []) if field.options else None,
            required=bool(field.required),
            max_length=field.max_length,
            category=category[:64],
        )
        db.add(question)
        db.flush()
        created.append(question)
    return created


def _draft_answers(
    db: Session,
    user_id: int,
    questions: List[models.AgentQuestion],
    facts: Dict[str, str],
    fields_by_selector: Dict[str, BrowserField],
    ai_call: Optional[Callable[[str], str]],
) -> Dict[int, models.AgentAnswer]:
    answers: Dict[int, models.AgentAnswer] = {}
    for question in questions:
        field = fields_by_selector.get(question.field_selector or "", BrowserField(selector=question.field_selector or ""))
        options = json.loads(question.options_json) if question.options_json else []
        result = None
        try:
            result = screening.draft_answer(
                db,
                user_id,
                question.question_text or question.label or "",
                facts=facts,
                options=options,
                field_type=question.field_type or "text",
                max_length=question.max_length,
                ai_call=ai_call,
                prefer_ai=True,
            )
        except NotImplementedError:
            result = None
        except Exception as exc:  # noqa: BLE001 - a screening bug must not crash the job
            logger.warning("Screening failed for question %s: %s", question.id, type(exc).__name__)
            result = None

        if result is None:
            text = None
            status = ANSWER_NEEDS_INPUT
            reasoning = "The screening engine is unavailable"
            generated_by = "deterministic"
            model = None
        else:
            text = result.answer_text
            status = ANSWER_APPROVED if result.status == ANSWER_APPROVED else ANSWER_NEEDS_INPUT
            reasoning = result.reasoning
            generated_by = result.generated_by
            model = result.model

        answer = models.AgentAnswer(
            user_id=user_id,
            question_id=question.id,
            answer_text=(text or None),
            source_fact_ids_json=json.dumps(getattr(result, "source_fact_keys", []) if result else []),
            status=status,
            generated_by=generated_by,
            model=model,
            confidence=getattr(result, "confidence", None) if result else None,
            approved_by_user=False,
        )
        db.add(answer)
        db.flush()
        answers[question.id] = answer
        if status != ANSWER_APPROVED:
            reason = getattr(result, "blocked_reason", None) or reasoning or "No approved fact for this question"
            db.add(
                models.AgentMissingInfo(
                    user_id=user_id,
                    application_id=question.application_id,
                    question_id=question.id,
                    question_text=(question.question_text or question.label or "")[:4000],
                    reason=str(reason)[:512],
                )
            )
            db.flush()
    return answers


def _fill_values(
    questions: List[models.AgentQuestion],
    answers: Dict[int, models.AgentAnswer],
    identity: Dict[str, str],
    facts: Dict[str, str],
) -> Tuple[List[Dict[str, str]], List[str]]:
    values: List[Dict[str, str]] = []
    unresolved: List[str] = []
    for question in questions:
        selector = question.field_selector or ""
        if not selector:
            continue
        value: Optional[str] = None
        answer = answers.get(question.id)
        if answer is not None and answer.status == ANSWER_APPROVED and (answer.answer_text or "").strip():
            value = answer.answer_text
        else:
            fact_key = _match_identity(question.label or "", question.field_selector or "")
            if fact_key:
                candidate = identity.get(fact_key.split(".")[-1]) or facts.get(fact_key)
                if candidate:
                    value = candidate
        if value is None:
            if question.required:
                unresolved.append(question.label or question.question_text or selector)
            continue
        # A date input only accepts YYYY-MM-DD. Never force "60 days"/"Immediate"
        # into it: an invalid value silently stays empty and would look filled.
        if (question.field_type or "").lower() == "date" and not re.fullmatch(
            r"\d{4}-\d{2}-\d{2}", str(value).strip()
        ):
            if question.required:
                unresolved.append(question.label or question.question_text or selector)
            continue
        if question.max_length and len(value) > question.max_length:
            value = value[: question.max_length]
        values.append({"selector": selector, "value": value})
    return values, unresolved


def _update_sheet(db: Session, user_id: int, job: models.AgentJob, **values: str) -> None:
    from . import sheets

    try:
        if not sheets.is_configured(db, user_id):
            return
        row_key = job.sheet_row_key or (job.external_job_id or "")
        if not row_key:
            return
        payload = {key: str(value) for key, value in values.items() if value is not None}
        payload.setdefault("Last_Processed", _now().isoformat(timespec="seconds"))
        sheets.update_row(db, user_id, row_key, payload)
    except Exception as exc:  # noqa: BLE001 - sheet sync must never break execution
        logger.warning("Sheet update failed for job %s: %s", job.id, type(exc).__name__)


def _attach_application_tracker(*args, **kwargs) -> None:  # pragma: no cover - reserved
    """Reserved hook for the existing applications tracker.

    The agent may apply to a job that does not exist in the local job registry, so
    linking into ``applications`` is intentionally not forced here; the agent's own
    ``agent_applications`` row is the authoritative record.
    """
    return


def _complete_form(
    db: Session,
    user_id: int,
    application: models.AgentApplication,
    browser: BrowserClientProtocol,
    session_id: str,
    page: Any,
    *,
    facts: Dict[str, str],
    identity: Dict[str, str],
    ai_call: Optional[Callable[[str], str]],
    resume_file: Optional[Path],
    max_steps: int = 6,
) -> Dict[str, Any]:
    """Fill and advance a (possibly multi-step) application form.

    Returns the accumulated questions/answers, the final page, the last fill
    result and the required fields that remain unresolved.
    """
    questions: List[models.AgentQuestion] = []
    answers: Dict[int, models.AgentAnswer] = {}
    unresolved: List[str] = []
    current_page = page
    fill = None

    for step in range(max_steps):
        fields = list(getattr(current_page, "fields", []) or [])
        step_questions = _persist_questions(db, user_id, application, fields)
        questions.extend(step_questions)
        fields_by_selector = {field.selector: field for field in fields}
        step_answers = _draft_answers(db, user_id, step_questions, facts, fields_by_selector, ai_call)
        answers.update(step_answers)
        values, step_unresolved = _fill_values(step_questions, step_answers, identity, facts)
        unresolved = step_unresolved

        uploads: List[Dict[str, str]] = []
        if resume_file is not None and getattr(current_page, "upload_selectors", None):
            uploads = [
                {"selector": selector, "path": str(resume_file)}
                for selector in current_page.upload_selectors[:1]
            ]

        fill = browser.fill(session_id, values=values, uploads=uploads)
        current_page = fill.page or current_page

        if getattr(current_page, "submit_selectors", None):
            break
        # No submit control: this is an intermediate step, advance it.
        advance = browser.click(session_id, text="Next")
        if not advance.get("ok"):
            advance = browser.click(session_id, text="Continue")
        if not advance.get("ok") or advance.get("page") is None:
            break
        current_page = advance["page"]

    return {
        "questions": questions,
        "answers": answers,
        "page": current_page,
        "fill": fill,
        "unresolved": unresolved,
    }


# ---------------------------------------------------------------------------
# Main state machine
# ---------------------------------------------------------------------------
def process_job(
    db: Session,
    user_id: int,
    job: models.AgentJob,
    *,
    browser: Optional[BrowserClientProtocol] = None,
    ai_call: Optional[Callable[[str], str]] = None,
    headless: bool = True,
) -> Dict[str, Any]:
    """Run one claimed job to completion / a stopping point. Returns a summary."""
    browser = browser or BrowserClient()
    settings_row = queue.get_settings(db, user_id)
    application = _get_or_create_application(db, user_id, job)
    attempt_no = int(job.attempts or 1)
    started = _now()
    summary: Dict[str, Any] = {
        "job_id": job.id,
        "application_id": application.id,
        "status": None,
        "submitted": False,
        "confirmed": False,
        "blockers": [],
    }

    # --- Step 1: eligibility -------------------------------------------------
    try:
        evaluation = eligibility.evaluate(db, user_id, job)
    except Exception as exc:  # noqa: BLE001
        evaluation = {"score": 0, "eligible": True, "blockers": [], "reasons": [f"eligibility error: {type(exc).__name__}"]}
    eligibility.apply_evaluation(db, job, evaluation)
    if not evaluation["eligible"]:
        queue.release_job(db, job, JOB_SKIPPED, error="; ".join(evaluation["blockers"]))
        application.status = "skipped"
        submission.record_attempt(
            db, user_id, application.id, action="analyze", result="skipped",
            evidence={"blockers": evaluation["blockers"]}, attempt_no=attempt_no, started_at=started,
        )
        submission.record_activity(
            db, user_id, "job_skipped",
            f"Skipped {job.company or ''} — {job.title or job.url}: " + "; ".join(evaluation["blockers"]),
            job_id=job.id, application_id=application.id, detail=evaluation,
        )
        _update_sheet(
            db, user_id, job,
            Application_Status="skipped",
            Match_Score=str(evaluation["score"]),
            Error_Details="; ".join(evaluation["blockers"])[:500],
        )
        summary.update(status=job.status, blockers=evaluation["blockers"])
        return summary

    # --- Step 2: local duplicate prevention ---------------------------------
    duplicate = queue.find_duplicate(db, user_id, job)
    if duplicate is not None:
        queue.release_job(db, job, "duplicate", error=f"Duplicate of job #{duplicate.id}")
        application.status = "skipped"
        submission.record_activity(
            db, user_id, "duplicate_skipped",
            f"Duplicate queue entry for {job.url} (already job #{duplicate.id})",
            level="warn", job_id=job.id, application_id=application.id,
        )
        summary.update(status="duplicate", blockers=["duplicate"])
        return summary

    # --- Step 3: approved facts --------------------------------------------
    try:
        facts = knowledge.approved_fact_map(db, user_id)
    except NotImplementedError:
        facts = _fallback_fact_map(db, user_id)
    except Exception:  # noqa: BLE001
        facts = _fallback_fact_map(db, user_id)
    identity = _identity_values(facts)

    # --- Step 4: résumé materialisation ------------------------------------
    resume_file: Optional[Path] = None
    resume_row = submission.pick_resume(db, user_id)
    if resume_row is not None:
        resume_file = submission.materialize_resume(db, user_id, resume_row)
        if resume_file is not None:
            application.form_snapshot_json = json.dumps(
                {"resume": {"id": resume_row.id, "title": resume_row.title, "file_type": resume_row.file_type}}
            )[:20000]

    # --- Step 5: open + analyse -------------------------------------------
    session_id: Optional[str] = None
    try:
        application.status = "analyzing"
        db.flush()
        opened = browser.open_session(job.url)
        session_id = opened.get("session_id") or ""
        page = opened.get("page")
        if page is None:
            raise BrowserError("Browser service returned no page analysis")
        application.ats_platform = page.ats_platform
        application.ats_confidence = float(page.ats_confidence or 0.0)
        application.current_url = page.url or job.url
        db.flush()
        submission.record_attempt(
            db, user_id, application.id, action="open", result="ok",
            evidence={"url": application.current_url, "ats": application.ats_platform},
            attempt_no=attempt_no, started_at=started,
        )

        if page.captcha_detected or page.login_required:
            reason = (
                "CAPTCHA detected — a human must complete the verification"
                if page.captcha_detected
                else "Login/MFA wall detected — the agent cannot sign in for you"
            )
            application.status = "blocked"
            queue.release_job(db, job, JOB_AWAITING_INPUT, error=reason)
            db.add(
                models.AgentMissingInfo(
                    user_id=user_id,
                    application_id=application.id,
                    question_text="Human verification required on the application page",
                    reason=reason[:512],
                )
            )
            submission.record_activity(
                db, user_id, "human_required", reason, level="warn",
                job_id=job.id, application_id=application.id,
            )
            _update_sheet(
                db, user_id, job, Application_Status="awaiting_input",
                Missing_Information=reason[:500], Error_Details=reason[:500],
            )
            summary.update(status=job.status, blockers=[reason])
            return summary

        # --- Step 6/7/8: questions, fill, advance, validate -----------------
        application.status = "filling"
        db.flush()
        form = _complete_form(
            db,
            user_id,
            application,
            browser,
            session_id,
            page,
            facts=facts,
            identity=identity,
            ai_call=ai_call,
            resume_file=resume_file,
        )
        questions = form["questions"]
        answers = form["answers"]
        refreshed = form["page"] or page
        fill = form["fill"]
        unresolved = list(form["unresolved"] or [])

        submission.record_attempt(
            db, user_id, application.id,
            action="fill",
            result="ok" if (fill is None or fill.ok) else "failed",
            error=(
                "; ".join(
                    f"{f.get('selector')}: {f.get('error')}" for f in (fill.failed if fill else [])
                )[:2000]
                or None
            ),
            evidence={
                "filled": fill.filled if fill else 0,
                "failed": fill.failed if fill else [],
                "questions": len(questions),
            },
            attempt_no=attempt_no, started_at=started,
        )

        validation = submission.validate_application(
            db, user_id, job, application,
            page=refreshed,
            questions=questions,
            answers=answers,
            settings_row=settings_row,
            resume_file=resume_file,
        )
        application.validation_json = json.dumps(validation.to_dict(), ensure_ascii=False)[:20000]
        if validation.blockers or unresolved:
            blockers = list(validation.blockers)
            if unresolved:
                blockers.append(
                    f"{len(unresolved)} required field(s) could not be filled: " + ", ".join(unresolved[:5])
                )
            application.status = "awaiting_input"
            queue.release_job(db, job, JOB_AWAITING_INPUT, error="; ".join(blockers)[:2000])
            submission.record_attempt(
                db, user_id, application.id, action="validate", result="blocked",
                error="; ".join(blockers)[:2000], evidence=validation.to_dict(),
                attempt_no=attempt_no, started_at=started,
            )
            submission.record_activity(
                db, user_id, "awaiting_input",
                f"Stopped before submission: " + "; ".join(blockers[:3]),
                level="warn", job_id=job.id, application_id=application.id,
                detail={"blockers": blockers, "unresolved": unresolved[:10]},
            )
            _update_sheet(
                db, user_id, job, Application_Status="awaiting_input",
                Missing_Information="; ".join((blockers + unresolved)[:5])[:500],
                Match_Score=str(job.match_score or ""),
            )
            summary.update(status=job.status, blockers=blockers)
            return summary

        if settings_row.emergency_stop or settings_row.paused:
            application.status = "ready_to_submit"
            queue.release_job(db, job, JOB_READY, error="Paused/emergency stop before submission")
            summary.update(status=job.status, blockers=["paused"])
            return summary

        # Fail closed: submission needs both the flag and proof of a deliberate
        # opt-in. A restored pre-4.0.1 backup has auto_submit=true with NULL
        # confirmation, and must not submit.
        if not (settings_row.auto_submit and settings_row.auto_submit_confirmed_at):
            application.status = "ready_to_submit"
            queue.release_job(
                db, job, JOB_READY,
                error="auto_submit not user-confirmed — manual submit required",
            )
            submission.record_activity(
                db, user_id, "ready_to_submit",
                "Application filled and validated; waiting for manual submission (auto_submit is off)",
                job_id=job.id, application_id=application.id,
            )
            _update_sheet(
                db, user_id, job, Application_Status="ready_to_submit",
                Match_Score=str(job.match_score or ""),
            )
            summary.update(status=job.status)
            return summary

        # --- Step 9: submit -------------------------------------------------
        application.status = "submitting"
        db.flush()
        result: SubmissionResult = browser.submit(session_id, authorized=True)
        submission.record_attempt(
            db, user_id, application.id,
            action="submit",
            result="ok" if result.submitted else "blocked",
            error=result.blocked_reason,
            evidence={"submitted": result.submitted, "confirmed": result.confirmation_detected,
                      "reference": result.reference, "final_url": result.final_url},
            attempt_no=attempt_no, started_at=started,
        )
        evidence_path = result.evidence_path
        if evidence_path and not Path(evidence_path).is_absolute():
            evidence_path = str(Path.cwd() / evidence_path)
        submission.apply_result(db, job, application, result, evidence_path=evidence_path)
        summary.update(
            submitted=result.submitted,
            confirmed=result.confirmation_detected,
            status=job.status,
            blockers=[result.blocked_reason] if result.blocked_reason else [],
        )
        if result.submitted:
            submission.record_activity(
                db, user_id, "submitted" if result.confirmation_detected else "submission_unconfirmed",
                (
                    f"Application submitted and confirmed (ref {result.reference or 'n/a'})"
                    if result.confirmation_detected
                    else "Submit click performed but no confirmation evidence was found — marked unconfirmed"
                ),
                level="info" if result.confirmation_detected else "warn",
                job_id=job.id, application_id=application.id,
                detail=result.to_dict(),
            )
        else:
            submission.record_activity(
                db, user_id, "submit_blocked",
                result.blocked_reason or "Browser refused to submit",
                level="warn", job_id=job.id, application_id=application.id,
            )
        _update_sheet(
            db, user_id, job,
            Application_Status=application.status,
            Application_Reference=result.reference or "",
            Submission_Date=_now().date().isoformat() if result.submitted else "",
            Match_Score=str(job.match_score or ""),
            Resume_Version=(resume_row.title[:100] if resume_row is not None else ""),
            Screening_Answers=json.dumps(
                {q.label or q.question_text: (answers.get(q.id).answer_text if answers.get(q.id) else None)
                 for q in questions}, ensure_ascii=False
            )[:2000] if questions else "",
            Missing_Information="; ".join(validation.blockers)[:500],
        )
        return summary

    except BrowserUnavailable as exc:
        # Transient infrastructure failure: retry with exponential backoff.
        attempts = int(job.attempts or 1)
        delay = min(60 * (2 ** max(attempts - 1, 0)), 900)
        queue.release_job(db, job, JOB_PENDING, error=str(exc), retry_in_seconds=delay)
        application.status = "queued"
        application.error_details = str(exc)[:4000]
        submission.record_attempt(
            db, user_id, application.id, action="open", result="failed", error=str(exc),
            attempt_no=attempt_no, started_at=started,
        )
        submission.record_activity(
            db, user_id, "browser_unavailable",
            f"Browser unavailable; retrying in {delay}s: {exc}",
            level="warn", job_id=job.id, application_id=application.id,
        )
        summary.update(status="retry", blockers=[str(exc)])
        return summary
    except BrowserError as exc:
        job.attempts = int(job.attempts or 1)
        max_attempts = int(settings_row.max_attempts or 3)
        if job.attempts >= max_attempts:
            queue.release_job(db, job, JOB_FAILED, error=str(exc))
            application.status = "failed"
        else:
            queue.release_job(
                db, job, JOB_PENDING, error=str(exc),
                retry_in_seconds=min(60 * (2 ** (job.attempts - 1)), 900),
            )
            application.status = "queued"
        application.error_details = str(exc)[:4000]
        submission.record_attempt(
            db, user_id, application.id, action="analyze", result="failed", error=str(exc),
            attempt_no=attempt_no, started_at=started,
        )
        submission.record_activity(
            db, user_id, "browser_error", str(exc), level="error",
            job_id=job.id, application_id=application.id,
        )
        summary.update(status=job.status, blockers=[str(exc)])
        return summary
    except Exception as exc:  # noqa: BLE001 - never kill the worker loop
        logger.exception("Agent job %s failed", job.id)
        queue.release_job(db, job, JOB_FAILED, error=f"{type(exc).__name__}: {exc}")
        application.status = "failed"
        application.error_details = f"{type(exc).__name__}: {exc}"[:4000]
        submission.record_attempt(
            db, user_id, application.id, action="process", result="failed",
            error=f"{type(exc).__name__}: {exc}", attempt_no=attempt_no, started_at=started,
        )
        submission.record_activity(
            db, user_id, "job_failed",
            f"{job.company or ''} — {job.title or job.url}: {type(exc).__name__}: {exc}",
            level="error", job_id=job.id, application_id=application.id,
        )
        _update_sheet(
            db, user_id, job, Application_Status="failed",
            Error_Details=f"{type(exc).__name__}: {exc}"[:500],
        )
        summary.update(status="failed", blockers=[f"{type(exc).__name__}: {exc}"])
        return summary
    finally:
        if session_id:
            browser.close(session_id)
        if resume_file is not None:
            try:
                resume_file.unlink(missing_ok=True)
            except OSError:
                pass


def _fallback_fact_map(db: Session, user_id: int) -> Dict[str, str]:
    """Deterministic identity fallback used if the knowledge engine is unavailable."""
    facts: Dict[str, str] = {}
    profile = (
        db.query(models.UserProfile)
        .filter(
            models.UserProfile.user_id == user_id,
            models.UserProfile.is_deleted != True,  # noqa: E712
        )
        .first()
    )
    if profile is not None:
        for key, attr in (
            ("personal.full_name", "full_name"),
            ("contact.email", "email"),
            ("contact.phone", "phone"),
            ("personal.location", "location"),
            ("profile.linkedin_url", "linkedin_url"),
            ("profile.portfolio_url", "portfolio_url"),
            ("profile.headline", "headline"),
        ):
            value = getattr(profile, attr, None)
            if value:
                facts[key] = str(value)
    return facts


def run_once(
    db: Session,
    user_id: int,
    *,
    browser: Optional[BrowserClientProtocol] = None,
    ai_call: Optional[Callable[[str], str]] = None,
) -> Dict[str, Any]:
    """Process at most one queued job. Safe to call repeatedly."""
    settings_row = queue.get_settings(db, user_id)
    if settings_row.emergency_stop:
        return {"processed": 0, "skipped_reason": "emergency_stop", "results": []}
    if settings_row.paused:
        return {"processed": 0, "skipped_reason": "paused", "results": []}

    recovered = recover_stale(db, user_id)
    job = queue.claim_next_job(db, user_id)
    if job is None:
        return {"processed": 0, "recovered": recovered, "results": []}

    run = current_run(db, user_id)
    if run is not None and run.status == "running":
        run.last_job_id = job.id
        heartbeat(db, run)

    result = process_job(
        db,
        user_id,
        job,
        browser=browser,
        ai_call=ai_call,
        headless=bool(settings_row.headless),
    )
    db.refresh(job)

    # A submitted job frees the queue; terminal failures stop retrying.
    if job.status == JOB_FAILED and int(job.attempts or 0) < int(settings_row.max_attempts or 3):
        job.status = JOB_PENDING
        db.flush()
    db.commit()
    return {"processed": 1, "recovered": recovered, "results": [result]}
