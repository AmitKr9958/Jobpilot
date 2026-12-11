"""Per-user AI provider configuration API (keys never leave the server)."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import List, Optional
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from .. import models, schemas
from ..core import dependency
from ..db.session import get_db
from ..services import ai_config, ai_providers

router = APIRouter(tags=["AI Providers"])


class AIProviderIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider_id: str = Field(min_length=2, max_length=32, pattern=r"^[a-zA-Z0-9_-]+$")
    name: str = Field(min_length=1, max_length=120)
    kind: str = Field(default="openai", pattern="^(openai|anthropic|gemini|local)$")
    base_url: str = Field(min_length=8, max_length=1024)
    chat_path: str = Field(default="/chat/completions", max_length=128)
    models_path: Optional[str] = Field(default="/models", max_length=128)
    api_key: Optional[str] = Field(default=None, max_length=512)
    default_model: str = Field(default="", max_length=256)
    enabled: bool = True
    is_default: bool = False


class RoutingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task: str
    provider_config_id: int
    model: str = Field(default="", max_length=256)
    fallback_provider_config_id: Optional[int] = None
    fallback_model: Optional[str] = Field(default=None, max_length=256)


class TestIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    prompt: str = Field(default="Reply with exactly: JobPilot AI connected", max_length=300)


class DraftTestIn(BaseModel):
    """Test a provider exactly as typed in the form, before it is saved."""

    model_config = ConfigDict(extra="forbid")
    provider_id: Optional[str] = Field(default=None, max_length=32)
    name: Optional[str] = Field(default=None, max_length=120)
    kind: str = Field(default="openai", pattern="^(openai|anthropic|gemini|local)$")
    base_url: str = Field(min_length=8, max_length=1024)
    chat_path: str = Field(default="/chat/completions", max_length=128)
    models_path: Optional[str] = Field(default=None, max_length=128)
    api_key: Optional[str] = Field(default=None, max_length=512)
    default_model: str = Field(default="", max_length=256)
    prompt: str = Field(default="Reply with exactly: JobPilot AI connected", max_length=300)


def _public(db: Session, config: models.AIProviderConfig) -> dict:
    out = ai_config.config_public(config)
    out["routes"] = [r.task for r in ai_config.list_routes(db, config.user_id) if r.provider_config_id == config.id]
    return out


@router.get("/catalog")
def provider_catalog(current: dict = Depends(dependency.get_current_user)):
    del current
    return {"providers": ai_config.PROVIDER_CATALOG, "tasks": ai_config.TASK_IDS}


@router.get("")
def list_providers(current: dict = Depends(dependency.get_current_user), db: Session = Depends(get_db)):
    configs = ai_config.ensure_default_configs(db, current["user"].id)
    return {"providers": [_public(db, c) for c in configs]}


@router.post("", status_code=status.HTTP_201_CREATED)
def create_provider(payload: AIProviderIn, current: dict = Depends(dependency.get_current_user), db: Session = Depends(get_db)):
    user_id = current["user"].id
    try:
        data = ai_config.validate_config_payload(payload.model_dump(), require_id=True)
    except ai_config.ProviderValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    # Tombstoned rows are deliberately invisible in the list, but reusing the id
    # must work: revive the tombstone instead of reporting a permanent conflict.
    existing_rows = (
        db.query(models.AIProviderConfig)
        .filter(
            models.AIProviderConfig.user_id == user_id,
            models.AIProviderConfig.provider_id == data["provider_id"],
        )
        .all()
    )
    live = [row for row in existing_rows if not row.is_deleted]
    if live:
        raise HTTPException(status_code=409, detail="That provider id already exists")
    if existing_rows:
        config = existing_rows[0]
        for key, value in data.items():
            setattr(config, key, value)
        config.is_deleted = False
        config.deleted_at = None
        config.enabled = payload.enabled
        ai_config.store_api_key(db, config, payload.api_key)
        if payload.is_default or not ai_config.list_configs(db, user_id):
            ai_config.set_default_config(db, user_id, config)
        db.commit()
        db.refresh(config)
        return _public(db, config)
    config = models.AIProviderConfig(user_id=user_id, **data)
    db.add(config)
    db.flush()
    ai_config.store_api_key(db, config, payload.api_key)
    if payload.is_default:
        ai_config.set_default_config(db, user_id, config)
    db.commit()
    db.refresh(config)
    return _public(db, config)


@router.put("/{config_id}")
def update_provider(config_id: int, payload: AIProviderIn, current: dict = Depends(dependency.get_current_user), db: Session = Depends(get_db)):
    user_id = current["user"].id
    config = ai_config.get_config(db, user_id, config_id)
    if config is None:
        raise HTTPException(status_code=404, detail="Provider not found")
    try:
        data = ai_config.validate_config_payload(payload.model_dump(), require_id=True)
    except ai_config.ProviderValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    if data["provider_id"] != config.provider_id:
        clash = (
            db.query(models.AIProviderConfig)
            .filter(
                models.AIProviderConfig.user_id == user_id,
                models.AIProviderConfig.provider_id == data["provider_id"],
                models.AIProviderConfig.id != config_id,
                models.AIProviderConfig.is_deleted != True,  # noqa: E712
            )
            .first()
        )
        if clash is not None:
            raise HTTPException(status_code=409, detail="That provider id already exists")
    for key, value in data.items():
        setattr(config, key, value)
    config.enabled = payload.enabled
    ai_config.store_api_key(db, config, payload.api_key)
    if payload.is_default:
        ai_config.set_default_config(db, user_id, config)
    db.commit()
    db.refresh(config)
    return _public(db, config)


@router.delete("/{config_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_provider(config_id: int, current: dict = Depends(dependency.get_current_user), db: Session = Depends(get_db)):
    user_id = current["user"].id
    config = ai_config.get_config(db, user_id, config_id)
    if config is None:
        raise HTTPException(status_code=404, detail="Provider not found")
    was_default = bool(config.is_default)
    # Routing rules pointing at this provider cannot survive its deletion.
    db.query(models.AIRoutingRule).filter(
        models.AIRoutingRule.user_id == user_id,
        models.AIRoutingRule.provider_config_id == config_id,
    ).delete(synchronize_session=False)
    db.query(models.AIRoutingRule).filter(
        models.AIRoutingRule.user_id == user_id,
        models.AIRoutingRule.fallback_provider_config_id == config_id,
    ).update(
        {"fallback_provider_config_id": None, "fallback_model": None},
        synchronize_session=False,
    )
    # Soft delete: keeps a tombstone so the account is never re-provisioned with
    # a default provider the user deliberately removed, and preserves audit
    # history. The encrypted key is destroyed at the same time.
    config.encrypted_api_key = None
    config.is_default = False
    config.enabled = False
    config.soft_delete()
    db.flush()
    # Never leave the account without a usable default.
    if was_default:
        remaining = ai_config.list_configs(db, user_id)
        if remaining:
            remaining[0].is_default = True
    db.commit()
    return None


@router.post("/{config_id}/default")
def make_default(config_id: int, current: dict = Depends(dependency.get_current_user), db: Session = Depends(get_db)):
    config = ai_config.get_config(db, current["user"].id, config_id)
    if config is None:
        raise HTTPException(status_code=404, detail="Provider not found")
    config.enabled = True
    ai_config.set_default_config(db, current["user"].id, config)
    db.commit()
    return _public(db, config)


@router.get("/routing/rules")
def get_routing(current: dict = Depends(dependency.get_current_user), db: Session = Depends(get_db)):
    configs = {c.id: c for c in ai_config.list_configs(db, current["user"].id)}
    return {"tasks": ai_config.TASK_IDS, "routes": [ai_config.route_public(r, configs) for r in ai_config.list_routes(db, current["user"].id)]}


@router.put("/routing/rules")
def save_routing(payload: List[RoutingIn], current: dict = Depends(dependency.get_current_user), db: Session = Depends(get_db)):
    user_id = current["user"].id
    configs = {c.id: c for c in ai_config.list_configs(db, user_id)}
    if not configs:
        raise HTTPException(status_code=422, detail="Configure a provider first")
    seen: set[str] = set()
    for item in payload:
        if item.task not in ai_config.TASK_IDS:
            raise HTTPException(status_code=422, detail=f"Unknown task: {item.task}")
        if item.task in seen:
            raise HTTPException(status_code=422, detail=f"Duplicate route for {item.task}")
        seen.add(item.task)
        if item.provider_config_id not in configs:
            raise HTTPException(status_code=422, detail="Unknown provider for route")
        if item.fallback_provider_config_id is not None and item.fallback_provider_config_id not in configs:
            raise HTTPException(status_code=422, detail="Unknown fallback provider")
    db.query(models.AIRoutingRule).filter(models.AIRoutingRule.user_id == user_id).delete()
    for item in payload:
        db.add(models.AIRoutingRule(
            user_id=user_id,
            task=item.task,
            provider_config_id=item.provider_config_id,
            model=item.model or configs[item.provider_config_id].default_model,
            fallback_provider_config_id=item.fallback_provider_config_id,
            fallback_model=item.fallback_model,
        ))
    db.commit()
    configs = {c.id: c for c in ai_config.list_configs(db, user_id)}
    return {"tasks": ai_config.TASK_IDS, "routes": [ai_config.route_public(r, configs) for r in ai_config.list_routes(db, user_id)]}


def _chat_url(config: models.AIProviderConfig) -> str:
    return _join(config.base_url, config.chat_path or "/chat/completions")


def _models_url(config: models.AIProviderConfig) -> str:
    base = (config.base_url or "").rstrip("/")
    if config.kind == "local":
        parsed = urlsplit(base)
        return f"{parsed.scheme}://{parsed.netloc}/api/tags"
    path = (config.models_path or "/models").strip() or "/models"
    if not path.startswith("/"):
        path = "/" + path
    return base + path


def _join(base_url: str, path: str) -> str:
    base = (base_url or "").rstrip("/")
    clean = (path or "").strip() or "/chat/completions"
    if not clean.startswith("/"):
        clean = "/" + clean
    return base + clean


def _headers_for(kind: str, key: Optional[str]) -> dict:
    headers = {"Content-Type": "application/json"}
    if not key:
        return headers
    if kind == "anthropic":
        headers["x-api-key"] = key
        headers["anthropic-version"] = "2023-06-01"
    else:
        headers["Authorization"] = f"Bearer {key}"
    return headers


def _test_body(kind: str, model: str, prompt: str) -> dict:
    if kind == "local":
        return {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
            "options": {"temperature": 0, "num_predict": 32},
        }
    if kind == "anthropic":
        return {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": 32,
            "temperature": 0,
        }
    return {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": 32,
        "temperature": 0,
        "stream": False,
    }


def _test_url(kind: str, base_url: str, chat_path: str) -> str:
    if kind == "local":
        parsed = urlsplit(base_url)
        return f"{parsed.scheme}://{parsed.netloc}/api/chat"
    return _join(base_url, chat_path)


def _extract_test_content(parsed: dict) -> str:
    if not isinstance(parsed, dict):
        return ""
    choices = parsed.get("choices") or []
    if choices and isinstance(choices[0], dict):
        message = choices[0].get("message") or {}
        content = message.get("content")
        if isinstance(content, str) and content.strip():
            return content
        if isinstance(content, list):
            joined = "".join(
                str(part.get("text") or "") for part in content if isinstance(part, dict)
            )
            if joined.strip():
                return joined
        if choices[0].get("text"):
            return str(choices[0]["text"])
    if parsed.get("response"):
        return str(parsed["response"])
    blocks = parsed.get("content")
    if isinstance(blocks, list):
        return "".join(
            str(block.get("text") or "") for block in blocks if isinstance(block, dict)
        )
    return ""


@router.post("/test")
async def test_draft(payload: DraftTestIn, current: dict = Depends(dependency.get_current_user)):
    """Test an unsaved provider configuration with the credentials as typed."""
    try:
        ai_config.check_probe_rate_limit(current["user"].id, "provider_test")
    except ai_config.ProviderValidationError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from None
    try:
        base_url = ai_config.validate_base_url(payload.base_url, kind=payload.kind)
    except ai_config.ProviderValidationError as exc:
        return {"ok": False, "status": 0, "latency_seconds": 0.0, "message": str(exc)}
    if not payload.default_model.strip():
        return {
            "ok": False,
            "status": 0,
            "latency_seconds": 0.0,
            "message": "Enter a model ID before testing the connection.",
        }
    if payload.kind != "local" and not (payload.api_key or "").strip():
        return {
            "ok": False,
            "status": 0,
            "latency_seconds": 0.0,
            "message": "This provider requires an API key. Enter it above to test.",
        }
    url = _test_url(payload.kind, base_url, payload.chat_path)
    headers = _headers_for(payload.kind, (payload.api_key or "").strip() or None)
    body = _test_body(payload.kind, payload.default_model.strip(), payload.prompt)
    started = time.monotonic()
    timeout_seconds = 300.0 if payload.kind == "local" else 60.0
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(timeout_seconds, connect=10.0)) as client:
            response = await client.post(url, json=body, headers=headers)
    except Exception as exc:  # noqa: BLE001 - reported honestly to the user
        return {
            "ok": False,
            "status": 0,
            "latency_seconds": round(time.monotonic() - started, 3),
            "message": (
                f"Could not reach {base_url} ({type(exc).__name__}). "
                "Check the URL, that the service is running, and your network."
            ),
        }
    latency = round(time.monotonic() - started, 3)
    if not 200 <= response.status_code < 300:
        detail = response.text[:300].strip() or "no response body"
        hint = ""
        if response.status_code in {301, 302, 303, 307, 308}:
            hint = (
                " The endpoint redirected; use the final base URL directly "
                f"(Location: {response.headers.get('location', 'unknown')[:120]})."
            )
        elif response.status_code in {401, 403}:
            hint = " The API key was rejected."
        elif response.status_code == 404:
            hint = " The base URL or chat path may be wrong."
        elif response.status_code == 429:
            hint = " The provider rate-limited or quota-limited this key."
        return {
            "ok": False,
            "status": response.status_code,
            "latency_seconds": latency,
            "message": f"Provider returned HTTP {response.status_code}.{hint} {detail}",
        }
    try:
        parsed = response.json()
    except ValueError:
        return {
            "ok": False,
            "status": response.status_code,
            "latency_seconds": latency,
            "message": "The endpoint answered but did not return JSON. Check the chat path.",
        }
    content = _extract_test_content(parsed)
    return {
        "ok": True,
        "status": response.status_code,
        "latency_seconds": latency,
        "message": content.strip()[:300] or "Connected (the provider returned an empty message).",
    }


@router.get("/usage")
def usage_history(
    limit: int = 50,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    """Recent AI requests for the caller, with the provider/model that served each."""
    from .. import models as _models

    limit = max(1, min(int(limit), 200))
    rows = (
        db.query(_models.AIUsageLog)
        .filter(_models.AIUsageLog.user_id == current["user"].id)
        .order_by(_models.AIUsageLog.created_at.desc())
        .limit(limit)
        .all()
    )
    items = []
    for row in rows:
        items.append(
            {
                "id": row.id,
                "task": row.usage_type,
                "provider_name": row.provider,
                "model": row.model,
                "status": getattr(row, "status", None) or "ok",
                "error": getattr(row, "error", None),
                "used_fallback": getattr(row, "status", None) == "fallback",
                "latency_seconds": row.latency_seconds,
                "total_tokens": row.total_tokens,
                "created_at": row.created_at.isoformat() if row.created_at else None,
            }
        )
    failed = len([item for item in items if item["status"] not in {"ok", "fallback"}])
    return {
        "items": items,
        "summary": {"returned": len(items), "degraded": failed},
    }


@router.post("/{config_id}/test")
async def test_provider(config_id: int, payload: TestIn, current: dict = Depends(dependency.get_current_user), db: Session = Depends(get_db)):
    config = ai_config.get_config(db, current["user"].id, config_id)
    if config is None:
        raise HTTPException(status_code=404, detail="Provider not found")
    try:
        ai_config.check_probe_rate_limit(current["user"].id, "provider_test")
    except ai_config.ProviderValidationError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from None
    key = ai_config.read_api_key(config)
    if config.kind != "local" and not key:
        raise HTTPException(status_code=422, detail="Save an API key before testing this provider")
    if not (config.default_model or "").strip():
        raise HTTPException(status_code=422, detail="Set a model ID for this provider before testing")
    headers = _headers_for(config.kind, key)
    body = _test_body(config.kind, config.default_model, payload.prompt)
    url = _test_url(config.kind, config.base_url, config.chat_path)
    started = time.monotonic()
    try:
        # Cold local models legitimately take minutes on CPU-only hardware.
        timeout_seconds = 300.0 if config.kind == "local" else 60.0
        async with httpx.AsyncClient(timeout=httpx.Timeout(timeout_seconds, connect=10.0)) as client:
            response = await client.post(url, json=body, headers=headers)
        latency = round(time.monotonic() - started, 3)
        ok = 200 <= response.status_code < 300
        config.last_test_status = "ok" if ok else f"http_{response.status_code}"
        config.last_test_error = None if ok else response.text[:300]
        config.last_tested_at = datetime.now(timezone.utc).isoformat()
        db.commit()
        if not ok:
            raise HTTPException(status_code=502, detail=f"Provider returned HTTP {response.status_code}: {response.text[:200]}")
        try:
            parsed = response.json()
        except ValueError:
            parsed = {}
        return {
            "provider": config.name,
            "model": config.default_model,
            "latency_seconds": latency,
            "content": _extract_test_content(parsed).strip()[:500],
        }
    except HTTPException:
        raise
    except Exception as exc:
        config.last_test_status = "error"
        config.last_test_error = type(exc).__name__
        config.last_tested_at = datetime.now(timezone.utc).isoformat()
        db.commit()
        raise HTTPException(status_code=503, detail=f"Connection failed: {type(exc).__name__}") from None


@router.post("/{config_id}/discover")
async def discover_models(config_id: int, current: dict = Depends(dependency.get_current_user), db: Session = Depends(get_db)):
    config = ai_config.get_config(db, current["user"].id, config_id)
    if config is None:
        raise HTTPException(status_code=404, detail="Provider not found")
    try:
        ai_config.check_probe_rate_limit(current["user"].id, "provider_discover")
    except ai_config.ProviderValidationError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from None
    key = ai_config.read_api_key(config)
    headers = _headers_for(config.kind, key)
    headers.pop("Content-Type", None)
    if key and config.kind == "anthropic":
        headers["anthropic-version"] = "2023-06-01"
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=8.0)) as client:
            response = await client.get(_models_url(config), headers=headers)
        if response.status_code >= 400:
            return {"ok": False, "models": [], "error": f"HTTP {response.status_code}: {response.text[:200]}"}
        body = response.json()
        models: List[str] = []
        candidates = body.get("models") or body.get("data") or []
        for item in candidates:
            if isinstance(item, dict):
                name = item.get("name") or item.get("model") or item.get("id")
                if name:
                    models.append(str(name))
        models = sorted(set(models))
        config.available_models_json = json.dumps(models)
        if not config.default_model and models:
            config.default_model = models[0]
        db.commit()
        return {"ok": True, "models": models}
    except Exception as exc:
        return {"ok": False, "models": [], "error": f"{type(exc).__name__}: {str(exc)[:200]}"}
