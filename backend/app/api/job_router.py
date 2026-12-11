"""Jobs discovery + matching router."""

from __future__ import annotations

import logging
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from .. import models, schemas, services
from ..core import dependency
from ..db import session as db_session

router = APIRouter(prefix="", tags=["Jobs"])

logger = logging.getLogger("jobpilot.pro.jobs")


from ..db.session import get_db


@router.post("", response_model=schemas.JobRead, status_code=status.HTTP_201_CREATED)
def create_job(payload: schemas.JobCreate, current: dict = Depends(dependency.require_admin), db: Session = Depends(get_db)):
    job = services.job.create(db, payload)
    db.commit()
    return job


@router.post("/bulk", response_model=schemas.JobBulkCreateOut)
def bulk_create(payload: schemas.JobBulkCreate, current: dict = Depends(dependency.require_admin), db: Session = Depends(get_db)):
    created, failed = services.job.create_bulk(db, payload)
    db.commit()
    return {
        "created": [schemas.JobRead.model_validate(j) for j in created],
        "failed": failed,
        "created_count": len(created),
        "failed_count": len(failed),
    }


@router.post("/discover", response_model=schemas.JobDiscoverOut)
async def discover_jobs(
    payload: schemas.JobDiscoverIn,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    """Pull live jobs from enabled public providers and persist real records.

    Provider failures are returned in ``unavailable`` instead of being hidden.
    No synthetic records are created, and every record keeps its source URL.
    """
    source_jobs, unavailable = await services.job_sources.discover(
        keywords=payload.keywords,
        location=payload.location,
        sources=payload.sources,
        limit=payload.limit,
    )

    created = 0
    existing = 0
    by_source: dict[str, int] = {}
    attribution: set[str] = set()
    saved: list[models.Job] = []
    seen_urls: set[str] = set()
    seen_externs: set[tuple[str, str]] = set()

    for source_job in source_jobs:
        if source_job.url in seen_urls:
            continue
        ext_key = (source_job.source, source_job.extern_id) if source_job.extern_id else None
        if ext_key and ext_key in seen_externs:
            continue
        seen_urls.add(source_job.url)
        if ext_key:
            seen_externs.add(ext_key)

        attribution.add(source_job.source_name or source_job.source)
        by_source[source_job.source] = by_source.get(source_job.source, 0) + 1

        current_job = db.query(models.Job).filter(models.Job.url == source_job.url).first()
        if current_job is None and ext_key is not None:
            current_job = services.job.get_by_source_extern(db, source_job.source, source_job.extern_id)
        if current_job is not None:
            if getattr(current_job, "is_deleted", False):
                current_job.is_deleted = False
                current_job.deleted_at = None
            existing += 1
            saved.append(current_job)
            continue

        company_id = None
        if source_job.company_name:
            cname = source_job.company_name[:255].strip()
            company = (
                db.query(models.Company)
                .filter(func.lower(models.Company.name) == cname.lower())
                .first()
            )
            if company is None:
                try:
                    with db.begin_nested():
                        company = models.Company(name=cname)
                        db.add(company)
                        db.flush()
                except IntegrityError:
                    company = (
                        db.query(models.Company)
                        .filter(func.lower(models.Company.name) == cname.lower())
                        .first()
                    )
            if company is not None:
                if getattr(company, "is_deleted", False):
                    company.is_deleted = False
                    company.deleted_at = None
                company_id = company.id

        try:
            with db.begin_nested():
                job = services.job.create(
                    db,
                    schemas.JobCreate(**source_job.as_job_create(), company_id=company_id),
                )
            saved.append(job)
            created += 1
        except IntegrityError:
            dup = db.query(models.Job).filter(models.Job.url == source_job.url).first()
            if dup is None and ext_key is not None:
                dup = services.job.get_by_source_extern(db, source_job.source, source_job.extern_id)
            if dup is not None:
                existing += 1
                saved.append(dup)

    db.commit()
    items = [schemas.JobRead.model_validate(job) for job in saved]
    return {
        "jobs": items,
        "created": created,
        "existing": existing,
        "unavailable": unavailable,
        "sources": by_source,
        "attribution": sorted(attribution),
    }


@router.get("/sources")
def job_sources(current: dict = Depends(dependency.get_current_user)):
    """List the supported providers and whether each one needs credentials."""
    return {"sources": services.job_sources.supported_sources()}


@router.get("/recent/me", response_model=List[schemas.RecentlyViewedJobRead])
def list_recently_viewed(
    limit: int = Query(20, ge=1, le=50),
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(models.RecentlyViewedJob)
        .options(joinedload(models.RecentlyViewedJob.job).joinedload(models.Job.company))
        .join(models.Job, models.Job.id == models.RecentlyViewedJob.job_id)
        .filter(
            models.RecentlyViewedJob.user_id == current["user"].id,
            models.Job.is_deleted != True,  # noqa: E712
        )
        .order_by(models.RecentlyViewedJob.viewed_at.desc())
        .limit(limit)
        .all()
    )
    return [
        {"job": schemas.JobRead.model_validate(r.job), "viewed_at": r.viewed_at}
        for r in rows
        if r.job is not None
    ]


@router.get("/recommended", response_model=List[schemas.RecommendedJob])
def recommended_jobs(
    limit: int = Query(20, ge=1, le=50),
    scan: int = Query(100, ge=10, le=100),
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    """Rank active registry jobs for the authenticated candidate.

    Ranking is deterministic (skills/experience/location/... weights) and every
    entry carries its factor scores and rationale so the recommendation is
    explainable without an AI provider.
    """
    jobs = (
        db.query(models.Job)
        .options(joinedload(models.Job.company))
        .filter(
            models.Job.is_deleted != True,  # noqa: E712
            models.Job.job_status == "active",
        )
        .order_by(models.Job.id.desc())
        .limit(scan)
        .all()
    )
    if not jobs:
        return []

    user = current["user"]
    candidate = _build_candidate(db, user.id)
    scored: list[tuple[models.Job, models.JobMatchScore]] = []
    for job in jobs:
        try:
            row = services.match.upsert_match(db, job, candidate)
            scored.append((job, row))
        except Exception:  # noqa: BLE001 - one bad record must not break recommendations
            continue
    db.commit()

    scored.sort(
        key=lambda pair: (
            pair[1].match_percent if pair[1].match_percent is not None else -1,
            pair[0].posted_date or pair[0].created_at,
            pair[0].id,
        ),
        reverse=True,
    )
    return [
        {
            "job": schemas.JobRead.model_validate(job),
            "match": schemas.JobMatchRead.model_validate(row),
        }
        for job, row in scored[:limit]
    ]


@router.post("/{job_id}/view")
def record_job_view(
    job_id: int,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    from datetime import datetime, timezone

    job = services.job.get_by_id(db, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    existing = (
        db.query(models.RecentlyViewedJob)
        .filter(
            models.RecentlyViewedJob.user_id == current["user"].id,
            models.RecentlyViewedJob.job_id == job_id,
        )
        .first()
    )
    now = datetime.now(timezone.utc)
    if existing is None:
        db.add(models.RecentlyViewedJob(user_id=current["user"].id, job_id=job_id, viewed_at=now))
    else:
        existing.viewed_at = now
    db.commit()
    return {"recorded": True, "job_id": job_id}


@router.get("", response_model=schemas.JobList)
def list_jobs(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    items, total = services.job.list_all(db, page, page_size)
    return {"total": total, "page": page, "page_size": page_size, "items": [schemas.JobRead.model_validate(j) for j in items]}


@router.get("/{job_id}", response_model=schemas.JobRead)
def get_job(job_id: int, current: dict = Depends(dependency.get_current_user), db: Session = Depends(get_db)):
    job = services.job.get_by_id(db, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@router.get("/{job_id}/duplicates", response_model=List[schemas.JobDuplicate])
def duplicate_candidates(
    job_id: int,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    """Return likely duplicates of a job with evidence. Nothing is merged."""
    job = services.job.get_by_id(db, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    candidates = (
        db.query(models.Job)
        .options(joinedload(models.Job.company))
        .filter(
            models.Job.id != job_id,
            models.Job.is_deleted != True,  # noqa: E712
        )
        .order_by(models.Job.id.desc())
        .limit(300)
        .all()
    )
    found = services.job_dedupe.find_duplicates(job, candidates)
    return [
        {
            "job": schemas.JobRead.model_validate(item["job"]),
            "decision": item["decision"],
            "score": item["score"],
            "evidence": item["evidence"],
        }
        for item in found
    ]


@router.get("/{job_id}/match", response_model=schemas.JobMatchRead)
def match_job(job_id: int, current: dict = Depends(dependency.get_current_user), db: Session = Depends(get_db)):
    job = services.job.get_by_id(db, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    # Build candidate from user profile + preferences + skills + work experience
    user = current["user"]
    candidate = _build_candidate(db, user.id)
    match = services.match.upsert_match(db, job, candidate)
    db.commit()
    return schemas.JobMatchRead.model_validate(match)


@router.post("/{job_id}/match/recompute", response_model=schemas.JobMatchRead)
def recompute_match(job_id: int, current: dict = Depends(dependency.get_current_user), db: Session = Depends(get_db)):
    job = services.job.get_by_id(db, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    user = current["user"]
    candidate = _build_candidate(db, user.id)
    match = services.match.upsert_match(db, job, candidate)
    db.commit()
    return schemas.JobMatchRead.model_validate(match)


@router.post("/{job_id}/match/ai", response_model=schemas.JobMatchRead)
def recompute_match_with_ai(
    job_id: int,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    """Explainable AI-enhanced match using the provider routed to `job_matching`.

    Falls back to the deterministic score when no AI provider answers, so the
    endpoint is always usable offline.
    """
    from ..services import ai_config, ai_match

    job = services.job.get_by_id(db, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    user = current["user"]
    candidate = _build_candidate(db, user.id)
    ai_config.activate_target(user.id, "job_matching", db=db)
    try:
        match = ai_match.upsert_ai_match(db, job, candidate)
    except ai_config.ProviderValidationError:
        # A broken provider selection is a configuration error the user can fix;
        # returning a silent deterministic score would hide it.
        raise
    except Exception:  # noqa: BLE001 - never fail the match request
        logger.warning("AI match failed; using deterministic score")
        match = services.match.upsert_match(db, job, candidate)
    finally:
        ai_config.reset_target()
    db.commit()
    db.refresh(match)
    return schemas.JobMatchRead.model_validate(match)


@router.post("/match/batch", response_model=schemas.JobMatchBatchOut)
def batch_match_jobs(
    payload: schemas.JobMatchBatchIn,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    """Compute or return match scores for up to 50 job IDs in a single request."""
    from sqlalchemy.exc import IntegrityError, OperationalError

    user = current["user"]
    seen: list[int] = []
    seen_set: set[int] = set()
    for jid in payload.job_ids:
        if jid not in seen_set:
            seen_set.add(jid)
            seen.append(jid)

    # Canonical ascending order prevents lock-order inversion deadlocks when
    # concurrent page loads or discovery calls score overlapping job sets.
    ordered_seen = sorted(seen)

    jobs = (
        db.query(models.Job)
        .filter(
            models.Job.id.in_(ordered_seen),
            models.Job.is_deleted != True,  # noqa: E712
            models.Job.job_status != "deleted",
        )
        .all()
        if ordered_seen
        else []
    )
    jobs_by_id = {j.id: j for j in jobs}
    missing = [jid for jid in seen if jid not in jobs_by_id]
    present_ordered = [jid for jid in ordered_seen if jid in jobs_by_id]

    for attempt in range(3):
        existing_scores: dict[int, models.JobMatchScore] = {}
        if not payload.recompute and present_ordered:
            rows = (
                db.query(models.JobMatchScore)
                .filter(
                    models.JobMatchScore.user_id == user.id,
                    models.JobMatchScore.job_id.in_(present_ordered),
                    models.JobMatchScore.is_deleted != True,  # noqa: E712
                )
                .all()
            )
            existing_scores = {r.job_id: r for r in rows}

        candidate = None
        results_by_id: dict[int, schemas.JobMatchRead] = {}
        dirty = False
        try:
            for jid in present_ordered:
                job = jobs_by_id[jid]
                score_row = None if payload.recompute else existing_scores.get(jid)
                if score_row is None:
                    if candidate is None:
                        candidate = _build_candidate(db, user.id)
                    score_row = services.match.upsert_match(db, job, candidate)
                    dirty = True
                results_by_id[jid] = schemas.JobMatchRead.model_validate(score_row)

            if dirty:
                db.commit()
            out_matches = [results_by_id[jid] for jid in seen if jid in results_by_id]
            return schemas.JobMatchBatchOut(matches=out_matches, missing_job_ids=missing)
        except (OperationalError, IntegrityError):
            db.rollback()
            if attempt == 2:
                raise
    return schemas.JobMatchBatchOut(matches=[], missing_job_ids=missing)


@router.post("/search", response_model=List[schemas.JobRead])
def search_jobs(payload: schemas.JobSearch, current: dict = Depends(dependency.get_current_user), db: Session = Depends(get_db)):
    """Search jobs by title/description keywords with advanced filters."""
    jobs = services.job.search(db, payload.keywords, payload)
    return [schemas.JobRead.model_validate(j) for j in jobs]


def _build_candidate(db: Session, user_id: int) -> dict:
    """Assemble the candidate facts used by the deterministic matcher."""
    return services.match.build_candidate_dict(db, user_id)
