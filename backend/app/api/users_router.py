"""Users router (profile, preferences, work/education/skills)."""

from __future__ import annotations

from typing import Annotated, List
from fastapi import APIRouter, Depends, HTTPException, status, Security, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from .. import models, schemas, services
from ..core import dependency, security
from ..db import session as db_session

router = APIRouter(
    prefix="",
    tags=["Users"],
    default_response_class=JSONResponse,
)

from ..db.session import get_db


# NOTE: There is deliberately no GET /users collection endpoint.  Listing all
# platform users to any authenticated caller leaks other customers' identities.
# Administrative listings belong behind an explicit admin role check and are
# not part of the current product surface.


@router.get("/me", response_model=schemas.UserPublic)
def me(current: Annotated[dict, Depends(dependency.get_current_user)]):
    return schemas.UserPublic.model_validate(current["user"])


@router.get("/me/profile", response_model=schemas.UserProfileRead)
def profile_me(current: Annotated[dict, Depends(dependency.get_current_user)], db: Session = Depends(get_db)):
    p = services.user.profile_get_by_user(db, current["user"].id)
    if not p:
        # A brand-new account (registered without a display name) has no profile
        # row. Provisioning an empty one gives the Profile tab a usable form
        # instead of a red "Profile not found" error on first visit.
        p = services.user.profile_provision(db, current["user"].id)
        db.commit()
        db.refresh(p)
    return p


@router.put("/me/profile", response_model=schemas.UserProfileRead)
def upsert_profile(payload: schemas.UserProfileCreate, current: Annotated[dict, Depends(dependency.get_current_user)], db: Session = Depends(get_db)):
    p, _ = services.user.profile_upsert(db, user_id=current["user"].id, obj_in=payload)
    db.commit()
    return p


@router.get("/me/preferences", response_model=schemas.PreferencesRead)
def preferences_me(current: Annotated[dict, Depends(dependency.get_current_user)], db: Session = Depends(get_db)):
    """Return the caller's matching preferences, provisioning defaults on first read.

    A brand-new account has no preferences row yet.  Returning ``404`` forced every
    client to special-case a missing row and produced a failed HTTP request on each
    first load, so the endpoint now lazily creates the documented default
    preference set.  The response is always a real, persisted row owned by the
    caller — never synthetic data.
    """
    pref = services.user.preferences_get_by_user(db, user_id=current["user"].id)
    if not pref:
        pref, _ = services.user.preferences_upsert(
            db, user_id=current["user"].id, obj_in=schemas.PreferencesUpdate()
        )
        db.commit()
        db.refresh(pref)
    return pref


