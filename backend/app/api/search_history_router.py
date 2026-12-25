"""Job search-history and saved searches router."""

from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import models, schemas
from ..core import dependency
from ..db.session import get_db

router = APIRouter(prefix="", tags=["Search"])


@router.get("", response_model=List[schemas.JobSearchHistoryRead])
def list_search_history(current: dict = Depends(dependency.get_current_user), db: Session = Depends(get_db)):
    return (
        db.query(models.JobSearchHistory)
        .filter(models.JobSearchHistory.user_id == current["user"].id)
        .order_by(models.JobSearchHistory.created_at.desc())
        .limit(100)
        .all()
    )


@router.post("", response_model=schemas.JobSearchHistoryRead, status_code=status.HTTP_201_CREATED)
def record_search(payload: schemas.JobSearchHistoryCreate, current: dict = Depends(dependency.get_current_user), db: Session = Depends(get_db)):
    from .. import services as svc

    h = svc.search_history_add(db, current["user"].id, payload.query, payload.filters_json, payload.result_count)
    db.commit()
    db.refresh(h)
    return h


@router.get("/stats")
def search_stats(current: dict = Depends(dependency.get_current_user), db: Session = Depends(get_db)):
    total = (
        db.query(func.count(models.JobSearchHistory.id))
        .filter(models.JobSearchHistory.user_id == current["user"].id)
        .scalar()
        or 0
    )
    return {"user_id": current["user"].id, "searches_this_month": total}


@router.get("/saved", response_model=List[schemas.SavedSearchRead])
def list_saved_searches(current: dict = Depends(dependency.get_current_user), db: Session = Depends(get_db)):
    return (
        db.query(models.SavedSearch)
        .filter(
            models.SavedSearch.user_id == current["user"].id,
            models.SavedSearch.is_deleted != True,  # noqa: E712
        )
        .order_by(models.SavedSearch.created_at.desc())
        .limit(100)
        .all()
    )


@router.post("/saved", response_model=schemas.SavedSearchRead, status_code=status.HTTP_201_CREATED)
def create_saved_search(payload: schemas.SavedSearchCreate, current: dict = Depends(dependency.get_current_user), db: Session = Depends(get_db)):
    item = models.SavedSearch(
        user_id=current["user"].id,
        name=payload.name.strip(),
        query=payload.query.strip(),
        filters_json=payload.filters_json or "{}",
        is_alert_enabled=payload.is_alert_enabled,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


@router.patch("/saved/{saved_id}", response_model=schemas.SavedSearchRead)
def update_saved_search(saved_id: int, payload: schemas.SavedSearchUpdate, current: dict = Depends(dependency.get_current_user), db: Session = Depends(get_db)):
    item = (
        db.query(models.SavedSearch)
        .filter(
            models.SavedSearch.id == saved_id,
            models.SavedSearch.user_id == current["user"].id,
            models.SavedSearch.is_deleted != True,  # noqa: E712
        )
        .first()
    )
    if item is None:
        raise HTTPException(status_code=404, detail="Saved search not found")
    for field, value in payload.model_dump(exclude_none=True).items():
        setattr(item, field, value)
    db.commit()
    db.refresh(item)
    return item


@router.delete("/saved/{saved_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_saved_search(saved_id: int, current: dict = Depends(dependency.get_current_user), db: Session = Depends(get_db)):
    item = (
        db.query(models.SavedSearch)
        .filter(
            models.SavedSearch.id == saved_id,
            models.SavedSearch.user_id == current["user"].id,
            models.SavedSearch.is_deleted != True,  # noqa: E712
        )
        .first()
    )
    if item is None:
        raise HTTPException(status_code=404, detail="Saved search not found")
    item.soft_delete()
    db.commit()
    return None


@router.post("/saved/{saved_id}/restore", response_model=schemas.SavedSearchRead)
def restore_saved_search(saved_id: int, current: dict = Depends(dependency.get_current_user), db: Session = Depends(get_db)):
    """Restore a soft-deleted saved search owned by the current user.

    The lookup intentionally includes deleted rows, but still scopes by
    user_id.  Another user's saved-search id is indistinguishable from a
    missing id (404) to avoid leaking ownership.
    """
    item = (
        db.query(models.SavedSearch)
        .filter(
            models.SavedSearch.id == saved_id,
            models.SavedSearch.user_id == current["user"].id,
        )
        .first()
    )
    if item is None:
        raise HTTPException(status_code=404, detail="Saved search not found")
    if item.is_deleted:
        item.restore()
        db.commit()
        db.refresh(item)
    return item
