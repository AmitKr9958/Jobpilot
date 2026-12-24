"""Authentication router: register, login, logout (revocation), password change/reset, email verification."""

from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import schemas, services
from ..config import settings
from ..core import dependency, rate_limit, security
from ..db.session import get_db
from ..services import email_service

logger = logging.getLogger("jobpilot.pro.auth")
router = APIRouter(prefix="", tags=["Authentication"])


def _client_ip(request: Request) -> str:
    # Respect TRUSTED_PROXY_COUNT=0 (direct connection, ignore client X-Forwarded-For).
    if int(settings.TRUSTED_PROXY_COUNT or 0) <= 0:
        return (request.client.host if request.client else "unknown")[:64]
    # Take the trusted right-most proxy hop so attackers cannot bypass limits
    # by prepending spoofed left-most X-Forwarded-For addresses.
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        parts = [p.strip() for p in forwarded.split(",") if p.strip()]
        if parts:
            idx = max(0, len(parts) - int(settings.TRUSTED_PROXY_COUNT))
            return parts[idx][:64]
    return (request.client.host if request.client else "unknown")[:64]


def _email_verification_enforced(*, strict: bool = False) -> bool:
    raw = os.environ.get("EMAIL_VERIFICATION_REQUIRED")
    required = (
        raw.strip().lower() in {"1", "true", "yes"}
        if raw is not None
        else bool(settings.EMAIL_VERIFICATION_REQUIRED)
    )
    if not required:
        return False
    if email_service.is_configured():
        return True
    env = (os.environ.get("ENVIRONMENT") or settings.ENVIRONMENT or "development").strip().lower()
    if strict and env not in {"development", "dev", "test", "testing", "local"}:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Email verification is required in this environment but SMTP is not configured.",
        )
    return False


@router.get("/capabilities")
def auth_capabilities():
    """Honestly report which optional auth features (e.g. SMTP email) are configured."""
    email_ok = email_service.is_configured()
    return {
        "email_configured": email_ok,
        "email_verification_required": _email_verification_enforced(),
        "password_reset_available": email_ok,
        "rate_limit_backend": rate_limit.backend_mode(),
    }


@router.post("/register", response_model=schemas.Token, status_code=status.HTTP_201_CREATED)
def register(request: Request, payload: schemas.UserCreate, db: Session = Depends(get_db)):
    ip = _client_ip(request)
    if rate_limit.is_limited(payload.email, ip, scope="register"):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many registration attempts. Try again shortly.",
            headers={"Retry-After": "300"},
        )
    if services.user.get_by_email(db, payload.email):
        rate_limit.record_failure(payload.email, ip, scope="register")
        raise HTTPException(status_code=409, detail="Email already registered")
    verify_required = _email_verification_enforced(strict=True)
    rate_limit.record_failure(f"ip:{ip}", ip, scope="register")
    try:
        user = services.user.create(db, payload)
        if verify_required:
            user.is_email_verified = False
            user.email_verified_at = None
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Email already registered") from None
    db.refresh(user)
    if verify_required:
        verify_token = security.create_purpose_token(user.id, "email_verify")
        try:
            email_service.send_email(
                to_address=user.email,
                subject="JobPilot Pro — Verify your email",
                body=(
                    "Use this verification token in JobPilot Pro to verify your account:\n\n"
                    f"{verify_token}\n"
                ),
            )
        except Exception:
            logger.warning("Failed to dispatch verification email for user_id=%s", user.id)
    # Never grant an active bearer session until email verification succeeds.
    token = (
        ""
        if verify_required
        else security.create_access_token(
            user.id, token_version=getattr(user, "token_version", 1) or 1
        )
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": schemas.UserPublic.model_validate(user),
    }


@router.post("/login", response_model=schemas.Token)
def login(
    request: Request,
    form_data: Annotated[OAuth2PasswordRequestForm, Depends()],
    db: Session = Depends(get_db),
):
    email = form_data.username.strip().lower()
    ip = _client_ip(request)
    if rate_limit.is_limited(email, ip, scope="login"):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many sign-in attempts. Try again in a few minutes.",
            headers={"Retry-After": "300"},
        )

    user = services.user.authenticate(db, email, form_data.password)
    if not user or not user.is_active:
        rate_limit.record_failure(email, ip, scope="login")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_email_verified:
        raise HTTPException(status_code=403, detail="Email not verified")

    rate_limit.clear_failures(email, ip, scope="login")
    user.login_at = datetime.now(timezone.utc)
    user.login_count = (user.login_count or 0) + 1
    db.commit()
    db.refresh(user)
    token = security.create_access_token(
        user.id, token_version=getattr(user, "token_version", 1) or 1
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": schemas.UserPublic.model_validate(user),
    }