@router.put("/me/preferences", response_model=schemas.PreferencesRead)
def upsert_preferences(
    payload: schemas.PreferencesUpdate,
    current: Annotated[dict, Depends(dependency.get_current_user)],
    db: Session = Depends(get_db),
):
    try:
        pref, _ = services.user.preferences_upsert(db, user_id=current["user"].id, obj_in=payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from None
    db.commit()
    db.refresh(pref)
    return pref


# ---------------------------------------------------------------------------
# Work experience
# ---------------------------------------------------------------------------
@router.get("/me/work-experience", response_model=schemas.Paginated[schemas.WorkExperienceRead])
def list_work_experience(
    current: Annotated[dict, Depends(dependency.get_current_user)],
    db: Session = Depends(get_db),
):
    items = services.work_experience.work_get_by_user(db, current["user"].id)
    return {"total": len(items), "page": 1, "page_size": 50, "items": items}


@router.post("/me/work-experience", response_model=schemas.WorkExperienceRead, status_code=status.HTTP_201_CREATED)
def create_work_experience(
    payload: schemas.WorkExperienceCreate,
    current: Annotated[dict, Depends(dependency.get_current_user)],
    db: Session = Depends(get_db),
):
    inst = services.work_experience.work_upsert(db, user_id=current["user"].id, obj_in=payload)
    db.commit()
    db.refresh(inst)
    return inst


@router.delete("/me/work-experience/{we_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_work_experience(
    we_id: int,
    current: Annotated[dict, Depends(dependency.get_current_user)],
    db: Session = Depends(get_db),
):
    inst = db.query(models.WorkExperience).filter(
        models.WorkExperience.id == we_id,
        models.WorkExperience.user_id == current["user"].id,
        models.WorkExperience.is_deleted != True,
    ).first()
    if not inst:
        raise HTTPException(status_code=404, detail="Work experience not found")
    inst.soft_delete()
    db.commit()
    return None


# ---------------------------------------------------------------------------
# Education
# ---------------------------------------------------------------------------
@router.get("/me/education", response_model=schemas.Paginated[schemas.EducationRead])
def list_education(
    current: Annotated[dict, Depends(dependency.get_current_user)],
    db: Session = Depends(get_db),
):
    items = services.work_experience.education_get_by_user(db, current["user"].id)
    return {"total": len(items), "page": 1, "page_size": 50, "items": items}


@router.post("/me/education", response_model=schemas.EducationRead, status_code=status.HTTP_201_CREATED)
def create_education(
    payload: schemas.EducationCreate,
    current: Annotated[dict, Depends(dependency.get_current_user)],
    db: Session = Depends(get_db),
):
    inst = services.work_experience.education_upsert(db, user_id=current["user"].id, obj_in=payload)
    db.commit()
    db.refresh(inst)
    return inst


@router.delete("/me/education/{edu_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_education(
    edu_id: int,
    current: Annotated[dict, Depends(dependency.get_current_user)],
    db: Session = Depends(get_db),
):
    inst = db.query(models.Education).filter(
        models.Education.id == edu_id,
        models.Education.user_id == current["user"].id,
        models.Education.is_deleted != True,
    ).first()
    if not inst:
        raise HTTPException(status_code=404, detail="Education entry not found")
    inst.soft_delete()
    db.commit()
    return None


# ---------------------------------------------------------------------------
# Skills
# ---------------------------------------------------------------------------
@router.get("/me/skills", response_model=schemas.Paginated[schemas.SkillRead])
def list_skills(
    current: Annotated[dict, Depends(dependency.get_current_user)],
    db: Session = Depends(get_db),
):
    items = services.work_experience.skill_get_by_user(db, current["user"].id)
    return {"total": len(items), "page": 1, "page_size": 50, "items": items}


@router.post("/me/skills", response_model=schemas.SkillRead, status_code=status.HTTP_201_CREATED)
def create_skill(
    payload: schemas.SkillCreate,
    current: Annotated[dict, Depends(dependency.get_current_user)],
    db: Session = Depends(get_db),
):
    inst = services.work_experience.skill_upsert(db, user_id=current["user"].id, obj_in=payload)
    db.commit()
    db.refresh(inst)
    return inst


@router.delete("/me/skills/{skill_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_skill(
    skill_id: int,
    current: Annotated[dict, Depends(dependency.get_current_user)],
    db: Session = Depends(get_db),
):
    inst = db.query(models.Skill).filter(
        models.Skill.id == skill_id,
        models.Skill.user_id == current["user"].id,
        models.Skill.is_deleted != True,
    ).first()
    if not inst:
        raise HTTPException(status_code=404, detail="Skill not found")
    inst.soft_delete()
    db.commit()
    return None


# ---------------------------------------------------------------------------
# Certifications
# ---------------------------------------------------------------------------
@router.get("/me/certifications", response_model=schemas.Paginated[schemas.CertificationRead])
def list_certifications(
    current: Annotated[dict, Depends(dependency.get_current_user)],
    db: Session = Depends(get_db),
):
    items = services.work_experience.cert_get_by_user(db, current["user"].id)
    return {"total": len(items), "page": 1, "page_size": 50, "items": items}


@router.post("/me/certifications", response_model=schemas.CertificationRead, status_code=status.HTTP_201_CREATED)
def create_certification(
    payload: schemas.CertificationCreate,
    current: Annotated[dict, Depends(dependency.get_current_user)],
    db: Session = Depends(get_db),
):
    inst = services.work_experience.cert_upsert(db, user_id=current["user"].id, obj_in=payload)
    db.commit()
    db.refresh(inst)
    return inst


@router.delete("/me/certifications/{cert_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_certification(
    cert_id: int,
    current: Annotated[dict, Depends(dependency.get_current_user)],
    db: Session = Depends(get_db),
):
    inst = db.query(models.Certification).filter(
        models.Certification.id == cert_id,
        models.Certification.user_id == current["user"].id,
        models.Certification.is_deleted != True,
    ).first()
    if not inst:
        raise HTTPException(status_code=404, detail="Certification not found")
    inst.soft_delete()
    db.commit()
    return None
