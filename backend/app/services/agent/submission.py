"""Submission policy, validation, confirmation and duplicate prevention.

A click is not an application. This module only reports ``submitted`` when the
submit control was actually clicked, and only reports ``confirmed`` when an
independent confirmation (URL/text/reference) was observed afterwards.
"""

from __future__ import annotations

import json
import os
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from ... import models
from ...config import settings
from .contracts import (
    ANSWER_APPROVED,
    ANSWER_CONFLICTING,
    ANSWER_NEEDS_INPUT,
    JOB_SUBMITTED,
    JOB_UNCONFIRMED,
    SubmissionResult,
)

# Questions where a wrong answer has legal / financial consequence.
CONSEQUENTIAL_CATEGORIES = {
    "salary",
    "work_authorization",
    "legal_declaration",
    "certifications",
    "notice_period",
}


@dataclass
class ValidationOutcome:
    ok: bool
    blockers: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    required_missing: List[str] = field(default_factory=list)
    consequential_unapproved: List[str] = field(default_factory=list)
    resume_path: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ok": self.ok,
            "blockers": self.blockers,
            "warnings": self.warnings,
            "required_missing": self.required_missing,
            "consequential_unapproved": self.consequential_unapproved,
            "resume_path": self.resume_path,
        }


def _now() -> datetime:
    return datetime.now(timezone.utc)


def materialize_resume(db: Session, user_id: int, resume: models.Resume) -> Optional[Path]:
    """Write a decrypted copy of the stored résumé to a private temp path.

    The stored artifact is encrypted at rest; the browser needs a real file to
    upload. The temp copy is deleted by the caller after the session closes.
    """
    from ...core.encryption import EncryptionError, decrypt_resume_bytes, is_encrypted_resume

    # Absolute paths are required: the browser service resolves upload paths
    # against its own working directory.
    root = Path(settings.artifacts_path).resolve()
    user_root = (root / "resumes" / str(user_id)).resolve()
    source = (root / resume.file_path).resolve()
    if user_root not in source.parents or not source.is_file():
        return None
    raw = source.read_bytes()
    if is_encrypted_resume(raw):
        try:
            plaintext = decrypt_resume_bytes(raw, user_id)
        except EncryptionError:
            return None
    else:
        plaintext = raw
    upload_dir = root / "agent-uploads" / str(user_id)
    upload_dir.mkdir(parents=True, exist_ok=True)
    ext = resume.file_type if resume.file_type in {"pdf", "docx", "txt"} else "pdf"
    target = upload_dir / f"{uuid.uuid4().hex}-{re.sub(r'[^A-Za-z0-9._-]+', '_', resume.title or 'resume')[:60]}.{ext}"
    target.write_bytes(plaintext)
    return target


def pick_resume(db: Session, user_id: int) -> Optional[models.Resume]:
    """Prefer the master résumé, newest first."""
    return (
        db.query(models.Resume)
        .filter(
            models.Resume.user_id == user_id,
            models.Resume.is_deleted != True,  # noqa: E712
            models.Resume.status == "ready",
        )
        .order_by(models.Resume.is_master.desc(), models.Resume.id.desc())
        .first()
    )


def count_submissions_today(db: Session, user_id: int) -> int:
    since = _now().replace(hour=0, minute=0, second=0, microsecond=0)
    return (
        db.query(models.AgentApplication)
        .filter(
            models.AgentApplication.user_id == user_id,
            models.AgentApplication.submitted_at.isnot(None),
            models.AgentApplication.submitted_at >= since,
        )
        .count()
    )


def find_previous_application(
    db: Session, user_id: int, url: str, *, exclude_application_id: Optional[int] = None
) -> Optional[models.AgentApplication]:
    """A prior application to the same canonical URL that actually reached submit."""
    from .queue import canonical_url

    canonical = canonical_url(url)
    if not canonical:
        return None
    rows = (
        db.query(models.AgentApplication, models.AgentJob)
        .join(models.AgentJob, models.AgentJob.id == models.AgentApplication.agent_job_id)
        .filter(
            models.AgentApplication.user_id == user_id,
            models.AgentApplication.status.in_(["submitted", "unconfirmed"]),
        )
        .all()
    )
    for application, job in rows:
        if exclude_application_id and application.id == exclude_application_id:
            continue
        if canonical_url(job.url) == canonical:
            return application
    return None


