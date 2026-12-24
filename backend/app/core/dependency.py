"""Authentication dependency (JWT -> current user) with revocation support."""

from __future__ import annotations

import logging
import os
import threading
from datetime import datetime, timezone
from typing import Dict, Optional

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import security
from .. import models
from ..config import settings
from ..db import session as db_session
from ..services import user as user_svc

logger = logging.getLogger("jobpilot.pro")
_REDIS_CHECKED_AT: float = 0.0
_REDIS_CLIENT = None
_REDIS_LOCK = threading.Lock()


def get_db():
    return db_session.get_db()


def _redis_blocklist_client():
    global _REDIS_CHECKED_AT, _REDIS_CLIENT
    import time

    url = (os.environ.get("REDIS_URL") or settings.REDIS_URL or "").strip()
    if not url:
        return None
    with _REDIS_LOCK:
        if _REDIS_CLIENT is not None:
            return _REDIS_CLIENT
        now = time.monotonic()
        if now - _REDIS_CHECKED_AT < 30.0:
            return None
        _REDIS_CHECKED_AT = now
        try:
            import redis

            client = redis.Redis.from_url(url, socket_connect_timeout=0.3, socket_timeout=0.3, decode_responses=True)
            client.ping()
            _REDIS_CLIENT = client
            return client
        except Exception:
            _REDIS_CLIENT = None
            return None


def _invalidate_blocklist_redis() -> None:
    global _REDIS_CHECKED_AT, _REDIS_CLIENT
    import time

    with _REDIS_LOCK:
        _REDIS_CLIENT = None
        _REDIS_CHECKED_AT = time.monotonic()


def is_jti_revoked(db: Session, jti: Optional[str]) -> bool:
    if not jti:
        return False
    rclient = _redis_blocklist_client()
    if rclient is not None:
        try:
            if rclient.exists(f"jobpilot:revoked:{jti}"):
                return True
        except Exception:
            _invalidate_blocklist_redis()
    row = (
        db.query(models.RevokedToken.id)
        .filter(models.RevokedToken.jti == jti)
        .first()
    )
    return row is not None


def revoke_jti(
    db: Session,
    jti: Optional[str],
    *,
    user_id: Optional[int],
    token_type: str,
    expires_at: datetime,
) -> bool:
    if not jti:
        return False
    exp_utc = expires_at if expires_at.tzinfo is not None else expires_at.replace(tzinfo=timezone.utc)
    existing = db.query(models.RevokedToken).filter(models.RevokedToken.jti == jti).first()
    if existing is not None:
        return False
    try:
        with db.begin_nested():
            db.add(
                models.RevokedToken(
                    jti=jti,
                    user_id=user_id,
                    token_type=token_type,
                    expires_at=exp_utc,
                )
            )
            db.flush()
    except IntegrityError:
        return False
    rclient = _redis_blocklist_client()
    if rclient is not None:
        try:
            ttl = max(1, int((exp_utc - datetime.now(timezone.utc)).total_seconds()))
            rclient.setex(f"jobpilot:revoked:{jti}", ttl, "1")
        except Exception:
            _invalidate_blocklist_redis()
    return True


def get_current_user(
    authorization: str = Header(default=""),
    db: Session = Depends(db_session.get_db),
) -> Dict:
    # Missing credentials must always be rejected with 401, even in development.
    if not authorization:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authorization token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = authorization.strip()
    if token.lower().startswith("bearer "):
        token = token[7:].strip()
    payload = security.decode_token(token, expected_type="access")
    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if is_jti_revoked(db, payload.jti):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has been revoked",
            headers={"WWW-Authenticate": "Bearer"},
        )
    # `sub` is a string per JWT spec; normal <=> expected user identifier type.
    try:
        user_id = int(payload.sub)
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token subject",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None
    user = user_svc.get(db, user_id=user_id)
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User inactive or missing",
            headers={"WWW-Authenticate": "Bearer"},
        )
    current_tv = int(getattr(user, "token_version", 1) or 1)
    token_tv = int(payload.tv if payload.tv is not None else 1)
    if token_tv != current_tv:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session has been invalidated; please sign in again",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_email_verified:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Email not verified",
        )
    return {
        "user": user,
        "user_id": user.id,
        "jti": payload.jti,
        "token_exp": payload.exp,
    }


def get_current_user_or_none(
    db: Session,
    token: str,
) -> Optional[dict]:
    """Return current user info for a bearer token, or None if invalid/missing.

    Unlike get_current_user, this never raises HTTPException; it returns None
    for any failure so callers can fall back gracefully (e.g. session probes).
    """
    try:
        if not token or not token.strip():
            return None
        token = token.strip()
        if token.lower().startswith("bearer "):
            token = token[7:].strip()
        payload = security.decode_token(token, expected_type="access")
        if payload is None:
            return None
        if is_jti_revoked(db, payload.jti):
            return None
        try:
            user_id = int(payload.sub)
        except (TypeError, ValueError):
            return None
        user = user_svc.get(db, user_id=user_id)
        if not user or not user.is_active:
            return None
        current_tv = int(getattr(user, "token_version", 1) or 1)
        token_tv = int(payload.tv if payload.tv is not None else 1)
        if token_tv != current_tv:
            return None
        if not user.is_email_verified:
            return None
        return {
            "user": user,
            "user_id": user.id,
            "jti": payload.jti,
            "token_exp": payload.exp,
        }
    except Exception:
        return None


def require_admin(
    current: dict = Depends(get_current_user),
) -> Dict:
    """Require an administrative role for platform-wide write operations."""
    role = (current["user"].role or "").lower()
    if role not in {"admin", "superadmin"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator role required",
        )
    return current
