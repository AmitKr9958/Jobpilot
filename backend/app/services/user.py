"""User (auth + profile + preferences) services."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import desc, func
from sqlalchemy.orm import Session

from .. import models, schemas
from ..core import security


def get(db: Session, user_id: Optional[int] = None, email: Optional[str] = None) -> Optional[models.User]:
    q = db.query(models.User).filter(models.User.is_deleted != True)  # noqa: E712
    if user_id is not None:
        q = q.filter(models.User.id == user_id)
    if email:
        q = q.filter(models.User.email == email)
    return q.first()


def get_by_id(db: Session, user_id: int) -> Optional[models.User]:
    return get(db, user_id=user_id)


def get_by_email(db: Session, email: str) -> Optional[models.User]:
    return get(db, email=(email or "").strip().lower())


def create(db: Session, payload: schemas.UserCreate) -> models.User:
    # Normalize email to lowercase
    email = payload.email.lower()
    if get_by_email(db, email):
        raise ValueError(f"User with email {email!r} already exists")
    user = models.User(
        email=email,
        password_hash=security.hash_password(payload.password),
        role="user",
        is_email_verified=True,
        email_verified_at=datetime.now(timezone.utc),
    )
    db.add(user)
    # Flush to assign the user id before linking the profile
    db.flush()
    if payload.full_name:
        user_profile = models.UserProfile(user_id=user.id, full_name=payload.full_name)
        db.add(user_profile)
    return user


def authenticate(db: Session, email: str, password: str) -> Optional[models.User]:
    user = get_by_email(db, email.lower())
    if not user:
        return None
    if not security.verify_password(password, user.password_hash):
        return None
    return user


def update(db: Session, db_user: models.User, payload: schemas.UserUpdate) -> models.User:
    if payload.email is not None:
        db_user.email = payload.email.lower()
    if payload.password is not None:
        db_user.password_hash = security.hash_password(payload.password)
    if payload.role is not None:
        db_user.role = payload.role
    if payload.is_active is not None:
        db_user.is_active = payload.is_active
    if payload.is_email_verified is not None:
        db_user.is_email_verified = payload.is_email_verified
    return db_user


def list_with_pagination(db: Session, page: int = 1, page_size: int = 20) -> List[models.User]:
    return (
        db.query(models.User)
        .filter(models.User.is_deleted != True)
        .order_by(desc(models.User.created_at))
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )


def list_users(db: Session, page: int = 1, page_size: int = 20) -> List[models.User]:
    return list_with_pagination(db, page, page_size)


# --------------------------------------------------------------------------- #
# Profile
# --------------------------------------------------------------------------- #
def profile_get_by_user(db: Session, user_id: int) -> Optional[models.UserProfile]:
    return db.query(models.UserProfile).filter(models.UserProfile.user_id == user_id, models.UserProfile.is_deleted != True).first()  # noqa: E712


def profile_provision(db: Session, user_id: int) -> models.UserProfile:
    """Create an empty profile row for an account that has none.

    Accounts created without a display name had no profile row, so ``GET
    /users/me/profile`` returned 404 and the Profile tab greeted a brand-new
    user with a red "Profile not found" error. Provisioning an *empty* row is
    not fabrication: every field stays blank until the user types it.
    """
    profile = profile_get_by_user(db, user_id)
    if profile is not None:
        return profile
    profile = models.UserProfile(user_id=user_id, full_name="")
    db.add(profile)
    db.flush()
    return profile


def profile_upsert(db: Session, user_id: int, obj_in: schemas.UserProfileCreate) -> Tuple[models.UserProfile, bool]:
    p = profile_get_by_user(db, user_id)
    created = False
    if p is None:
        p = models.UserProfile(user_id=user_id)
        db.add(p)
        created = True
    for field, value in obj_in.model_dump(exclude_none=True).items():
        setattr(p, field, value)
    return p, created


# --------------------------------------------------------------------------- #
# Preferences
# --------------------------------------------------------------------------- #
def preferences_get_by_user(db: Session, user_id: int) -> Optional[models.CandidatePreferences]:
    return (
        db.query(models.CandidatePreferences)
        .filter(
            models.CandidatePreferences.user_id == user_id,
            models.CandidatePreferences.is_deleted != True,  # noqa: E712
        )
        .first()
    )


def preferences_upsert(db: Session, user_id: int, obj_in: schemas.PreferencesUpdate) -> Tuple[models.CandidatePreferences, bool]:
    from sqlalchemy.exc import IntegrityError

    pref = preferences_get_by_user(db, user_id)
    created = False
    if pref is None:
        pref = models.CandidatePreferences(user_id=user_id)
        try:
            with db.begin_nested():
                db.add(pref)
                db.flush()
            created = True
        except IntegrityError:
            pref = preferences_get_by_user(db, user_id)
            if pref is None:
                raise
    updates = obj_in.model_dump(exclude_unset=True)
    for field, value in updates.items():
        if value is not None or field in {"min_salary", "max_salary", "min_experience", "max_experience", "matching_weights_json", "seniority"}:
            setattr(pref, field, value)
    if pref.min_salary is not None and pref.max_salary is not None and pref.min_salary > pref.max_salary:
        raise ValueError("min_salary cannot exceed max_salary")
    if pref.min_experience is not None and pref.max_experience is not None and pref.min_experience > pref.max_experience:
        raise ValueError("min_experience cannot exceed max_experience")
    return pref, created