@router.post("/logout")
def logout(
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    """Revoke the active access token (jti) so it can no longer be used."""
    jti = current.get("jti")
    exp = current.get("token_exp") or datetime.now(timezone.utc)
    dependency.revoke_jti(
        db,
        jti,
        user_id=current["user"].id,
        token_type="access",
        expires_at=exp,
    )
    db.commit()
    return {"logged_out": True}


@router.post("/change-password", response_model=schemas.Token)
def change_password(
    request: Request,
    payload: schemas.ChangePasswordRequest,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    """Verify the current password, update to the new hash, and rotate the session token."""
    user = current["user"]
    ip = _client_ip(request)
    if rate_limit.is_limited(user.email, ip, scope="change-password"):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many password attempts. Try again shortly.",
            headers={"Retry-After": "300"},
        )
    if not security.verify_password(payload.current_password, user.password_hash):
        rate_limit.record_failure(user.email, ip, scope="change-password")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect",
        )
    rate_limit.clear_failures(user.email, ip, scope="change-password")
    if payload.current_password == payload.new_password:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="New password must differ from the current password",
        )
    user.password_hash = security.hash_password(payload.new_password)
    user.token_version = (getattr(user, "token_version", 1) or 1) + 1
    dependency.revoke_jti(
        db,
        current.get("jti"),
        user_id=user.id,
        token_type="access",
        expires_at=current.get("token_exp") or datetime.now(timezone.utc),
    )
    db.commit()
    db.refresh(user)
    new_token = security.create_access_token(
        user.id, token_version=getattr(user, "token_version", 1) or 1
    )
    return {
        "access_token": new_token,
        "token_type": "bearer",
        "user": schemas.UserPublic.model_validate(user),
    }


@router.post("/forgot-password")
def forgot_password(
    request: Request,
    payload: schemas.ForgotPasswordRequest,
    db: Session = Depends(get_db),
):
    """Send a password-reset token if SMTP email delivery is configured."""
    if not email_service.is_configured():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Password reset email is not configured on this server.",
        )
    ip = _client_ip(request)
    if rate_limit.is_limited(payload.email, ip, scope="forgot-password"):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many reset requests. Try again shortly.",
            headers={"Retry-After": "300"},
        )
    rate_limit.record_failure(payload.email, ip, scope="forgot-password")
    user = services.user.get_by_email(db, payload.email)
    if user and user.is_active:
        reset_tok = security.create_purpose_token(
            user.id,
            "password_reset",
            token_version=getattr(user, "token_version", 1) or 1,
        )
        try:
            email_service.send_email(
                to_address=user.email,
                subject="JobPilot Pro — Password reset",
                body=(
                    "Use this password reset token in JobPilot Pro (expires in 30 minutes):\n\n"
                    f"{reset_tok}\n"
                ),
            )
        except Exception:
            logger.warning("Password reset email dispatch failed for user_id=%s", user.id)
    return {
        "sent": True,
        "message": "If an active account matches that email, a reset token has been sent.",
    }


@router.post("/reset-password")
def reset_password(
    request: Request,
    payload: schemas.ResetPasswordRequest,
    db: Session = Depends(get_db),
):
    """Complete a password reset using a signed single-use reset token."""
    ip = _client_ip(request)
    reset_rl_key = f"ip:{ip}"
    if rate_limit.is_limited(reset_rl_key, ip, scope="reset-password"):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many reset attempts. Try again shortly.",
            headers={"Retry-After": "300"},
        )
    decoded = security.decode_token(payload.token, expected_type="password_reset")
    if decoded is None or dependency.is_jti_revoked(db, decoded.jti):
        rate_limit.record_failure(reset_rl_key, ip, scope="reset-password")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid, expired, or already-used reset token",
        )
    try:
        user_id = int(decoded.sub)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Invalid reset token") from None
    user = services.user.get(db, user_id=user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=400, detail="Account unavailable")
    current_tv = int(getattr(user, "token_version", 1) or 1)
    token_tv = int(decoded.tv if decoded.tv is not None else 1)
    if token_tv != current_tv:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid, expired, or already-used reset token",
        )
    if not dependency.revoke_jti(
        db,
        decoded.jti,
        user_id=user.id,
        token_type="password_reset",
        expires_at=decoded.exp,
    ):
        raise HTTPException(status_code=400, detail="Invalid, expired, or already-used reset token")
    user.password_hash = security.hash_password(payload.new_password)
    user.token_version = (getattr(user, "token_version", 1) or 1) + 1
    db.commit()
    rate_limit.clear_failures(reset_rl_key, ip, scope="reset-password")
    return {"reset": True}


