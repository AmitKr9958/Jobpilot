"""Autonomous Application Agent API (JobPilot 4.0)."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from .. import models, schemas
from ..core import dependency
from ..db.session import get_db
from ..services.agent import knowledge, queue, service, sheets, worker
from ..services.agent.contracts import FactDraft

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/agent", tags=["Autonomous Agent"])


def _user_id(current: dict) -> int:
    return current["user"].id


def _not_implemented(feature: str):
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail=f"{feature} is not available in this build. Check the 4.0 implementation report.",
    )


def _job_or_404(db: Session, user_id: int, job_id: int) -> models.AgentJob:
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
        raise HTTPException(status_code=404, detail="Job not found")
    return job


# ---------------------------------------------------------------------------
# Status / settings
# ---------------------------------------------------------------------------
@router.get("/status")
def get_status(current: dict = Depends(dependency.get_current_user), db: Session = Depends(get_db)):
    return service.agent_status(db, _user_id(current))


@router.get("/settings")
def get_settings(current: dict = Depends(dependency.get_current_user), db: Session = Depends(get_db)):
    row = queue.get_settings(db, _user_id(current))
    db.commit()
    return service.settings_to_dict(row)


@router.put("/settings")
def update_settings(
    payload: schemas.AgentSettingsUpdate,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    row = service.update_settings(db, _user_id(current), payload.model_dump(exclude_none=True))
    db.commit()
    db.refresh(row)
    return service.settings_to_dict(row)


# ---------------------------------------------------------------------------
# Worker control
# ---------------------------------------------------------------------------
@router.post("/worker/start")
def worker_start(current: dict = Depends(dependency.get_current_user), db: Session = Depends(get_db)):
    result = service.start_worker_process(db, _user_id(current))
    db.commit()
    return result


@router.post("/worker/stop")
def worker_stop(current: dict = Depends(dependency.get_current_user), db: Session = Depends(get_db)):
    run = worker.current_run(db, _user_id(current))
    if run is None or run.status != "running":
        return {"stopped": False, "detail": "No worker is running"}
    worker.stop_run(db, run)
    db.commit()
    return {"stopped": True, "detail": "Stop requested; the worker exits after the current step"}


@router.post("/worker/pause")
def worker_pause(
    payload: Optional[Dict[str, Any]] = None,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    reason = (payload or {}).get("reason") if isinstance(payload, dict) else None
    worker.pause(db, _user_id(current), reason)
    db.commit()
    return {"paused": True, "worker": worker.worker_status(db, _user_id(current))}


@router.post("/worker/resume")
def worker_resume(current: dict = Depends(dependency.get_current_user), db: Session = Depends(get_db)):
    worker.resume_worker(db, _user_id(current))
    db.commit()
    return {"resumed": True, "worker": worker.worker_status(db, _user_id(current))}


@router.post("/worker/emergency-stop")
def worker_emergency_stop(
    current: dict = Depends(dependency.get_current_user), db: Session = Depends(get_db)
):
    worker.emergency_stop(db, _user_id(current))
    run = worker.current_run(db, _user_id(current))
    if run is not None and run.status == "running":
        worker.stop_run(db, run)
    db.commit()
    return {
        "emergency_stop": True,
        "detail": "Emergency stop active: no new submissions will start. Resume clears it.",
        "worker": worker.worker_status(db, _user_id(current)),
    }


@router.post("/run-once")
def run_once(current: dict = Depends(dependency.get_current_user), db: Session = Depends(get_db)):
    """Run exactly one queue item synchronously (manual testing / first run)."""
    result = service.run_once(db, _user_id(current))
    return result


# ---------------------------------------------------------------------------
# Jobs
# ---------------------------------------------------------------------------
@router.get("/jobs")
def list_jobs(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    limit: int = Query(default=100, ge=1, le=500),
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    jobs = queue.list_jobs(db, _user_id(current), status=status_filter, limit=limit)
    return {"items": [service.job_to_dict(job) for job in jobs], "total": len(jobs)}


@router.post("/jobs", status_code=status.HTTP_201_CREATED)
def create_job(
    payload: schemas.AgentJobCreate,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    try:
        job = queue.add_manual_job(db, _user_id(current), payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    db.commit()
    db.refresh(job)
    return service.job_to_dict(job)


@router.delete("/jobs/{job_id}")
def skip_job(
    job_id: int,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    try:
        queue.skip_job(db, _user_id(current), job_id)
    except LookupError:
        raise HTTPException(status_code=404, detail="Job not found") from None
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    db.commit()
    return {"ok": True}


@router.post("/jobs/{job_id}/retry")
def retry_job(
    job_id: int,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    try:
        job = queue.retry_job(db, _user_id(current), job_id)
    except LookupError:
        raise HTTPException(status_code=404, detail="Job not found") from None
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    db.commit()
    db.refresh(job)
    return service.job_to_dict(job)


# ---------------------------------------------------------------------------
# Applications / evidence
# ---------------------------------------------------------------------------
@router.get("/applications")
def list_applications(
    limit: int = Query(default=100, ge=1, le=500),
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    items = service.list_applications(db, _user_id(current), limit=limit)
    return {"items": items, "total": len(items)}


@router.get("/applications/{application_id}")
def application_detail(
    application_id: int,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return service.application_detail(db, _user_id(current), application_id)
    except LookupError:
        raise HTTPException(status_code=404, detail="Application not found") from None


@router.get("/evidence/{application_id}")
def download_evidence(
    application_id: int,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    from fastapi.responses import FileResponse

    application = (
        db.query(models.AgentApplication)
        .filter(
            models.AgentApplication.id == application_id,
            models.AgentApplication.user_id == _user_id(current),
        )
        .first()
    )
    if application is None:
        raise HTTPException(status_code=404, detail="Application not found")
    if not application.evidence_path:
        raise HTTPException(status_code=404, detail="No evidence recorded for this application")
    path = Path(application.evidence_path)
    if not path.is_absolute():
        path = Path.cwd() / path
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Evidence file is no longer available")
    return FileResponse(
        path,
        media_type="application/json",
        filename=f"application-{application_id}-evidence.json",
        headers={"Cache-Control": "no-store"},
    )


# ---------------------------------------------------------------------------
# Missing information inbox
# ---------------------------------------------------------------------------
@router.get("/missing-info")
def missing_info(
    resolved: bool = Query(default=False),
    limit: int = Query(default=100, ge=1, le=500),
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    items = service.missing_info_list(db, _user_id(current), resolved=resolved, limit=limit)
    return {"items": items, "total": len(items)}


@router.post("/missing-info/{missing_id}/resolve")
def resolve_missing_info(
    missing_id: int,
    payload: schemas.MissingInfoResolveIn,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    try:
        result = service.resolve_missing_info(
            db,
            _user_id(current),
            missing_id,
            answer=payload.answer,
            approve_as_fact=payload.approve_as_fact,
        )
    except LookupError:
        raise HTTPException(status_code=404, detail="Missing-information entry not found") from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    db.commit()
    return result


# ---------------------------------------------------------------------------
# Knowledge base
# ---------------------------------------------------------------------------
@router.post("/knowledge/seed")
def seed_knowledge(
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    """(Re)build the professional knowledge base from the profile and résumé."""
    user_id = _user_id(current)
    try:
        seeded = knowledge.seed_from_profile_and_resume(db, user_id)
        baseline = knowledge.ensure_baseline_facts(db, user_id)
    except NotImplementedError:
        raise _not_implemented("The knowledge engine") from None
    db.commit()
    return {"seeded": seeded, "baseline": baseline}


@router.get("/knowledge")
def list_knowledge(
    category: Optional[str] = None,
    status_filter: Optional[str] = Query(default=None, alias="status"),
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return {"items": service.knowledge_list(db, _user_id(current), category=category, status=status_filter)}
    except NotImplementedError:
        raise _not_implemented("The knowledge engine") from None


@router.post("/knowledge", status_code=status.HTTP_201_CREATED)
def create_knowledge(
    payload: schemas.FactIn,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    try:
        fact = knowledge.upsert_fact(
            db,
            _user_id(current),
            FactDraft(
                category=payload.category,
                key=payload.key,
                value=payload.value,
                display_value=payload.display_value or str(payload.value),
                status=payload.status or "USER_APPROVED",
                source_document=payload.source_document or "user_entry",
                provenance={"entered_by": "user"},
            ),
        )
    except NotImplementedError:
        raise _not_implemented("The knowledge engine") from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    db.commit()
    return fact.to_dict()


@router.put("/knowledge/{fact_id}")
def update_knowledge(
    fact_id: int,
    payload: schemas.FactUpdate,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    user_id = _user_id(current)
    try:
        existing = next((fact for fact in knowledge.list_facts(db, user_id) if fact.id == fact_id), None)
    except NotImplementedError:
        raise _not_implemented("The knowledge engine") from None
    if existing is None:
        raise HTTPException(status_code=404, detail="Fact not found")
    value = payload.value if payload.value is not None else existing.value
    try:
        fact = knowledge.upsert_fact(
            db,
            user_id,
            FactDraft(
                category=existing.category,
                key=existing.key,
                value=value,
                display_value=payload.display_value or str(value),
                status=payload.status or existing.status,
                source_document=existing.source_document or "user_entry",
                provenance={"edited_by": "user"},
            ),
        )
    except NotImplementedError:
        raise _not_implemented("The knowledge engine") from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    db.commit()
    return fact.to_dict()


@router.delete("/knowledge/{fact_id}")
def delete_knowledge(
    fact_id: int,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    try:
        ok = knowledge.delete_fact(db, _user_id(current), fact_id)
    except NotImplementedError:
        raise _not_implemented("The knowledge engine") from None
    if not ok:
        raise HTTPException(status_code=404, detail="Fact not found")
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------------------
# Google Sheets
# ---------------------------------------------------------------------------
@router.post("/sheets/spreadsheet")
def set_spreadsheet(
    payload: schemas.SheetsSpreadsheetIn,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    row = service.update_settings(
        db, _user_id(current), {"sheets_spreadsheet_id": payload.spreadsheet_id, "sheets_enabled": True}
    )
    db.commit()
    db.refresh(row)
    return service.settings_to_dict(row)


@router.get("/sheets/oauth-url")
def sheets_oauth_url(
    redirect_uri: Optional[str] = None,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    try:
        url = sheets.oauth_start_url(db, _user_id(current), redirect_uri or "http://127.0.0.1:8000/api/v1/agent/sheets/oauth-callback")
    except NotImplementedError:
        raise _not_implemented("Google Sheets OAuth") from None
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=str(exc)) from None
    return {"url": url}


@router.post("/sheets/oauth-callback")
def sheets_oauth_callback(
    payload: schemas.SheetsOAuthCallbackIn,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    try:
        sheets.oauth_exchange_code(
            db,
            _user_id(current),
            payload.code,
            payload.redirect_uri or "http://127.0.0.1:8000/api/v1/agent/sheets/oauth-callback",
        )
    except NotImplementedError:
        raise _not_implemented("Google Sheets OAuth") from None
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=str(exc)) from None
    db.commit()
    return {"connected": True}


@router.post("/sheets/sync")
def sheets_sync(current: dict = Depends(dependency.get_current_user), db: Session = Depends(get_db)):
    try:
        result = queue.sync_from_sheets(db, _user_id(current))
    except NotImplementedError:
        raise _not_implemented("Google Sheets sync") from None
    db.commit()
    return result


@router.post("/sheets/disconnect")
def sheets_disconnect(current: dict = Depends(dependency.get_current_user), db: Session = Depends(get_db)):
    try:
        sheets.disconnect(db, _user_id(current))
    except NotImplementedError:
        raise _not_implemented("Google Sheets") from None
    row = queue.get_settings(db, _user_id(current))
    row.sheets_enabled = False
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------------------
# Activity
# ---------------------------------------------------------------------------
@router.get("/activity")
def activity(
    limit: int = Query(default=50, ge=1, le=500),
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    items = service.activity_list(db, _user_id(current), limit=limit)
    return {"items": items, "total": len(items)}
