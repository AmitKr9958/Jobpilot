"""Cover letters router."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from .. import models, schemas, services
from ..core import dependency
from ..db.session import get_db

logger = logging.getLogger(__name__)
router = APIRouter(prefix="", tags=["Cover Letters"])


def _job_or_404(db: Session, job_id: int) -> models.Job:
    job = services.job.get_by_id(db, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


def _hydrate_candidate_profile(db: Session, user_id: int, supplied: dict | None) -> dict:
    if supplied and any(v for v in supplied.values()):
        return supplied
    profile = db.query(models.UserProfile).filter(
        models.UserProfile.user_id == user_id,
        models.UserProfile.is_deleted != True,  # noqa: E712
    ).first()
    skills = services.work_experience.skill_get_by_user(db, user_id)
    exps = services.work_experience.work_get_by_user(db, user_id)
    return {
        "full_name": getattr(profile, "full_name", "") or "",
        "headline": getattr(profile, "headline", "") or "",
        "location": getattr(profile, "location", "") or "",
        "total_experience_years": getattr(profile, "total_experience_years", None),
        "bio_summary": getattr(profile, "bio_summary", "") or "",
        "skills": [s.name for s in skills if getattr(s, "name", None)],
        "experience": [
            f"{e.designation} at {e.company}" for e in exps[:5]
        ],
    }


@router.get("/me")
def my_cover_letters(
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    return (
        db.query(models.CoverLetter)
        .filter(
            models.CoverLetter.user_id == current["user"].id,
            models.CoverLetter.is_deleted != True,  # noqa: E712
        )
        .order_by(models.CoverLetter.created_at.desc())
        .all()
    )


@router.post("", response_model=schemas.CoverLetterRead, status_code=status.HTTP_201_CREATED)
def create_cover_letter(
    payload: schemas.CoverLetterCreate,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    _job_or_404(db, payload.job_id)
    if payload.resume_id is not None:
        owned = db.query(models.Resume).filter(
            models.Resume.id == payload.resume_id,
            models.Resume.user_id == current["user"].id,
            models.Resume.is_deleted != True,  # noqa: E712
        ).first()
        if owned is None:
            raise HTTPException(status_code=404, detail="Resume not found")
    letter = services.cover_letter_upsert(
        db, current["user"].id, payload.job_id, payload
    )
    db.commit()
    db.refresh(letter)
    return letter


@router.get("/{job_id}", response_model=schemas.CoverLetterRead)
def get_cover_letter(
    job_id: int,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    letter = services.cover_letter_get_by_user_and_job(
        db, current["user"].id, job_id
    )
    if not letter:
        raise HTTPException(status_code=404, detail="Cover letter not found")
    return letter


@router.post("/{job_id}/generate", response_model=schemas.CoverLetterRead)
async def generate_draft(
    job_id: int,
    payload: schemas.CoverLetterGenerateIn,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    """Draft a tailored cover letter with the configured AI model."""
    from ..services import ai_config, ai_providers

    _job_or_404(db, job_id)
    hydrated_profile = _hydrate_candidate_profile(db, current["user"].id, payload.profile)
    # Resolve the routed provider before the consent gate so the gate evaluates
    # the endpoint that will actually receive the data.
    ai_config.activate_target(current["user"].id, "cover_letter", db=db)
    try:
        ai_providers.enforce_hosted_consent(payload.hosted_consent)
        letter = await services.ai.generate_cover_letter(
            job_title=payload.job_title,
            job_description=payload.job_description,
            company_summary=payload.company_summary,
            profile=hydrated_profile,
            user_id=current["user"].id,
        )
    except HTTPException:
        # Consent (403) and configuration (409) errors are deliberate, already
        # user-readable responses; never downgrade them to a generic 502.
        raise
    except services.ai.AIUnavailableError as exc:
        logger.warning("AI cover letter generation failed (%s)", type(exc).__name__)
        raise HTTPException(
            status_code=503,
            detail=(
                "The selected AI provider could not be reached. "
                "Check AI Settings and use Test Connection."
            ),
        ) from None
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("AI cover letter generation failed (%s)", type(exc).__name__)
        raise HTTPException(
            status_code=502, detail="Cover letter generation failed"
        ) from None
    finally:
        ai_config.reset_target()

    record = services.cover_letter_upsert(
        db,
        current["user"].id,
        job_id,
        schemas.CoverLetterCreate(
            job_id=job_id, resume_id=None, content=letter, version="v1"
        ),
    )
    db.commit()
    db.refresh(record)
    return record
