"""Human-assisted application execution API (Phase 5)."""

from __future__ import annotations

import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from .. import models, schemas
from ..core import dependency
from ..db.session import get_db
from ..services.agent import assisted

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/agent/assisted", tags=["Human-Assisted Applications"])


def _uid(current: dict) -> int:
    return current["user"].id


def _item(db: Session, user_id: int, item_id: int):
    item = (
        db.query(models.AgentAssistedItem)
        .filter_by(id=item_id, user_id=user_id)
        .first()
    )
    if item is None:
        raise HTTPException(status_code=404, detail="Assisted application not found")
    return item


@router.get("/queue")
def queue(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    portal: Optional[str] = None,
    limit: int = Query(default=500, ge=1, le=2000),
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    items = assisted.list_items(db, _uid(current), status=status_filter, portal=portal, limit=limit)
    return {"items": [assisted.item_to_dict(item) for item in items], "total": len(items)}


@router.get("/counts")
def counts(current: dict = Depends(dependency.get_current_user), db: Session = Depends(get_db)):
    return assisted.counts(db, _uid(current))


@router.get("/registry")
def registry(
    limit: int = Query(default=500, ge=1, le=2000),
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    rows = assisted.registry_rows(db, _uid(current), limit=limit)
    return {"items": rows, "total": len(rows)}


@router.post("/reconcile")
def reconcile(current: dict = Depends(dependency.get_current_user), db: Session = Depends(get_db)):
    return assisted.reconcile(db, _uid(current))


@router.post("/seed-facts")
def seed_facts(current: dict = Depends(dependency.get_current_user), db: Session = Depends(get_db)):
    count = assisted.seed_candidate_facts(db, _uid(current))
    db.commit()
    return {"seeded": count}


@router.post("/seed-fixtures", status_code=status.HTTP_201_CREATED)
def seed_fixtures(
    payload: schemas.AssistedSeedFixturesIn,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    result = assisted.seed_fixtures(db, _uid(current), payload.base_url)
    db.commit()
    return result


@router.post("/import", status_code=status.HTTP_201_CREATED)
def import_queue(
    payload: schemas.AssistedImportIn,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    result = assisted.import_items(db, _uid(current), [row.model_dump() for row in payload.rows])
    db.commit()
    return result


def _browser():
    from ..services.agent.browser_client import BrowserClient

    return BrowserClient(timeout=180)


@router.post("/items/{item_id}/open")
def open_item(
    item_id: int,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    item = _item(db, _uid(current), item_id)
    try:
        result = assisted.open_in_chrome(db, _uid(current), item, _browser())
    except Exception as exc:  # noqa: BLE001 - report browser problems cleanly
        db.rollback()
        raise HTTPException(status_code=503, detail=f"Could not open the application in Chrome: {exc}") from None
    db.commit()
    return result


@router.post("/items/{item_id}/pause")
def pause_item(
    item_id: int,
    payload: schemas.AssistedPauseIn,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    item = _item(db, _uid(current), item_id)
    result = assisted.pause(item, payload.reason or "Paused for human verification")
    db.commit()
    return result


@router.post("/items/{item_id}/resume")
def resume_item(
    item_id: int,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    item = _item(db, _uid(current), item_id)
    try:
        result = assisted.resume(db, _uid(current), item, _browser())
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        raise HTTPException(status_code=503, detail=f"Could not re-check the page: {exc}") from None
    db.commit()
    return result


@router.post("/items/{item_id}/preview")
def preview_item(
    item_id: int,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    item = _item(db, _uid(current), item_id)
    result = assisted.preview(db, _uid(current), item)
    db.commit()
    return result


@router.post("/items/{item_id}/submit")
def submit_item(
    item_id: int,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    item = _item(db, _uid(current), item_id)
    try:
        result = assisted.submit(db, _uid(current), item, _browser())
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        raise HTTPException(status_code=503, detail=f"Submit failed unexpectedly: {exc}") from None
    db.commit()
    return result


@router.post("/items/{item_id}/verify")
def verify_item(
    item_id: int,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    item = _item(db, _uid(current), item_id)
    try:
        result = assisted.verify(db, _uid(current), item, _browser())
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        raise HTTPException(status_code=503, detail=f"Verification failed unexpectedly: {exc}") from None
    db.commit()
    return result


@router.post("/items/{item_id}/followup")
def followup_item(
    item_id: int,
    payload: schemas.AssistedFollowupIn,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    item = _item(db, _uid(current), item_id)
    result = assisted.mark_followup(db, item, payload.note or "Manual follow-up required")
    db.commit()
    return result
