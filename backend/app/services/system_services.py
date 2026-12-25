"""Application + screening + interview + automation services."""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import and_
from sqlalchemy.orm import Session, joinedload

from .. import models, schemas
from ..config import settings


def application_list_by_user(db: Session, user_id: int, page: int = 1, page_size: int = 50) -> Tuple[List[models.Application], int]:
    base_q = db.query(models.Application).filter(
        models.Application.user_id == user_id,
        models.Application.is_deleted != True,  # noqa: E712
    )
    total = base_q.count()
    items = (
        base_q.options(joinedload(models.Application.job).joinedload(models.Job.company))
        .order_by(models.Application.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return items, total


def application_get_by_id(db: Session, user_id: int, application_id: int) -> Optional[models.Application]:
    return db.query(models.Application).filter(
        models.Application.user_id == user_id,
        models.Application.id == application_id,
        models.Application.is_deleted != True,  # noqa: E712
    ).first()


def application_get_by_job(db: Session, user_id: int, job_id: int) -> Optional[models.Application]:
    return db.query(models.Application).filter(
        and_(
            models.Application.user_id == user_id,
            models.Application.job_id == job_id,
            models.Application.is_deleted != True,  # noqa: E712
        )
    ).first()


def application_create(db: Session, user_id: int, obj_in: schemas.ApplicationCreate) -> models.Application:
    app = models.Application(user_id=user_id, **obj_in.model_dump())
    db.add(app)
    return app


def application_update(db: Session, db_app: models.Application, payload: schemas.ApplicationUpdate) -> models.Application:
    for field, value in payload.model_dump(exclude_unset=True).items():
        if value is not None or field in {"reminder_at", "reminder_note", "notes"}:
            setattr(db_app, field, value)
    return db_app


def application_mark_submitted(db: Session, user_id: int, application_id: int, payload: Dict[str, Any]) -> Optional[models.Application]:
    app = application_get_by_id(db, user_id, application_id)
    if app is None:
        return None
    for key, value in payload.items():
        if hasattr(app, key):
            setattr(app, key, value)
    app.status = "Applied"
    app.submission_date = payload.get("submission_date") or app.submission_date
    db.add(app)
    return app


def application_create_event(db: Session, application_id: int, event_type: str, payload: Optional[Dict] = None) -> models.ApplicationEvent:
    # ``payload`` is a VARCHAR in the schema; dicts must be serialised or the
    # driver rejects the insert (notably on PostgreSQL).
    encoded = json.dumps(payload, default=str) if payload is not None else None
    ev = models.ApplicationEvent(
        application_id=application_id,
        event_type=event_type,
        payload=encoded,
        occurred_at=date.today(),
    )
    db.add(ev)
    return ev


# --------------------------------------------------------------------------- #
# Screening
# --------------------------------------------------------------------------- #
def screening_q_get_by_job(db: Session, job_id: int) -> List[models.ScreeningQuestion]:
    return db.query(models.ScreeningQuestion).filter(models.ScreeningQuestion.job_id == job_id).all()


def screening_a_add(db: Session, application_id: int, question_id: int, answer_text: str = "") -> models.ScreeningAnswer:
    a = models.ScreeningAnswer(application_id=application_id, question_id=question_id, answer_text=answer_text)
    db.add(a)
    return a


# --------------------------------------------------------------------------- #
# Interview
# --------------------------------------------------------------------------- #
def interview_list_by_user(db: Session, user_id: int) -> List[models.InterviewRecord]:
    return (
        db.query(models.InterviewRecord)
        .filter(
            models.InterviewRecord.user_id == user_id,
            models.InterviewRecord.is_deleted != True,  # noqa: E712
        )
        .order_by(models.InterviewRecord.scheduled_date.asc().nullslast(), models.InterviewRecord.id.desc())
        .all()
    )


def interview_get_by_id(db: Session, user_id: int, interview_id: int) -> Optional[models.InterviewRecord]:
    return (
        db.query(models.InterviewRecord)
        .filter(
            models.InterviewRecord.id == interview_id,
            models.InterviewRecord.user_id == user_id,
            models.InterviewRecord.is_deleted != True,  # noqa: E712
        )
        .first()
    )


def interview_create(db: Session, user_id: int, obj_in: schemas.InterviewRecordCreate) -> models.InterviewRecord:
    ir = models.InterviewRecord(user_id=user_id, **obj_in.model_dump())
    db.add(ir)
    return ir


def interview_update(
    db: Session,
    item: models.InterviewRecord,
    payload: schemas.InterviewRecordUpdate,
) -> models.InterviewRecord:
    for field, value in payload.model_dump(exclude_none=True).items():
        setattr(item, field, value)
    return item


# --------------------------------------------------------------------------- #
# Automation
# --------------------------------------------------------------------------- #
def automation_task_create(db: Session, user_id: int, task_type: str, payload_json: Optional[str] = None) -> models.AutomationTask:
    t = models.AutomationTask(user_id=user_id, task_type=task_type, payload_json=payload_json or "{}", status="queued")
    db.add(t)
    return t


def automation_log_add(db: Session, task_id: int, level: str, message: str, payload: Optional[Dict] = None) -> models.AutomationLog:
    encoded = json.dumps(payload) if isinstance(payload, dict) else payload
    log = models.AutomationLog(task_id=task_id, level=level, message=message, payload_json=encoded)
    db.add(log)
    return log


# --------------------------------------------------------------------------- #
# Notifications
# --------------------------------------------------------------------------- #
def notification_prefs_list(db: Session, user_id: int) -> List[models.NotificationPreference]:
    return (
        db.query(models.NotificationPreference)
        .filter(
            models.NotificationPreference.user_id == user_id,
            models.NotificationPreference.is_deleted != True,  # noqa: E712
        )
        .all()
    )


def notification_preference_upsert(
    db: Session,
    user_id: int,
    channel: str,
    is_enabled: Optional[bool] = True,
    frequency: Optional[str] = "immediate",
) -> models.NotificationPreference:
    np = (
        db.query(models.NotificationPreference)
        .filter(
            models.NotificationPreference.user_id == user_id,
            models.NotificationPreference.channel == channel,
            models.NotificationPreference.is_deleted != True,  # noqa: E712
        )
        .first()
    )
    if np is None:
        np = models.NotificationPreference(
            user_id=user_id,
            channel=channel,
            is_enabled=True if is_enabled is None else is_enabled,
            frequency="immediate" if frequency is None else frequency,
        )
        db.add(np)
    else:
        if is_enabled is not None:
            np.is_enabled = is_enabled
        if frequency is not None:
            np.frequency = frequency
    return np


def notification_list(db: Session, user_id: int, limit: int = 50) -> List[models.Notification]:
    return db.query(models.Notification).filter(models.Notification.user_id == user_id, models.Notification.is_deleted != True).order_by(models.Notification.created_at.desc()).limit(limit).all()  # noqa: E712


def notification_mark_read(db: Session, user_id: int, notif_id: int) -> Optional[models.Notification]:
    n = (
        db.query(models.Notification)
        .filter(
            models.Notification.id == notif_id,
            models.Notification.user_id == user_id,
            models.Notification.is_deleted != True,  # noqa: E712
        )
        .first()
    )
    if n:
        n.is_read = True
    return n


# --------------------------------------------------------------------------- #
# Subscription
# --------------------------------------------------------------------------- #
def subscription_get_by_user(db: Session, user_id: int) -> Optional[models.Subscription]:
    return db.query(models.Subscription).filter(models.Subscription.user_id == user_id).first()


def subscription_upsert(db: Session, user_id: int, plan: str = "freelance", status: str = "active") -> models.Subscription:
    sub = subscription_get_by_user(db, user_id)
    if sub is None:
        sub = models.Subscription(user_id=user_id, plan=plan, status=status)
        db.add(sub)
    else:
        sub.plan = plan
        sub.status = status
    return sub


# --------------------------------------------------------------------------- #
# Integrations (AES-256-GCM encrypted OAuth credentials)
# --------------------------------------------------------------------------- #
def integration_get_by_user_and_platform(db: Session, user_id: int, platform: str) -> Optional[models.UserIntegration]:
    return (
        db.query(models.UserIntegration)
        .filter(
            models.UserIntegration.user_id == user_id,
            models.UserIntegration.platform == platform,
            models.UserIntegration.is_deleted != True,  # noqa: E712
        )
        .first()
    )


def integration_list_by_user(db: Session, user_id: int) -> List[models.UserIntegration]:
    return (
        db.query(models.UserIntegration)
        .filter(
            models.UserIntegration.user_id == user_id,
            models.UserIntegration.is_deleted != True,  # noqa: E712
        )
        .order_by(models.UserIntegration.platform)
        .all()
    )


def integration_upsert(db: Session, user_id: int, platform: str, **kw) -> models.UserIntegration:
    from ..core.encryption import encrypt_oauth_secret

    clean = {k: v for k, v in kw.items() if v is not None}
    for secret_field in ("access_token", "refresh_token", "credentials_json"):
        if secret_field in clean and clean[secret_field] != "":
            clean[secret_field] = encrypt_oauth_secret(
                str(clean[secret_field]),
                user_id=user_id,
                platform=platform,
                field=secret_field,
            )

    i = integration_get_by_user_and_platform(db, user_id, platform)
    if i is None:
        i = models.UserIntegration(user_id=user_id, platform=platform, **clean)
        db.add(i)
    else:
        for k, v in clean.items():
            setattr(i, k, v)
    return i


def integration_get_decrypted(db: Session, user_id: int, platform: str) -> Optional[Dict[str, Any]]:
    """Internal helper: decrypt OAuth tokens for server-side use and check expiry."""
    from ..core.encryption import EncryptionError, _is_deployed_env, decrypt_oauth_secret, is_encrypted_secret

    row = integration_get_by_user_and_platform(db, user_id, platform)
    if row is None or not row.is_active:
        return None
    expired = bool(row.expires_at and row.expires_at < datetime.now(timezone.utc).date())
    out: Dict[str, Any] = {
        "platform": row.platform,
        "expired": expired,
        "expires_at": row.expires_at,
        "access_token": None,
        "refresh_token": None,
    }
    for field in ("access_token", "refresh_token"):
        raw = getattr(row, field, None)
        if raw:
            if is_encrypted_secret(raw):
                out[field] = decrypt_oauth_secret(raw, user_id=user_id, platform=platform, field=field)
            elif _is_deployed_env():
                raise EncryptionError("Unencrypted OAuth secret is forbidden in deployed environment")
            else:
                out[field] = raw
    return out


def integration_revoke(db: Session, user_id: int, platform: str) -> bool:
    row = integration_get_by_user_and_platform(db, user_id, platform)
    if row is None:
        return False
    row.access_token = None
    row.refresh_token = None
    row.credentials_json = None
    row.is_active = False
    row.soft_delete()
    audit_create(db, user_id, "revoke_integration", "user_integration", row.id)
    return True


# --------------------------------------------------------------------------- #
# Audit
# --------------------------------------------------------------------------- #
def audit_create(db: Session, user_id: Optional[int], action: str, entity_type: str, entity_id: int, **kw) -> models.AuditLog:
    a = models.AuditLog(user_id=user_id, action=action, entity_type=entity_type, entity_id=entity_id, **kw)
    db.add(a)
    return a


# --------------------------------------------------------------------------- #
# AI usage metering
# --------------------------------------------------------------------------- #
def ai_usage_add(db: Session, user_id: int, usage_type: str, provider: str, model: Optional[str], prompt_tokens: int, completion_tokens: int, latency_seconds: Optional[float], cost_usd: Optional[float]) -> models.AIUsageLog:
    u = models.AIUsageLog(
        user_id=user_id, usage_type=usage_type, provider=provider, model=model or "",
        prompt_tokens=prompt_tokens, completion_tokens=completion_tokens,
        total_tokens=prompt_tokens + completion_tokens, latency_seconds=latency_seconds, cost_usd=cost_usd,
    )
    db.add(u)
    return u


# --------------------------------------------------------------------------- #
# Job search history
# --------------------------------------------------------------------------- #
def search_history_add(db: Session, user_id: int, query: str, filters_json: Optional[str] = None, result_count: int = 0) -> models.JobSearchHistory:
    h = models.JobSearchHistory(user_id=user_id, query=query, filters_json=filters_json or "{}", result_count=result_count)
    db.add(h)
    return h


# --------------------------------------------------------------------------- #
# Job alert scheduler
# --------------------------------------------------------------------------- #
def scheduled_job_list(db: Session, user_id: int, active_only: bool = True) -> List[models.ScheduledJob]:
    q = db.query(models.ScheduledJob).filter(
        models.ScheduledJob.user_id == user_id,
        models.ScheduledJob.is_deleted != True,  # noqa: E712
    )
    if active_only:
        q = q.filter(models.ScheduledJob.is_active == True)  # noqa: E712
    return q.order_by(models.ScheduledJob.created_at.desc()).all()


def scheduled_job_create(db: Session, user_id: int, job_type: str, cron_expr: str, timezone: str = "UTC") -> models.ScheduledJob:
    job = models.ScheduledJob(user_id=user_id, job_type=job_type, cron_expression=cron_expr, timezone=timezone)
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def scheduled_job_delete(db: Session, job_id: int, user_id: int) -> bool:
    job = db.query(models.ScheduledJob).filter(
        models.ScheduledJob.id == job_id,
        models.ScheduledJob.user_id == user_id,
    ).first()
    if job is None:
        return False
    job.is_active = False
    db.commit()
    return True


def saved_job_refresh(db: Session, user_id: int) -> int:
    """Re-validate a user's saved jobs against the current job records.

    Returns the number of saved jobs whose listing is still open. Closed
    listings are recorded in the audit log but are *not* deleted — the user's
    bookmark history is preserved.
    """
    saved = (
        db.query(models.SavedJob)
        .filter(
            models.SavedJob.user_id == user_id,
            models.SavedJob.is_deleted != True,  # noqa: E712
        )
        .all()
    )
    still_open = 0
    for sj in saved:
        job = sj.job
        if job is None:
            continue
        if job.job_status == "active" and not job.is_deleted:
            still_open += 1
        else:
            audit_create(db, user_id, "saved_job_closed", "saved_job", sj.id)
    db.commit()
    return still_open


def _as_utc(dt):
    from datetime import timezone

    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def job_cleanup_expired(db: Session, user_id: Optional[int] = None) -> int:
    """Mark jobs as expired when past their closing date or stale for 7+ days.

    Jobs are global records (not owned per user); ``user_id`` is accepted only
    for signature compatibility with the per-user task loop.
    """
    from datetime import date, datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=7)
    jobs = (
        db.query(models.Job)
        .filter(
            models.Job.job_status == "active",
            models.Job.is_deleted != True,  # noqa: E712
        )
        .all()
    )
    expired = 0
    for j in jobs:
        past_close = j.expires_date is not None and j.expires_date < now.date()
        updated = _as_utc(j.updated_at)
        stale = updated is not None and updated < cutoff
        if past_close or stale:
            j.job_status = "expired"
            expired += 1
    if expired:
        db.commit()
    return expired


def job_score_boost(db: Session, user_id: int) -> int:
    """Recompute explainable match scores for jobs updated in the last 24 hours.

    Returns the number of jobs rescored. Returns 0 when the user has no profile
    yet — an unprofiled user has nothing to score against.
    """
    from datetime import datetime, timedelta, timezone

    from ..services.match import build_candidate_dict, upsert_match

    profile = db.query(models.UserProfile).filter(
        models.UserProfile.user_id == user_id,
        models.UserProfile.is_deleted != True,  # noqa: E712
    ).first()
    if profile is None:
        return 0

    candidate = build_candidate_dict(db, user_id)

    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
    rows = db.query(models.JobMatchScore).join(
        models.Job, models.Job.id == models.JobMatchScore.job_id
    ).filter(
        models.JobMatchScore.user_id == user_id,
        models.JobMatchScore.is_deleted != True,  # noqa: E712
        models.Job.is_deleted != True,  # noqa: E712
        models.Job.job_status == "active",
        models.Job.updated_at != None,  # noqa: E711
        models.Job.updated_at >= cutoff,
    ).all()

    boosted = 0
    for row in rows:
        job = row.job
        if job is None:
            continue
        upsert_match(db, job, candidate)
        boosted += 1
    if boosted:
        db.commit()
    return boosted


def saved_search_run_job_search(db: Session, saved_search_id: int, user_id: int, threshold: Optional[float] = None) -> int:
    """Execute a saved search against the local job database and score matches.

    Finds NEW matching jobs (not already scored for this user) and creates
    match scores for those above threshold. Returns count of jobs newly scored.

    Per-user processed state is represented by the newly-created
    ``JobMatchScore`` row (and its ``created_at``).  The global job record is
    never rewritten as a side effect of one user's saved search: doing that
    used to change freshness for every other user and defeat stale-job cleanup.
    """
    from ..services.job import search as job_search
    from ..services.match import build_candidate_dict, upsert_match

    cutoff_score = (settings.MEDIUM_RELEVANCE_THRESHOLD * 100.0) if threshold is None else threshold

    saved_search = (
        db.query(models.SavedSearch)
        .filter(
            models.SavedSearch.id == saved_search_id,
            models.SavedSearch.user_id == user_id,
            models.SavedSearch.is_deleted != True,  # noqa: E712
        )
        .first()
    )
    if saved_search is None:
        return 0

    filters_json_str = saved_search.filters_json or "{}"
    try:
        filters_dict = json.loads(filters_json_str)
    except json.JSONDecodeError:
        filters_dict = {}

    query = saved_search.query or ""

    class LooseJobSearch:
        def __init__(self, data: dict):
            for key, val in data.items():
                setattr(self, key, val)

    payload = LooseJobSearch(filters_dict)

    # Ensure job_search() attributes exist (it accesses title, company, location, etc.)
    # Attributes that job_search checks with "is not None" must default to None,
    # otherwise empty-string defaults trigger numeric/date filters that exclude all jobs.
    for _attr in (
        "title", "company", "location", "remote", "on_site", "hybrid",
        "employment_type", "seniority", "skills", "description_keywords",
        "min_experience", "max_experience", "min_salary", "posted_after",
    ):
        if not hasattr(payload, _attr):
            setattr(payload, _attr, None)

    jobs = job_search(db, query, payload)

    existing_score_job_ids = (
        db.query(models.JobMatchScore.job_id)
        .filter(models.JobMatchScore.user_id == user_id)
        .all()
    )
    existing_score_job_ids = {jid for (jid,) in existing_score_job_ids}

    candidate = build_candidate_dict(db, user_id)
    newly_scored_jobs = []

    for job in jobs:
        if job.id in existing_score_job_ids or job.job_status != "active" or job.is_deleted:
            continue

        match_obj = upsert_match(db, job, candidate)
        score_val = match_obj.match_score if match_obj else 0

        if score_val >= cutoff_score:
            newly_scored_jobs.append(job)

    if newly_scored_jobs:
        db.commit()

    return len(newly_scored_jobs)


def job_alert_digest(db: Session, user_id: int, threshold: Optional[float] = None) -> int:
    """Create at most one in-app digest per user per calendar day.

    Executes enabled saved searches, scores matching jobs, and counts active jobs
    scored at or above ``threshold`` (0-100). Returns 1 when a notification was
    created, 0 when there was nothing to report or a digest was already sent today.
    Idempotent by construction so a retried scheduler run cannot spam the user.
    """
    from datetime import date, datetime, timedelta, timezone

    cutoff_score = (settings.MEDIUM_RELEVANCE_THRESHOLD * 100.0) if threshold is None else threshold
    now = datetime.now(timezone.utc)
    title = f"New job matches ({now.date().isoformat()})"

    digest_rows = (
        db.query(models.Notification)
        .filter(
            models.Notification.user_id == user_id,
            models.Notification.title.like("New job matches%"),
        )
        .order_by(models.Notification.created_at.desc(), models.Notification.id.desc())
        .all()
    )
    already = next((row for row in digest_rows if row.title == title), None)
    if already is not None:
        return 0

    # A score is "new" for this digest only if it was created after the previous
    # digest (or in the last 24h if no digest exists yet).  Using the score's
    # own created_at keeps the signal per user instead of mutating shared jobs.
    last_digest = digest_rows[0] if digest_rows else None
    since = _as_utc(last_digest.created_at) if last_digest is not None else now - timedelta(hours=24)

    enabled_saved_searches = (
        db.query(models.SavedSearch)
        .filter(
            models.SavedSearch.user_id == user_id,
            models.SavedSearch.is_alert_enabled == True,  # noqa: E712
            models.SavedSearch.is_deleted != True,  # noqa: E712
        )
        .all()
    )

    for ss in enabled_saved_searches:
        saved_search_run_job_search(db, ss.id, user_id)

    rows = db.query(models.JobMatchScore).join(
        models.Job, models.Job.id == models.JobMatchScore.job_id
    ).filter(
        models.JobMatchScore.user_id == user_id,
        models.JobMatchScore.match_score >= cutoff_score,
        models.JobMatchScore.is_deleted != True,  # noqa: E712
        models.JobMatchScore.created_at >= since,
        models.Job.job_status == "active",
        models.Job.is_deleted == False,  # noqa: E712
    ).all()
    if not rows:
        return 0

    top = max(rows, key=lambda r: r.match_score)
    db.add(models.Notification(
        user_id=user_id,
        channel="in_app",
        title=title,
        body=f"{len(rows)} active job(s) scored >= {cutoff_score:.0f}. Best match: {top.match_score:.0f}/100.",
        severity="info",
    ))
    db.commit()
    return 1
