"""Authenticated, bounded proxy for the configured server-side AI provider.

The destination and credentials come only from trusted backend settings. Request
bodies cannot supply URLs, headers, or provider credentials.
"""
from __future__ import annotations

import json
import logging
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field, ValidationError
import httpx

from .. import models, services
from ..config import settings
from ..core.dependency import get_current_user
from ..db.session import get_db
from ..services import ai_config, ai_providers
from ..services.ai import (
    AIUnavailableError,
    ai_report_model,
    ai_report_provider,
    analyze_job_description,
    career_assistant_reply,
    chat as ai_chat,
    generate_interview_prep,
    ollama_chat,
)
from sqlalchemy.orm import Session

router = APIRouter(tags=["AI Proxy"])
logger = logging.getLogger(__name__)

MAX_BODY_BYTES = 64 * 1024
MAX_MESSAGES = 40
MAX_CONTENT_CHARS = 16_000


class ChatMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1, max_length=MAX_CONTENT_CHARS)


class ChatCompletionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: str = Field(min_length=1, max_length=128)
    messages: list[ChatMessage] = Field(min_length=1, max_length=MAX_MESSAGES)
    max_tokens: int = Field(default=1024, ge=1, le=8192)
    temperature: float = Field(default=0.3, ge=0.0, le=2.0, allow_inf_nan=False)
    stream: Literal[False] = False
    hosted_consent: bool = False


class AITestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    prompt: str = Field(
        default="Reply with exactly: JobPilot AI connected",
        min_length=1,
        max_length=500,
    )
    hosted_consent: bool = False


def _validate_trusted_destination() -> None:
    """Reject untrusted/ambiguous upstream destinations before any network call."""
    ok, reason = ai_providers.is_trusted_destination(settings.AI_BASE_URL)
    if not ok:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=reason,
        )


@router.get("/models")
async def proxy_ollama_models(current: dict = Depends(get_current_user)):
    """Return only server-allowlisted model IDs from the configured provider."""
    del current
    _validate_trusted_destination()
    provider = (settings.AI_PROVIDER or "ollama").strip().lower()
    base_url = settings.AI_BASE_URL.rstrip("/")
    headers = {}
    api_key = (settings.AI_API_KEY or "").strip()
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    if provider in {"ollama", "local"}:
        parsed = urlsplit(settings.AI_BASE_URL)
        discovery_url = f"{parsed.scheme}://{parsed.netloc}/api/tags"
    else:
        discovery_url = f"{base_url}/models"
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(discovery_url, headers=headers)
            response.raise_for_status()
            body = response.json()
        allowed_models = {settings.AI_MODEL}
        allowed_models.update(
            item.strip()
            for item in settings.AI_ALLOWED_MODELS.split(",")
            if item.strip()
        )
        candidates = (
            body.get("models") or []
            if provider in {"ollama", "local"}
            else body.get("data") or body.get("models") or []
        )
        models = []
        for item in candidates:
            if not isinstance(item, dict):
                continue
            model_id = item.get("name") or item.get("model") or item.get("id")
            if model_id and str(model_id) in allowed_models:
                models.append(str(model_id))
        return {"provider": settings.AI_PROVIDER, "models": sorted(set(models))}
    except Exception as exc:
        logger.warning("AI proxy: model discovery failed (%s)", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI model discovery is temporarily unavailable",
        ) from None


@router.get("/providers")
async def provider_registry(current: dict = Depends(get_current_user)):
    """Return provider metadata and the active configuration (never the key)."""
    del current
    return ai_providers.registry()


@router.get("/status")
async def provider_status(current: dict = Depends(get_current_user)):
    """Connectivity status without sending any prompt or exposing credentials."""
    del current
    status_info = ai_providers.current_status()
    try:
        _validate_trusted_destination()
    except HTTPException as exc:
        # Status is a diagnostic surface: return 200 with an explicit
        # not-configured state instead of making the UI look like the whole
        # backend is down.
        status_info.update(
            {
                "configured": False,
                "reachable": False,
                "model_available": False,
                "models": [],
                "error": str(exc.detail),
            }
        )
        return status_info
    status_info["configured"] = True
    try:
        from ..services.ai import health as ai_health

        health = await ai_health()
        status_info.update(
            {
                "reachable": True,
                "model_available": health.get("model_available", False),
                "models": health.get("models", []),
                "latency_seconds": health.get("latency_seconds"),
            }
        )
    except Exception as exc:  # noqa: BLE001 - status endpoint must not 500
        status_info.update(
            {
                "reachable": False,
                "model_available": False,
                "models": [],
                "error": f"provider unavailable ({type(exc).__name__})",
            }
        )
    return status_info


@router.post("/test")
async def test_provider(
    payload: AITestRequest,
    current: dict = Depends(get_current_user),
):
    """Run one tiny completion through the configured provider.

    This is a real network/inference call; it is never faked.  It returns no
    credentials and is deliberately rate-limited only by the provider itself.
    """
    del current
    _validate_trusted_destination()
    ai_providers.enforce_hosted_consent(payload.hosted_consent)
    try:
        text = await ai_chat(
            [{"role": "user", "content": payload.prompt}],
            model=settings.AI_MODEL,
            max_tokens=64,
        )
    except AIUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from None
    return {
        "provider": settings.AI_PROVIDER,
        "model": settings.AI_MODEL,
        "content": text,
    }


