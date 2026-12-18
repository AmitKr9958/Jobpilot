"""Admin overview API (role-gated, read-only aggregates).

Only ``admin``/``superadmin`` can read this. It exposes counts, never rows, so it
cannot leak another user's data even if a UI bug renders it. No writes, no
user-management actions — those need a separate, reviewed design.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import models
from ..core import dependency
from ..db.session import get_db

router = APIRouter(prefix="/admin", tags=["Admin"])


def _require_admin(current: dict) -> None:
    role = getattr(current.get("user"), "role", None)
    if role not in ("admin", "superadmin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Admin role required"
        )


@router.get("/overview")
def overview(
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    _require_admin(current)

    def count(model) -> int:
        query = db.query(func.count(model.id))
        if hasattr(model, "is_deleted"):
            query = query.filter(model.is_deleted != True)  # noqa: E712
        return int(query.scalar() or 0)

    job_status = dict(
        db.query(models.AgentJob.status, func.count(models.AgentJob.id))
        .group_by(models.AgentJob.status)
        .all()
    )
    assisted_status = dict(
        db.query(models.AgentAssistedItem.status, func.count(models.AgentAssistedItem.id))
        .group_by(models.AgentAssistedItem.status)
        .all()
    )
    applications_by_status = dict(
        db.query(models.Application.status, func.count(models.Application.id))
        .group_by(models.Application.status)
        .all()
    )

    return {
        "counts": {
            "users": count(models.User),
            "jobs": count(models.Job),
            "applications": count(models.Application),
            "resumes": count(models.Resume),
            "agent_jobs": count(models.AgentJob),
            "assisted_items": count(models.AgentAssistedItem),
            "attempts": count(models.AgentAttempt),
        },
        "agent_jobs_by_status": job_status,
        "assisted_by_status": assisted_status,
        "applications_by_status": applications_by_status,
        "read_only": True,
        "role": getattr(current.get("user"), "role", None),
    }
