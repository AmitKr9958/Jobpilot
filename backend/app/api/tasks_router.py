"""Machine-authenticated maintenance task endpoint.

Called by the GitHub Actions scheduler (``.github/workflows/scheduler.yml``) — or
by any cron runner — with a bearer token configured through ``SCHEDULER_TOKEN``.

Security model:
* The token never appears in the request body and is never logged.
* An unset/empty ``SCHEDULER_TOKEN`` disables the endpoint entirely (fail closed),
  so a misconfigured deployment cannot be driven by anonymous callers.
* Only a fixed allowlist of task types can run; nothing is user-supplied beyond
  the task name.
"""

from __future__ import annotations

import hmac
import logging
import os
from typing import Any, Dict

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from .. import models
from ..config import settings
from ..db.session import get_db
from ..services import system_services

router = APIRouter(tags=["Tasks"])
logger = logging.getLogger(__name__)

TASK_REFRESH_SAVED = "refresh_saved_jobs"
TASK_CLEANUP_EXPIRED = "cleanup_expired_jobs"
TASK_SCORE_BOOST = "score_boost"
TASK_SEND_ALERTS = "send_job_alerts"

# Keep this list aligned with .github/workflows/scheduler.yml.
ALLOWED_TASKS = (
    TASK_REFRESH_SAVED,
    TASK_CLEANUP_EXPIRED,
    TASK_SCORE_BOOST,
    TASK_SEND_ALERTS,
)


class TaskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_type: str = Field(min_length=1, max_length=64)


class TaskResult(BaseModel):
    task_type: str
    users_processed: int
    affected: int
    users_failed: int = 0


def require_scheduler_token(authorization: str | None = Header(default=None)) -> None:
    """Constant-time bearer check; empty configured token rejects everything."""
    # Environment wins so a deployment (or a test) can set the token without a
    # code path that depends on which module instance holds the settings object.
    expected = (os.environ.get("SCHEDULER_TOKEN") or settings.SCHEDULER_TOKEN or "").strip()
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Scheduler endpoint disabled: SCHEDULER_TOKEN is not configured.",
        )
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    supplied = authorization.split(" ", 1)[1].strip()
    if not hmac.compare_digest(supplied, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid scheduler token.",
            headers={"WWW-Authenticate": "Bearer"},
        )


@router.post("/run", response_model=TaskResult, dependencies=[Depends(require_scheduler_token)])
def run_task(payload: TaskRequest, db: Session = Depends(get_db)) -> Dict[str, Any]:
    task = payload.task_type.strip()
    if task not in ALLOWED_TASKS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unsupported task_type. Allowed: {', '.join(ALLOWED_TASKS)}",
        )

    user_ids = [
        row[0]
        for row in db.query(models.User.id)
        .filter(models.User.is_active == True, models.User.is_deleted != True)  # noqa: E712
        .all()
    ]
    affected = 0
    processed = 0
    failed = 0
    if task == TASK_CLEANUP_EXPIRED:
        try:
            affected = system_services.job_cleanup_expired(db)
            processed = len(user_ids)
        except Exception:
            logger.exception("Scheduler task %s failed", task)
            db.rollback()
            failed = 1
    else:
        for uid in user_ids:
            try:
                if task == TASK_REFRESH_SAVED:
                    affected += system_services.saved_job_refresh(db, uid)
                elif task == TASK_SCORE_BOOST:
                    affected += system_services.job_score_boost(db, uid)
                elif task == TASK_SEND_ALERTS:
                    affected += system_services.job_alert_digest(db, uid)
                processed += 1
            except Exception:  # one bad user must not abort the whole run
                logger.exception("Scheduler task %s failed for user_id=%s", task, uid)
                db.rollback()
                failed += 1

    logger.info(
        "Scheduler task %s: users=%d failed=%d affected=%d",
        task,
        processed,
        failed,
        affected,
    )
    if processed == 0 and failed > 0:
        # A 200 with all work rolled back makes GitHub Actions mark a failed
        # scheduler run as successful.  Surface total failure to machine
        # callers; partial failures remain visible in users_failed for retries.
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Scheduler task {task} failed for every attempted user",
        )
    return {
        "task_type": task,
        "users_processed": processed,
        "affected": affected,
        "users_failed": failed,
    }
