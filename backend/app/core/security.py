"""Authentication, password hashing, JWT creation/verification, policy exceptions."""

from __future__ import annotations

import logging
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

import jwt
from fastapi import Header
from passlib.context import CryptContext
from pydantic import BaseModel

from ..config import settings

logger = logging.getLogger("jobpilot.pro")

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

_ALLOWED_ALGORITHMS = {"HS256", "HS384", "HS512"}


class PolicyViolation(Exception):
    """Raised when an automated action is blocked by a configured policy (CAPTCHA,
    auth wall, availability, human-review gate, etc.)."""


class TokenPayload(BaseModel):
    sub: Optional[str] = None  # user id (string, per JWT spec)
    exp: datetime
    type: str  # "access" | "refresh" | "password_reset" | "email_verify"
    jti: Optional[str] = None
    iat: Optional[datetime] = None
    tv: Optional[int] = None


def hash_password(plain: str) -> str:
    return pwd_context.hash(plain)


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return pwd_context.verify(plain, hashed)
    except ValueError:
        return False


def _active_algorithm() -> str:
    alg = (settings.ALGORITHM or "HS256").strip().upper()
    if alg not in _ALLOWED_ALGORITHMS:
        raise RuntimeError(f"Unsupported JWT algorithm: {alg}")
    return alg


def create_access_token(
    user_id: int,
    expires_delta: Optional[timedelta] = None,
    token_version: int = 1,
) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "type": "access",
        "iat": now,
        # NOTE: no `nbf`. Emitting nbf=now makes PyJWT reject a just-issued
        # token when the clock second boundary lands between encode/decode.
        "jti": uuid.uuid4().hex,
        "tv": int(token_version or 1),
        "exp": now
        + (expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=_active_algorithm())


def create_purpose_token(
    user_id: int,
    purpose: str,
    expires_delta: Optional[timedelta] = None,
    token_version: int = 1,
) -> str:
    """Issue a signed single-purpose token (password_reset or email_verify)."""
    if purpose not in {"password_reset", "email_verify"}:
        raise ValueError("Unsupported token purpose")
    now = datetime.now(timezone.utc)
    default_minutes = (
        settings.PASSWORD_RESET_EXPIRE_MINUTES
        if purpose == "password_reset"
        else settings.EMAIL_VERIFICATION_EXPIRE_MINUTES
    )
    payload = {
        "sub": str(user_id),
        "type": purpose,
        "iat": now,
        "jti": uuid.uuid4().hex,
        "tv": int(token_version or 1),
        "exp": now + (expires_delta or timedelta(minutes=default_minutes)),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=_active_algorithm())


def decode_token(token: str, expected_type: Optional[str] = None) -> Optional[TokenPayload]:
    try:
        alg = _active_algorithm()
        # Reject algorithm confusion (e.g. alg=none or RS256) by pinning exact allowed algorithm.
        header = jwt.get_unverified_header(token)
        if str(header.get("alg") or "").upper() != alg:
            return None
        decoded = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[alg],
            options={"require": ["exp", "sub", "type", "jti"]},
        )
        payload = TokenPayload(**decoded)
        if expected_type is not None and payload.type != expected_type:
            return None
        return payload
    except (jwt.PyJWTError, ValueError, TypeError):
        return None


def generate_secure_secret(length: int = 48) -> str:
    return secrets.token_urlsafe(length)


def get_authorization_header(authorization: str = Header(default="")) -> Optional[str]:
    """Extract the bearer token from the Authorization header.

    Returns the raw token string (without "Bearer " prefix) when present,
    or an empty string when no Authorization header is provided.
    """
    if not authorization:
        return ""
    token = authorization.strip()
    if token.lower().startswith("bearer "):
        return token[7:].strip()
    return token
