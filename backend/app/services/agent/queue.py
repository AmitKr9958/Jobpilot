"""Agent job queue: Google Sheets intake → local authoritative queue.

The local database is authoritative. Sheets rows are mirrored with a stable
``dedupe_key`` so repeated syncs (and repeated sheet rows) can never enqueue the
same vacancy twice for one user.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy import func
from sqlalchemy.orm import Session

from ... import models
from . import sheets
from .contracts import (
    JOB_DUPLICATE,
    JOB_FAILED,
    JOB_PENDING,
    JOB_PROCESSING,
    JOB_SKIPPED,
    SheetRow,
)

_TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "gclid", "fbclid", "ref", "referrer", "source", "trk",
}


def canonical_url(url: str) -> str:
    raw = (url or "").strip()
    if not raw:
        return ""
    try:
        parts = urlsplit(raw)
    except ValueError:
        return raw.lower()
    query = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if k.lower() not in _TRACKING_PARAMS
    ]
    path = re.sub(r"/+$", "", parts.path) or "/"
    return urlunsplit(
        (parts.scheme.lower(), parts.netloc.lower(), path, urlencode(query), "")
    )


def dedupe_key_for(url: str, external_job_id: Optional[str] = None) -> str:
    ext = (external_job_id or "").strip()
    if ext:
        return f"ext:{ext}"[:200]
    canonical = canonical_url(url)
    if not canonical:
        return ""
    return "url:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:40]


def _parse_priority(value: str, default: int = 3) -> int:
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        lowered = (value or "").strip().lower()
        return {"high": 1, "medium": 3, "low": 5, "urgent": 1}.get(lowered, default)
    return min(max(number, 1), 9)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def get_settings(db: Session, user_id: int) -> models.AgentSettings:
    """Return (creating if needed) the per-user agent settings row."""
    settings_row = (
        db.query(models.AgentSettings)
        .filter(models.AgentSettings.user_id == user_id)
        .first()
    )
    if settings_row is None:
        settings_row = models.AgentSettings(user_id=user_id)
        db.add(settings_row)
        db.flush()
    return settings_row


def job_from_sheet_row(db: Session, user_id: int, row: SheetRow) -> Tuple[models.AgentJob, bool]:
    """Insert or update the local job mirroring one sheet row. Returns (job, created)."""
    url = row.get("Job_URL")
    external_id = row.get("Job_ID")
    key = dedupe_key_for(url, external_id)
    if not key:
        raise ValueError("Job row has neither Job_ID nor Job_URL")
    job = (
        db.query(models.AgentJob)
        .filter(models.AgentJob.user_id == user_id, models.AgentJob.dedupe_key == key)
        .first()
    )
    created = job is None
    if created:
        job = models.AgentJob(user_id=user_id, dedupe_key=key, url=url)
        db.add(job)

    job.source = "google_sheets"
    job.external_job_id = external_id or job.external_job_id
    job.sheet_row_key = row.row_key or job.sheet_row_key
    job.url = url or job.url
    job.company = row.get("Company") or job.company
    job.title = row.get("Job_Title") or job.title
    job.location = row.get("Location") or None
    job.description = row.get("Job_Description") or None
    job.employment_type = row.get("Employment_Type") or None
    job.salary_range = row.get("Salary_Range") or None
    job.priority = _parse_priority(row.get("Application_Priority"), job.priority or 3)
    job.raw_payload_json = json.dumps(row.values, ensure_ascii=False)[:20000]

    sheet_status = (row.get("Application_Status") or "").strip().lower()
    if created:
        job.status = JOB_PENDING
    elif sheet_status in {"submitted", "unconfirmed"} and job.status not in {
        "submitted",
        "unconfirmed",
    }:
        # The sheet is a report; never downgrade a local terminal state because a
        # human-edited sheet says something else.
        pass
    db.flush()
    return job, created


def add_manual_job(db: Session, user_id: int, payload: Dict[str, Any]) -> models.AgentJob:
    url = str(payload.get("url") or "").strip()
    if not url:
        raise ValueError("url is required")
    key = dedupe_key_for(url, payload.get("external_job_id"))
    existing = (
        db.query(models.AgentJob)
        .filter(models.AgentJob.user_id == user_id, models.AgentJob.dedupe_key == key)
        .first()
    )
    if existing is not None:
        return existing
    job = models.AgentJob(
        user_id=user_id,
        dedupe_key=key,
        url=url,
        source="manual",
        external_job_id=(str(payload.get("external_job_id")) if payload.get("external_job_id") else None),
        company=payload.get("company"),
        title=payload.get("title"),
        location=payload.get("location"),
        description=payload.get("description"),
        employment_type=payload.get("employment_type"),
        salary_range=payload.get("salary_range"),
        priority=_parse_priority(payload.get("priority"), 3),
        status=JOB_PENDING,
    )
    db.add(job)
    db.flush()
    return job


def sync_from_sheets(db: Session, user_id: int, *, limit: int = 100) -> Dict[str, Any]:
    """Read pending sheet rows and mirror them into the local queue."""
    settings_row = get_settings(db, user_id)
    result: Dict[str, Any] = {"imported": 0, "updated": 0, "skipped": 0, "errors": []}
    if not sheets.is_configured(db, user_id):
        result["errors"].append("Google Sheets is not configured")
        return result

    rows = sheets.read_rows(db, user_id, only_pending=True, limit=limit)
    for row in rows:
        try:
            job, created = job_from_sheet_row(db, user_id, row)
            result["imported" if created else "updated"] += 1
        except Exception as exc:  # noqa: BLE001 - one bad row must not stop the sync
            result["errors"].append(
                {"row": row.row_key, "error": f"{type(exc).__name__}: {exc}"[:300]}
            )
    settings_row.sheets_last_sync_at = _now()
    if rows:
        settings_row.sheets_sync_cursor = rows[-1].row_key
    db.flush()
    return result


def list_jobs(
    db: Session,
    user_id: int,
    *,
    status: Optional[str] = None,
    limit: int = 100,
) -> List[models.AgentJob]:
    query = db.query(models.AgentJob).filter(
        models.AgentJob.user_id == user_id,
        models.AgentJob.is_deleted != True,  # noqa: E712
    )
    if status:
        query = query.filter(models.AgentJob.status == status)
    return (
        query.order_by(models.AgentJob.priority.asc(), models.AgentJob.id.asc())
        .limit(min(max(limit, 1), 500))
        .all()
    )


def claim_next_job(db: Session, user_id: int) -> Optional[models.AgentJob]:
    """Atomically claim the highest-priority pending job.

    Uses a conditional UPDATE so a second worker cannot claim the same row.
    """
    now = _now()
    candidates = (
        db.query(models.AgentJob.id)
        .filter(
            models.AgentJob.user_id == user_id,
            models.AgentJob.status == JOB_PENDING,
            models.AgentJob.is_deleted != True,  # noqa: E712
            (models.AgentJob.next_attempt_at.is_(None))
            | (models.AgentJob.next_attempt_at <= now),
        )
        .order_by(models.AgentJob.priority.asc(), models.AgentJob.id.asc())
        .limit(5)
        .all()
    )
    for (job_id,) in candidates:
        updated = (
            db.query(models.AgentJob)
            .filter(
                models.AgentJob.id == job_id,
                models.AgentJob.status == JOB_PENDING,
            )
            .update(
                {
                    models.AgentJob.status: JOB_PROCESSING,
                    models.AgentJob.last_processed_at: now,
                    models.AgentJob.attempts: models.AgentJob.attempts + 1,
                },
                synchronize_session=False,
            )
        )
        if updated == 1:
            db.flush()
            return (
                db.query(models.AgentJob)
                .filter(models.AgentJob.id == job_id)
                .first()
            )
    return None


def release_job(
    db: Session,
    job: models.AgentJob,
    status: str,
    *,
    error: Optional[str] = None,
    retry_in_seconds: Optional[int] = None,
) -> None:
    job.status = status
    job.last_error = (error[:4000] if error else None)
    job.last_processed_at = _now()
    if retry_in_seconds is not None:
        job.next_attempt_at = _now() + timedelta(seconds=retry_in_seconds)
    db.flush()


def mark_duplicate(db: Session, job: models.AgentJob, existing_job_id: int) -> None:
    release_job(
        db,
        job,
        JOB_DUPLICATE,
        error=f"Same vacancy already queued as job #{existing_job_id}",
    )


def find_duplicate(db: Session, user_id: int, job: models.AgentJob) -> Optional[models.AgentJob]:
    """Detect a second queue row targeting the same application URL."""
    canonical = canonical_url(job.url)
    if not canonical:
        return None
    for other in (
        db.query(models.AgentJob)
        .filter(
            models.AgentJob.user_id == user_id,
            models.AgentJob.id != job.id,
            models.AgentJob.is_deleted != True,  # noqa: E712
            models.AgentJob.status.in_(
                [JOB_PENDING, JOB_PROCESSING, "submitted", "unconfirmed"]
            ),
        )
        .all()
    ):
        if canonical_url(other.url) == canonical:
            return other
    return None


def stats(db: Session, user_id: int) -> Dict[str, int]:
    rows = (
        db.query(models.AgentJob.status, func.count(models.AgentJob.id))
        .filter(
            models.AgentJob.user_id == user_id,
            models.AgentJob.is_deleted != True,  # noqa: E712
        )
        .group_by(models.AgentJob.status)
        .all()
    )
    base = {
        "pending": 0,
        "processing": 0,
        "awaiting_input": 0,
        "ready_to_submit": 0,
        "submitted": 0,
        "unconfirmed": 0,
        "failed": 0,
        "skipped": 0,
        "duplicate": 0,
        "blocked": 0,
    }
    for status, count in rows:
        base[str(status)] = int(count)
    return base


def retry_job(db: Session, user_id: int, job_id: int) -> models.AgentJob:
    job = (
        db.query(models.AgentJob)
        .filter(
            models.AgentJob.id == job_id,
            models.AgentJob.user_id == user_id,
            models.AgentJob.is_deleted != True,  # noqa: E712
        )
        .first()
    )
    if job is None:
        raise LookupError("Job not found")
    if job.status in {"submitted", "unconfirmed"}:
        raise ValueError("This job was already submitted; retrying could duplicate the application")
    job.status = JOB_PENDING
    job.next_attempt_at = None
    job.last_error = None
    db.flush()
    return job


def skip_job(db: Session, user_id: int, job_id: int, reason: str = "Skipped by user") -> models.AgentJob:
    job = (
        db.query(models.AgentJob)
        .filter(
            models.AgentJob.id == job_id,
            models.AgentJob.user_id == user_id,
            models.AgentJob.is_deleted != True,  # noqa: E712
        )
        .first()
    )
    if job is None:
        raise LookupError("Job not found")
    if job.status in {"submitted", "unconfirmed"}:
        raise ValueError("A submitted application cannot be skipped")
    release_job(db, job, JOB_SKIPPED, error=reason)
    return job