def validate_application(
    db: Session,
    user_id: int,
    job: models.AgentJob,
    application: models.AgentApplication,
    *,
    page: Any,
    questions: List[models.AgentQuestion],
    answers: Dict[int, models.AgentAnswer],
    settings_row: models.AgentSettings,
    resume_file: Optional[Path] = None,
    allow_remote_submit: bool = True,
) -> ValidationOutcome:
    """Apply every pre-submission rule from the spec. Pure function: no side effects."""
    blockers: List[str] = []
    warnings: List[str] = []
    required_missing: List[str] = []
    consequential: List[str] = []

    if getattr(page, "captcha_detected", False):
        blockers.append("CAPTCHA detected — human verification is required; the agent will not bypass it")
    if getattr(page, "login_required", False):
        blockers.append("Login/MFA wall detected — the agent cannot authenticate on your behalf")

    if settings_row.emergency_stop:
        blockers.append("Emergency stop is active")

    if not allow_remote_submit:
        blockers.append("Remote submission disabled by policy")

    # Required fields must have an approved answer (or an approved identity fact).
    for question in questions:
        answer = answers.get(question.id)
        if answer is not None and answer.status == ANSWER_CONFLICTING:
            blockers.append(f"Conflicting information for: {question.label or question.question_text}")
        if question.required:
            if answer is None or answer.status != ANSWER_APPROVED or not (answer.answer_text or "").strip():
                required_missing.append(question.label or question.question_text or question.field_selector or "required field")
        category = (question.category or "").lower()
        if category in CONSEQUENTIAL_CATEGORIES:
            if answer is None or answer.status != ANSWER_APPROVED:
                consequential.append(
                    f"{category.replace('_', ' ')}: {question.question_text or question.label}"
                )
            elif category == "legal_declaration" and not answer.approved_by_user:
                consequential.append(
                    "A legal declaration requires an explicitly user-approved answer"
                )
    if required_missing:
        blockers.append(f"{len(required_missing)} required field(s) have no approved answer")
    if consequential:
        blockers.append(f"{len(consequential)} consequential question(s) are not approved")

    # Upload requirement: if the page has a file input, we must have a résumé.
    uploads = list(getattr(page, "upload_selectors", []) or [])
    if uploads and resume_file is None:
        warnings.append("The form has a file upload but no résumé is available on this account")

    # Duplicate prevention.
    previous = find_previous_application(db, user_id, job.url, exclude_application_id=application.id)
    if previous is not None:
        blockers.append(
            f"An application to this URL was already recorded (#{previous.id}); refusing to duplicate it"
        )
    if job.status in {JOB_SUBMITTED, JOB_UNCONFIRMED}:
        blockers.append(f"This job is already marked '{job.status}'")

    # Daily limit.
    if settings_row.daily_submission_limit and count_submissions_today(db, user_id) >= int(
        settings_row.daily_submission_limit
    ):
        blockers.append("Daily submission limit reached")

    if not (settings_row.auto_submit and settings_row.auto_submit_confirmed_at):
        warnings.append(
            "auto_submit is disabled or not user-confirmed; the application will stop before submission"
        )

    # Factual sanity: nothing in an approved answer may contain obvious placeholders.
    for answer in answers.values():
        text = (answer.answer_text or "").lower()
        if any(token in text for token in ("lorem ipsum", "todo", "tbd", "xxx", "<insert")):
            blockers.append("An answer contains placeholder text")

    return ValidationOutcome(
        ok=not blockers,
        blockers=blockers,
        warnings=warnings,
        required_missing=required_missing,
        consequential_unapproved=consequential,
        resume_path=str(resume_file) if resume_file else None,
    )


def record_attempt(
    db: Session,
    user_id: int,
    application_id: Optional[int],
    *,
    action: str,
    result: str = "ok",
    error: Optional[str] = None,
    evidence: Optional[Dict[str, Any]] = None,
    attempt_no: int = 1,
    started_at: Optional[datetime] = None,
) -> models.AgentAttempt:
    row = models.AgentAttempt(
        user_id=user_id,
        application_id=application_id,
        attempt_no=attempt_no,
        action=action[:32],
        result=result[:32],
        error=(error[:4000] if error else None),
        evidence_json=json.dumps(evidence, ensure_ascii=False)[:20000] if evidence else None,
        started_at=started_at or _now(),
        finished_at=_now(),
    )
    db.add(row)
    db.flush()
    return row


def record_activity(
    db: Session,
    user_id: int,
    event: str,
    message: str,
    *,
    level: str = "info",
    job_id: Optional[int] = None,
    application_id: Optional[int] = None,
    detail: Optional[Dict[str, Any]] = None,
) -> models.AgentActivity:
    row = models.AgentActivity(
        user_id=user_id,
        agent_job_id=job_id,
        application_id=application_id,
        level=level[:16],
        event=event[:64],
        message=(message or "")[:4000],
        detail_json=json.dumps(detail, ensure_ascii=False)[:20000] if detail else None,
    )
    db.add(row)
    db.flush()
    return row


def apply_result(
    db: Session,
    job: models.AgentJob,
    application: models.AgentApplication,
    result: SubmissionResult,
    *,
    evidence_path: Optional[str] = None,
) -> None:
    """Persist a browser submission result with honest confirmed/unconfirmed state."""
    application.confirmation_text = (result.confirmation_text or "")[:8000] or None
    application.confirmation_reference = (result.reference or "")[:512] or None
    application.evidence_path = evidence_path or result.evidence_path
    application.current_url = result.final_url or application.current_url
    if result.submitted:
        application.submitted_at = _now()
        job.application_reference = (result.reference or "")[:512] or None
        if result.confirmation_detected:
            application.status = "submitted"
            job.status = JOB_SUBMITTED
        else:
            application.status = "unconfirmed"
            job.status = JOB_UNCONFIRMED
    else:
        application.status = "ready_to_submit"
    db.flush()