@router.post("/chat/completions")
async def proxy_chat_completions(
    request: Request,
    current: dict = Depends(get_current_user),
):
    # Authentication is resolved by FastAPI's standard dependency, which
    # validates Bearer JWT, expiry, token type, user existence and active state.
    del current  # Identity is required; no user-specific data is accepted here.

    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > MAX_BODY_BYTES:
                raise HTTPException(status_code=413, detail="Request body is too large")
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid Content-Length") from None

    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > MAX_BODY_BYTES:
            raise HTTPException(status_code=413, detail="Request body is too large")
        chunks.append(chunk)

    try:
        raw = json.loads(b"".join(chunks))
        payload = ChatCompletionRequest.model_validate(raw)
    except (json.JSONDecodeError, UnicodeDecodeError, ValidationError, TypeError):
        raise HTTPException(status_code=422, detail="Invalid chat completion request") from None

    allowed_models = {settings.AI_MODEL}
    allowed_models.update(
        item.strip()
        for item in settings.AI_ALLOWED_MODELS.split(",")
        if item.strip()
    )
    if payload.model not in allowed_models:
        raise HTTPException(status_code=400, detail="Requested model is not enabled on this server")

    _validate_trusted_destination()

    ok_or, reason_or = ai_providers.validate_openrouter_model(payload.model)
    if not ok_or:
        raise HTTPException(status_code=400, detail=reason_or)

    ai_providers.enforce_hosted_consent(payload.hosted_consent)

    try:
        result = await ollama_chat(
            messages=[message.model_dump() for message in payload.messages],
            model=payload.model,
            max_tokens=payload.max_tokens,
            temperature=payload.temperature,
        )
        return result
    except AIUnavailableError:
        logger.warning("AI proxy: configured provider returned no usable completion")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI provider temporarily unavailable",
        ) from None
    except Exception as exc:
        # Do not log upstream response bodies, request content, credentials or URLs.
        logger.warning("AI proxy: upstream request failed (%s)", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="AI provider request failed",
        ) from None


class CareerAssistantIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(min_length=1, max_length=4000)
    job_id: int | None = None
    job_title: str = Field(default="", max_length=512)
    job_description: str = Field(default="", max_length=25000)
    hosted_consent: bool = False


class JobAnalysisIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    job_id: int | None = None
    job_title: str = Field(default="", max_length=512)
    job_description: str = Field(default="", max_length=25000)
    hosted_consent: bool = False


def _enforce_hosted_consent(hosted_consent: bool) -> None:
    ai_providers.enforce_hosted_consent(hosted_consent)


def _load_user_profile_dict(db: Session, user_id: int) -> dict:
    up = (
        db.query(models.UserProfile)
        .filter(models.UserProfile.user_id == user_id, models.UserProfile.is_deleted != True)  # noqa: E712
        .first()
    )
    skills = services.work_experience.skill_get_by_user(db, user_id)
    exps = services.work_experience.work_get_by_user(db, user_id)
    return {
        "full_name": getattr(up, "full_name", "") or "",
        "headline": getattr(up, "headline", "") or "",
        "location": getattr(up, "location", "") or "",
        "total_experience_years": getattr(up, "total_experience_years", None),
        "skills": [s.name for s in skills if getattr(s, "name", None)],
        "experience": [f"{e.designation} at {e.company}" for e in exps[:5]],
    }


@router.post("/analyze-job")
async def ai_analyze_job(
    payload: JobAnalysisIn,
    current: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    title = payload.job_title
    desc = payload.job_description
    if payload.job_id is not None:
        job = services.job.get_by_id(db, payload.job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Job not found")
        title = title or job.title
        desc = desc or (job.job_description or "")
    profile = _load_user_profile_dict(db, current["user"].id)
    ai_config.activate_target(current["user"].id, "job_analysis", db=db)
    try:
        _enforce_hosted_consent(payload.hosted_consent)
        result = await analyze_job_description(
            job_title=title or "Target Role",
            job_description=desc,
            profile=profile,
            user_id=current["user"].id,
        )
        if isinstance(result, dict):
            # Attribute the response to the provider that actually served it.
            result.setdefault("provider", ai_report_provider())
            result.setdefault("model", ai_report_model())
        return result
    finally:
        ai_config.reset_target()


@router.post("/skills-gap")
async def ai_skills_gap(
    payload: JobAnalysisIn,
    current: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return await ai_analyze_job(payload=payload, current=current, db=db)


@router.post("/interview-prep")
async def ai_interview_prep(
    payload: JobAnalysisIn,
    current: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    title = payload.job_title
    desc = payload.job_description
    if payload.job_id is not None:
        job = services.job.get_by_id(db, payload.job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Job not found")
        title = title or job.title
        desc = desc or (job.job_description or "")
    profile = _load_user_profile_dict(db, current["user"].id)
    ai_config.activate_target(current["user"].id, "interview_prep", db=db)
    try:
        _enforce_hosted_consent(payload.hosted_consent)
        return await generate_interview_prep(
            job_title=title or "Target Role",
            job_description=desc,
            profile=profile,
            user_id=current["user"].id,
        )
    finally:
        ai_config.reset_target()


@router.post("/career-assistant")
async def ai_career_assistant(
    payload: CareerAssistantIn,
    current: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    job_ctx = payload.job_description
    if payload.job_id is not None:
        job = services.job.get_by_id(db, payload.job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Job not found")
        job_ctx = f"{job.title} at {job.company_name or 'Unknown'}\n{job.job_description or ''}"
    elif payload.job_title:
        job_ctx = f"{payload.job_title}\n{payload.job_description}"
    profile = _load_user_profile_dict(db, current["user"].id)
    ai_config.activate_target(current["user"].id, "career_assistant", db=db)
    try:
        _enforce_hosted_consent(payload.hosted_consent)
        return await career_assistant_reply(
            message=payload.message,
            profile=profile,
            job_context=job_ctx,
            user_id=current["user"].id,
        )
    finally:
        ai_config.reset_target()