@router.post("/verify-email/request")
def request_email_verification(
    request: Request,
    payload: schemas.ForgotPasswordRequest | None = None,
    authorization: str = Header(default=""),
    db: Session = Depends(get_db),
):
    if not email_service.is_configured():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Email verification delivery is not configured on this server.",
        )
    ip = _client_ip(request)
    target_key = payload.email if payload else f"ip:{ip}"
    if rate_limit.is_limited(target_key, ip, scope="verify-email"):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many verification requests. Try again shortly.",
            headers={"Retry-After": "300"},
        )
    rate_limit.record_failure(target_key, ip, scope="verify-email")
    user = None
    if payload is not None:
        user = services.user.get_by_email(db, payload.email)
    else:
        auth_hdr = request.headers.get("authorization", "") or authorization
        if auth_hdr:
            tok = auth_hdr.strip()[7:].strip() if auth_hdr.lower().startswith("bearer ") else auth_hdr.strip()
            dec = security.decode_token(tok, expected_type="access")
            if dec and not dependency.is_jti_revoked(db, dec.jti):
                try:
                    cand_user = services.user.get(db, user_id=int(dec.sub))
                    if cand_user and int(dec.tv if dec.tv is not None else 1) == int(getattr(cand_user, "token_version", 1) or 1):
                        user = cand_user
                except (TypeError, ValueError):
                    user = None
    if user and user.is_active and not user.is_email_verified:
        verify_tok = security.create_purpose_token(user.id, "email_verify")
        try:
            email_service.send_email(
                to_address=user.email,
                subject="JobPilot Pro — Verify your email",
                body=f"Verification token:\n\n{verify_tok}\n",
            )
        except Exception:
            logger.warning("Failed to dispatch verification email for user_id=%s", user.id)
    return {"sent": True}


@router.post("/verify-email/confirm")
def confirm_email_verification(
    payload: schemas.VerifyEmailConfirmRequest,
    db: Session = Depends(get_db),
):
    decoded = security.decode_token(payload.token, expected_type="email_verify")
    if decoded is None or dependency.is_jti_revoked(db, decoded.jti):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid, expired, or already-used verification token",
        )
    try:
        user_id = int(decoded.sub)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Invalid verification token") from None
    user = services.user.get(db, user_id=user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=400, detail="Account unavailable")
    current_tv = int(getattr(user, "token_version", 1) or 1)
    token_tv = int(decoded.tv if decoded.tv is not None else 1)
    if token_tv != current_tv:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid, expired, or already-used reset token",
        )
    if not dependency.revoke_jti(
        db,
        decoded.jti,
        user_id=user.id,
        token_type="email_verify",
        expires_at=decoded.exp,
    ):
        raise HTTPException(status_code=400, detail="Invalid, expired, or already-used verification token")
    user.is_email_verified = True
    user.email_verified_at = datetime.now(timezone.utc)
    db.commit()
    return {"verified": True}


@router.post("/refresh")
def refresh_token():
    """Refresh-token rotation is not enabled until revocable token storage exists."""
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail="Refresh-token rotation is not configured. Please authenticate again.",
    )


@router.get("/session")
def get_session(db: Session = Depends(get_db), token: str = Depends(security.get_authorization_header)):
    """Return the current authenticated user's session info, or null if unauthenticated."""
    if not token:
        return {"user": None, "expires": None}
    current = dependency.get_current_user_or_none(db, token)
    if not current:
        return {"user": None, "expires": None}
    return {
        "user": schemas.UserPublic.model_validate(current["user"]),
        "expires": current.get("token_exp"),
    }
