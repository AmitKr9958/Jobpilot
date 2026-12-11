"""AI/ML service: configurable OpenAI-compatible provider chat, resume optimisation,
cover letters and screening answers.

All calls speak the OpenAI-compatible /v1/chat/completions protocol exposed by
local Ollama and supported hosted providers. If the provider is unreachable the
caller falls back to deterministic template text so the platform keeps working
offline.

Contract (kept explicit on purpose):

* ``_chat()`` returns the *raw provider JSON body* (a dict).
* ``chat()`` is async and returns the assistant **text** (str).
* ``chat_sync()`` is the blocking equivalent for synchronous call sites.
* ``ollama_chat()`` returns the raw JSON body (used by the AI proxy).
* Empty completions, timeouts and transport errors all surface as
  :class:`AIUnavailableError` so callers can fall back deterministically.
"""

from __future__ import annotations

import contextvars
import json
import re
import logging
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlsplit

import httpx

from ..config import settings
from ..db import session as db_session
from ..db.models.ai_usage_logs import AIUsageLog
from ..schemas import ResumeOptimizeOut
from . import ai_config, ai_providers

logger = logging.getLogger(__name__)

# Read at import time but re-read dynamically so tests/operators can update either
# module globals or `settings`.
_INIT_BASE = settings.AI_BASE_URL.rstrip("/")
_INIT_MODEL = settings.AI_MODEL
_INIT_TIMEOUT = settings.AI_TIMEOUT_SECONDS
_OLLAMA_BASE = _INIT_BASE
_MODEL = _INIT_MODEL
_TIMEOUT = _INIT_TIMEOUT


class AIUnavailableError(Exception):
    """Raised when the AI provider is unreachable or returns no usable text."""


def _active_override() -> Optional[Dict[str, Any]]:
    """Per-user provider/model selected for the current task, if any."""
    try:
        return ai_config.active_target()
    except Exception:
        return None


def _effective_base() -> str:
    override = _active_override()
    if override and override.get("base_url"):
        return str(override["base_url"]).rstrip("/")
    if _OLLAMA_BASE != _INIT_BASE:
        return _OLLAMA_BASE.rstrip("/")
    return settings.AI_BASE_URL.rstrip("/")


def _effective_model(model: Optional[str] = None) -> str:
    if model:
        return model
    override = _active_override()
    if override and override.get("model"):
        return str(override["model"])
    if _MODEL != _INIT_MODEL:
        return _MODEL
    return settings.AI_MODEL


def _effective_timeout_val():
    if _TIMEOUT != _INIT_TIMEOUT:
        return _TIMEOUT
    return settings.AI_TIMEOUT_SECONDS


# ---------------------------------------------------------------------------
# Low-level chat call
# ---------------------------------------------------------------------------


def _timeout() -> httpx.Timeout:
    """Build a timeout from the current module-level or settings value."""
    value = _effective_timeout_val()
    if isinstance(value, httpx.Timeout):
        return value
    return httpx.Timeout(float(value), connect=10.0)


def _headers(target: Optional[Dict[str, Any]] = None) -> Dict[str, str]:
    """Build provider-appropriate auth headers for the resolved target."""
    override = _active_override() if target is None else target
    if override:
        key = (override.get("api_key") or "").strip()
        kind = str(override.get("kind") or "").lower()
    else:
        key = (settings.AI_API_KEY or "").strip()
        kind = "openai"
    if not key:
        return {}
    if kind == "anthropic":
        # Anthropic uses its own auth header plus a required API version.
        return {"x-api-key": key, "anthropic-version": "2023-06-01"}
    return {"Authorization": f"Bearer {key}"}


def _is_ollama_provider(target: Optional[Dict[str, Any]] = None) -> bool:
    override = _active_override() if target is None else target
    if override:
        return str(override.get("kind") or "").lower() == "local"
    return (settings.AI_PROVIDER or "ollama").strip().lower() in {"ollama", "local"}


def _target_kind(target: Optional[Dict[str, Any]] = None) -> str:
    override = _active_override() if target is None else target
    if override:
        return str(override.get("kind") or "openai").lower()
    return (settings.AI_PROVIDER or "openai").strip().lower()


def _chat_url_for(base_url: str, target: Optional[Dict[str, Any]] = None) -> str:
    """Resolve the completion URL from the user-configured ``chat_path``.

    User-configured providers carry their own path so a bare base URL such as
    ``https://host/v1`` plus ``/chat/completions`` works, and non-standard
    gateways can point at whatever path they expose.
    """
    base = (base_url or "").rstrip("/")
    path = ""
    if target:
        path = str(target.get("chat_path") or "").strip()
    if not path:
        path = "/chat/completions"
    if not path.startswith("/"):
        path = "/" + path
    return f"{base}{path}"


def _report_provider() -> str:
    """Provider name for user-facing attribution (never the global env default)."""
    target = _active_override()
    if target and target.get("provider_name"):
        return str(target["provider_name"])
    if target and target.get("provider_id"):
        return str(target["provider_id"])
    return settings.AI_PROVIDER


def _validate_outbound(base_url: str, model_name: str, target: Optional[Dict[str, Any]] = None) -> None:
    if target or _active_override():
        # User-configured providers already went through strict validation when
        # they were saved (ai_config.validate_base_url). Re-validate the model
        # identifier shape so a hand-typed value cannot smuggle request paths.
        if model_name and not re.fullmatch(r"[A-Za-z0-9._:/@+\-]{1,200}", str(model_name)):
            raise AIUnavailableError("The configured model identifier contains invalid characters.")
        return
    ok, reason = ai_providers.is_trusted_destination(base_url)
    if not ok:
        raise AIUnavailableError(reason)
    ok_or, reason_or = ai_providers.validate_openrouter_model(model_name)
    if not ok_or:
        raise AIUnavailableError(reason_or)
    allowed = {m.strip() for m in (settings.AI_ALLOWED_MODELS or "").split(",") if m.strip()}
    if allowed and model_name not in allowed and model_name != _effective_model():
        raise AIUnavailableError("Configured model is not in AI_ALLOWED_MODELS")


def _normalize_ollama_native(data: Dict[str, Any], requested_model: str) -> Dict[str, Any]:
    msg = data.get("message") if isinstance(data.get("message"), dict) else {}
    content = msg.get("content") or ""
    prompt_toks = int(data.get("prompt_eval_count") or 0)
    comp_toks = int(data.get("eval_count") or 0)
    return {
        "id": "ollama-chat",
        "model": data.get("model") or requested_model,
        "choices": [
            {
                "index": 0,
                "message": {
                    "role": msg.get("role") or "assistant",
                    "content": content,
                    "thinking": msg.get("thinking"),
                },
                "finish_reason": data.get("done_reason") or "stop",
            }
        ],
        "usage": {
            "prompt_tokens": prompt_toks,
            "completion_tokens": comp_toks,
            "total_tokens": prompt_toks + comp_toks,
        },
    }


def _build_payload(
    messages: List[Dict[str, str]],
    *,
    model: Optional[str],
    max_tokens: int,
    temperature: float,
    think: Optional[bool],
) -> Dict[str, Any]:
    resolved_model = _effective_model(model)
    payload: Dict[str, Any] = {
        "model": resolved_model,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "stream": False,
    }
    effective_think = settings.AI_THINKING if think is None else think
    if effective_think is False and _is_ollama_provider():
        payload["think"] = False
    return payload


def _build_ollama_native_payload(
    messages: List[Dict[str, str]],
    *,
    model: Optional[str],
    max_tokens: int,
    temperature: float,
    think: Optional[bool],
) -> Dict[str, Any]:
    effective_think = settings.AI_THINKING if think is None else think
    return {
        "model": _effective_model(model),
        "messages": messages,
        "stream": False,
        "think": bool(effective_think),
        "options": {
            "temperature": temperature,
            "num_predict": max_tokens,
        },
    }


def _translate_error(exc: Exception) -> AIUnavailableError:
    if isinstance(exc, httpx.TimeoutException):
        return AIUnavailableError(
            f"AI provider timed out after {_effective_timeout_val()}s ({type(exc).__name__})."
        )
    if isinstance(exc, httpx.HTTPStatusError):
        return AIUnavailableError(
            f"AI provider returned HTTP {exc.response.status_code}."
        )
    if isinstance(exc, httpx.HTTPError):
        return AIUnavailableError(
            f"AI provider request failed ({type(exc).__name__})."
        )
    if isinstance(exc, ValueError):
        return AIUnavailableError("AI provider returned a non-JSON response.")
    return AIUnavailableError(f"AI provider request failed ({type(exc).__name__}).")


def _normalize_anthropic(data: Dict[str, Any], requested_model: str) -> Dict[str, Any]:
    """Translate an Anthropic Messages response into the OpenAI chat shape."""
    blocks = data.get("content") or []
    text = "".join(
        str(block.get("text") or "")
        for block in blocks
        if isinstance(block, dict) and block.get("type") in {None, "text"}
    )
    usage = data.get("usage") or {}
    prompt_toks = int(usage.get("input_tokens") or 0)
    comp_toks = int(usage.get("output_tokens") or 0)
    return {
        "id": data.get("id") or "anthropic-message",
        "model": data.get("model") or requested_model,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": text},
                "finish_reason": data.get("stop_reason") or "stop",
            }
        ],
        "usage": {
            "prompt_tokens": prompt_toks,
            "completion_tokens": comp_toks,
            "total_tokens": prompt_toks + comp_toks,
        },
    }


def _build_anthropic_payload(
    messages: List[Dict[str, str]],
    *,
    model: str,
    max_tokens: int,
    temperature: float,
) -> Dict[str, Any]:
    """Build an Anthropic Messages payload (system prompt is a top-level field)."""
    system_parts: List[str] = []
    turns: List[Dict[str, str]] = []
    for message in messages:
        role = message.get("role")
        content = str(message.get("content") or "")
        if role == "system":
            system_parts.append(content)
        else:
            turns.append(
                {"role": "assistant" if role == "assistant" else "user", "content": content}
            )
    if not turns:
        turns = [{"role": "user", "content": ""}]
    payload: Dict[str, Any] = {
        "model": model,
        "messages": turns,
        "max_tokens": max_tokens,
        "temperature": temperature,
    }
    if system_parts:
        payload["system"] = "\n\n".join(system_parts)
    return payload


def _build_request(
    target: Optional[Dict[str, Any]],
    messages: List[Dict[str, str]],
    *,
    model: Optional[str],
    max_tokens: int,
    temperature: float,
    think: Optional[bool],
) -> Tuple[str, Dict[str, Any], Dict[str, str], str]:
    """Return (url, json_body, headers, protocol) for the resolved target."""
    if target is not None and target.get("base_url"):
        base_url = str(target["base_url"]).rstrip("/")
        resolved_model = model or str(target.get("model") or "")
        # httpx sets Content-Type for the json= body; only auth headers are added.
        headers = _headers(target)
        kind = _target_kind(target)
        if kind == "local":
            parsed = urlsplit(base_url)
            url = f"{parsed.scheme}://{parsed.netloc}/api/chat"
            payload = _build_ollama_native_payload(
                messages,
                model=resolved_model,
                max_tokens=max_tokens,
                temperature=temperature,
                think=think,
            )
            return url, payload, headers, "ollama_native"
        if kind == "anthropic":
            url = _chat_url_for(base_url, target)
            payload = _build_anthropic_payload(
                messages,
                model=resolved_model,
                max_tokens=max_tokens,
                temperature=temperature,
            )
            return url, payload, headers, "anthropic"
        url = _chat_url_for(base_url, target)
        payload = _build_payload(
            messages,
            model=resolved_model,
            max_tokens=max_tokens,
            temperature=temperature,
            think=think,
        )
        return url, payload, headers, "openai"

    # Legacy server-configured provider path (environment driven).
    base_url = _effective_base()
    resolved_model = _effective_model(model)
    headers = _headers(None)
    if _is_ollama_provider():
        parsed = urlsplit(base_url)
        url = f"{parsed.scheme}://{parsed.netloc}/api/chat"
        payload = _build_ollama_native_payload(
            messages,
            model=resolved_model,
            max_tokens=max_tokens,
            temperature=temperature,
            think=think,
        )
        return url, payload, headers, "ollama_native"
    url = _chat_url_for(base_url, None)
    payload = _build_payload(
        messages,
        model=resolved_model,
        max_tokens=max_tokens,
        temperature=temperature,
        think=think,
    )
    return url, payload, headers, "openai"


def _normalize_response(
    protocol: str, body: Any, requested_model: str
) -> Dict[str, Any]:
    if not isinstance(body, dict):
        raise AIUnavailableError("AI provider returned a non-object response.")
    if protocol == "ollama_native":
        return _normalize_ollama_native(body, requested_model)
    if protocol == "anthropic":
        return _normalize_anthropic(body, requested_model)
    return body


def _fallback_from_primary_error(exc: Exception) -> "AIUnavailableError":
    return _translate_error(exc)


async def _chat(
    messages: List[Dict[str, str]],
    *,
    model: Optional[str] = None,
    max_tokens: int = 1024,
    temperature: float = 0.3,
    think: Optional[bool] = None,
) -> Dict[str, Any]:
    """POST to the configured AI provider and return the normalized OpenAI-shape JSON body.

    When the user has explicitly configured a fallback provider for this task it
    is used *only* after the primary attempt fails, and the caller is told which
    provider served the request via ``_last_served_by``.
    """
    target = _active_override()
    try:
        body = await _chat_once(
            target,
            messages,
            model=model,
            max_tokens=max_tokens,
            temperature=temperature,
            think=think,
        )
        _set_served_by(target)
        return body
    except AIUnavailableError as primary_error:
        fallback = ai_config.fallback_target() if target else None
        if not fallback:
            raise
        try:
            body = await _chat_once(
                fallback,
                messages,
                model=None,
                max_tokens=max_tokens,
                temperature=temperature,
                think=think,
            )
        except AIUnavailableError:
            # Surface the primary failure: it is the provider the user chose.
            raise primary_error
        _set_served_by(fallback, used_fallback=True)
        return body


_SERVED_BY: contextvars.ContextVar[Optional[Dict[str, Any]]] = contextvars.ContextVar(
    "ai_served_by", default=None
)


def _set_served_by(target: Optional[Dict[str, Any]], *, used_fallback: bool = False) -> None:
    if not target:
        return
    _SERVED_BY.set(
        {
            "provider_name": target.get("provider_name"),
            "provider_id": target.get("provider_id"),
            "config_id": target.get("config_id"),
            "model": target.get("model"),
            "used_fallback": used_fallback,
        }
    )


def served_by() -> Optional[Dict[str, Any]]:
    """Which provider/model actually answered the most recent AI call."""
    return _SERVED_BY.get()


def reset_served_by() -> None:
    _SERVED_BY.set(None)


def ai_report_provider() -> str:
    """Public helper: provider name that served the last call (or the selection)."""
    served = _SERVED_BY.get() or {}
    return str(served.get("provider_name") or _report_provider())


def ai_report_model() -> str:
    """Public helper: model that served the last call (or the selection)."""
    served = _SERVED_BY.get() or {}
    return str(served.get("model") or _effective_model(None))


async def _chat_once(
    target: Optional[Dict[str, Any]],
    messages: List[Dict[str, str]],
    *,
    model: Optional[str],
    max_tokens: int,
    temperature: float,
    think: Optional[bool],
) -> Dict[str, Any]:
    resolved_model = (
        model
        or (str(target.get("model") or "") if target else "")
        or _effective_model(None)
    )
    base_url = (
        str(target["base_url"]).rstrip("/")
        if target and target.get("base_url")
        else _effective_base()
    )
    _validate_outbound(base_url, resolved_model, target)
    url, payload, headers, protocol = _build_request(
        target,
        messages,
        model=resolved_model,
        max_tokens=max_tokens,
        temperature=temperature,
        think=think,
    )
    async with httpx.AsyncClient(timeout=_timeout()) as client:
        try:
            resp = await client.post(url, json=payload, headers=headers)
            resp.raise_for_status()
            body = resp.json()
        except AIUnavailableError:
            raise
        except Exception as exc:  # noqa: BLE001 - translated below
            raise _translate_error(exc) from exc
    return _normalize_response(protocol, body, resolved_model)


def chat_sync(
    messages: List[Dict[str, str]],
    *,
    model: Optional[str] = None,
    max_tokens: int = 1024,
    temperature: float = 0.3,
    think: Optional[bool] = None,
) -> str:
    """Blocking chat completion returning assistant text (for sync call sites).

    Mirrors :func:`_chat`: the user-configured fallback is used only after the
    primary provider fails, and the caller can see who answered via ``served_by``.
    """
    target = _active_override()
    try:
        body = _chat_sync_once(
            target,
            messages,
            model=model,
            max_tokens=max_tokens,
            temperature=temperature,
            think=think,
        )
        _set_served_by(target)
    except AIUnavailableError as primary_error:
        fallback = ai_config.fallback_target() if target else None
        if not fallback:
            raise
        try:
            body = _chat_sync_once(
                fallback,
                messages,
                model=None,
                max_tokens=max_tokens,
                temperature=temperature,
                think=think,
            )
        except AIUnavailableError:
            # Surface the primary failure: it is the provider the user chose.
            raise primary_error
        _set_served_by(fallback, used_fallback=True)
    return _extract_content(body)


def _chat_sync_once(
    target: Optional[Dict[str, Any]],
    messages: List[Dict[str, str]],
    *,
    model: Optional[str],
    max_tokens: int,
    temperature: float,
    think: Optional[bool],
) -> Dict[str, Any]:
    resolved_model = (
        model
        or (str(target.get("model") or "") if target else "")
        or _effective_model(None)
    )
    base_url = (
        str(target["base_url"]).rstrip("/")
        if target and target.get("base_url")
        else _effective_base()
    )
    _validate_outbound(base_url, resolved_model, target)
    url, payload, headers, protocol = _build_request(
        target,
        messages,
        model=resolved_model,
        max_tokens=max_tokens,
        temperature=temperature,
        think=think,
    )
    with httpx.Client(timeout=_timeout()) as client:
        try:
            resp = client.post(url, json=payload, headers=headers)
            resp.raise_for_status()
            body = resp.json()
        except AIUnavailableError:
            raise
        except Exception as exc:  # noqa: BLE001 - translated below
            raise _translate_error(exc) from exc
    return _normalize_response(protocol, body, resolved_model)


async def ollama_chat(
    messages: List[Dict[str, str]],
    *,
    model: Optional[str] = None,
    max_tokens: int = 1024,
    temperature: float = 0.3,
) -> Dict[str, Any]:
    """Low-level configured-provider chat completion — returns full JSON response."""
    return await _chat(messages, model=model, max_tokens=max_tokens, temperature=temperature)


def _extract_content(body: Dict[str, Any]) -> str:
    """Extract only user-facing assistant text from an OpenAI-compatible response."""
    if not isinstance(body, dict):
        raise AIUnavailableError("AI provider returned an invalid response shape.")
    choices = body.get("choices") or []
    if not choices or not isinstance(choices[0], dict):
        raise AIUnavailableError("AI provider returned no completion choices.")
    choice = choices[0]
    message = choice.get("message") or {}
    content = message.get("content")
    if isinstance(content, str):
        text = content.strip()
    elif isinstance(content, list):
        text = "".join(
            str(part.get("text") or "") for part in content if isinstance(part, dict)
        ).strip()
    else:
        text = ""

    if not text and settings.AI_REASONING_AS_CONTENT:
        # Some reasoning models emit only a reasoning/thinking field.
        for key in ("reasoning", "thinking", "reasoning_content"):
            candidate = message.get(key)
            if isinstance(candidate, str) and candidate.strip():
                text = candidate.strip()
                break

    if not text:
        finish_reason = choice.get("finish_reason") or body.get("done_reason")
        suffix = f" (finish_reason={finish_reason})" if finish_reason else ""
        raise AIUnavailableError(
            "AI provider returned no user-facing content" + suffix + "."
        )
    return text


def _usage_from(body: Dict[str, Any]) -> Dict[str, int]:
    usage = body.get("usage") or {}
    return {
        "prompt_tokens": int(usage.get("prompt_tokens") or 0),
        "completion_tokens": int(usage.get("completion_tokens") or 0),
        "total_tokens": int(usage.get("total_tokens") or 0),
    }


# ---------------------------------------------------------------------------
# High-level AI capabilities
# ---------------------------------------------------------------------------


async def chat(
    messages: List[Dict[str, str]],
    *,
    model: Optional[str] = None,
    max_tokens: int = 1024,
    temperature: float = 0.3,
    think: Optional[bool] = None,
) -> str:
    """Send a multi-turn chat to the configured provider and return assistant text."""
    body = await _chat(
        messages,
        model=model or _MODEL,
        max_tokens=max_tokens,
        temperature=temperature,
        think=think,
    )
    return _extract_content(body)


async def list_models() -> List[str]:
    """Discover model IDs from the active provider."""
    target = _active_override()
    if target and target.get("base_url"):
        base_url = str(target["base_url"]).rstrip("/")
        kind = _target_kind(target)
        headers = _headers(target)
        if kind == "local":
            parsed = urlsplit(base_url)
            discovery_url = f"{parsed.scheme}://{parsed.netloc}/api/tags"
        else:
            path = str(target.get("models_path") or "/models").strip() or "/models"
            if not path.startswith("/"):
                path = "/" + path
            discovery_url = f"{base_url}{path}"
    else:
        base_url = _effective_base()
        ok, reason = ai_providers.is_trusted_destination(base_url)
        if not ok:
            raise AIUnavailableError(reason)
        headers = _headers(None)
        kind = "local" if _is_ollama_provider() else "openai"
        if kind == "local":
            parsed = urlsplit(base_url)
            discovery_url = f"{parsed.scheme}://{parsed.netloc}/api/tags"
        else:
            discovery_url = f"{base_url}/models"
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(discovery_url, headers=headers)
            resp.raise_for_status()
            body = resp.json()
    except Exception as exc:  # noqa: BLE001 - surfaced as unavailable
        raise AIUnavailableError(
            f"AI model discovery failed ({type(exc).__name__})."
        ) from exc
    candidates = (
        body.get("models") or []
        if kind == "local"
        else body.get("data") or body.get("models") or []
    )
    models: List[str] = []
    for item in candidates:
        if isinstance(item, dict):
            name = item.get("name") or item.get("model") or item.get("id")
            if name:
                models.append(str(name))
    return sorted(set(models))


async def health() -> Dict[str, Any]:
    """Provider health: is the configured model installed, and discovery latency."""
    started = time.monotonic()
    configured = _effective_model()
    models = await list_models()
    return {
        "provider": _report_provider(),
        "configured_model": configured,
        "model_available": configured in models,
        "models": models,
        "latency_seconds": round(time.monotonic() - started, 3),
    }


# ---------------------------------------------------------------------------
# Resume optimisation
# ---------------------------------------------------------------------------


async def optimize_resume(
    master_sections: Dict[str, Any],
    job_title: str,
    job_description: str,
    company_summary: Optional[str] = None,
    profile: Optional[Dict[str, Any]] = None,
    *,
    user_id: Optional[int] = None,
) -> ResumeOptimizeOut:
    """Return an AI-tailored resume for a job (with deterministic fallback)."""
    profile = profile or {}
    input_text = _format_resume_prompt(
        master_sections, job_title, job_description, company_summary, profile
    )
    system_prompt = (
        "You are an ATS-optimized resume coach. Respond with RAW JSON ONLY "
        "(no markdown fences, no commentary). The JSON object must contain these "
        "keys as strings or arrays of strings: summary, experience, education, "
        "technical_skills, projects, achievements. Never invent dates, companies, "
        "or qualifications; use the candidate's real data and mirror the job's "
        "keywords and seniority."
    )
    started = time.monotonic()
    try:
        body = await _chat(
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": input_text},
            ],
            model=_effective_model(),
            max_tokens=4096,
        )
        text = _extract_content(body)
        latency = time.monotonic() - started
        usage = _usage_from(body)
        sections = _parse_sections(text)
        matched, missing = _skill_diff(profile, job_description)
        prompt_tokens = usage["prompt_tokens"] or len(input_text) // 4
        completion_tokens = usage["completion_tokens"] or len(text) // 4
        await _log_usage(
            "resume_generate",
            model=body.get("model") or _effective_model(),
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            latency=latency,
            cost_usd=0.0,
            input_text=input_text,
            output_text=text,
            user_id=user_id,
        )
        served = served_by() or {}
        served_provider = served.get("provider_name") or _report_provider()
        served_model = body.get("model") or served.get("model") or _effective_model(None)
        note = f"AI-optimized using {served_provider} ({served_model})."
        if served.get("used_fallback"):
            note += " The preferred provider failed, so the configured fallback answered."
        return ResumeOptimizeOut(
            optimized_sections=sections,
            revision_notes=note,
            matched_skills=matched,
            missing_skills=missing,
            provider=str(served_provider),
            model=served_model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            latency_seconds=latency,
        )
    except AIUnavailableError as exc:
        if (settings.AI_FALLBACK_MODE or "template").strip().lower() == "none":
            await _log_usage(
                "resume_generate",
                model=None,
                prompt_tokens=0,
                completion_tokens=0,
                latency=time.monotonic() - started,
                cost_usd=0.0,
                input_text=input_text,
                output_text="",
                user_id=user_id,
                status="error",
                error=str(exc),
            )
            raise
        latency = time.monotonic() - started
        matched, missing = _skill_diff(profile, job_description)
        template = _template_optimize(master_sections, job_title, job_description, profile)
        await _log_usage(
            "resume_generate",
            model=None,
            prompt_tokens=0,
            completion_tokens=0,
            latency=latency,
            cost_usd=0.0,
            input_text=input_text,
            output_text=json.dumps(template["optimized_sections"], default=str)[:2000],
            user_id=user_id,
            status="template",
            error=str(exc),
        )
        return ResumeOptimizeOut(
            optimized_sections=template["optimized_sections"],
            revision_notes=template["revision_notes"],
            matched_skills=matched,
            missing_skills=missing,
            provider="template",
            model=None,
            prompt_tokens=0,
            completion_tokens=0,
            latency_seconds=latency,
        )


# Backwards-compatible sync wrapper (legacy call sites only).
def optimize_resume_sync(
    master_sections: Dict[str, Any],
    job_title: str,
    job_description: str,
    company_summary: Optional[str] = None,
    profile: Optional[Dict[str, Any]] = None,
    *,
    user_id: Optional[int] = None,
) -> ResumeOptimizeOut:
    import asyncio

    return asyncio.run(
        optimize_resume(
            master_sections,
            job_title,
            job_description,
            company_summary,
            profile,
            user_id=user_id,
        )
    )


# ---------------------------------------------------------------------------
# Cover letters
# ---------------------------------------------------------------------------


async def generate_cover_letter(
    job_title: str,
    job_description: str,
    company_summary: Optional[str] = None,
    profile: Optional[Dict[str, Any]] = None,
    *,
    user_id: Optional[int] = None,
) -> str:
    """Draft a tailored cover letter and return its text."""
    profile = profile or {}
    text = _format_cover_letter_prompt(job_title, job_description, company_summary, profile)
    started = time.monotonic()
    try:
        body = await _chat([{"role": "user", "content": text}], model=_effective_model(), max_tokens=2048)
        letter = _extract_content(body)
        violations = cover_letter_factual_violations(letter, profile)
        if violations:
            # One strict retry, then a factual template fallback. Never return a
            # letter that claims a different seniority/education than the profile.
            corrective = (
                text
                + "\n\nCORRECTION: The previous draft contained claims contradicting the profile: "
                + ", ".join(violations)
                + ". Rewrite the letter using ONLY the stated facts; do not describe the candidate as "
                "a graduate, student, intern or entry-level."
            )
            retry = await _chat([{"role": "user", "content": corrective}], model=_effective_model(), max_tokens=2048)
            retry_letter = _extract_content(retry)
            if retry_letter and not cover_letter_factual_violations(retry_letter, profile):
                letter = retry_letter
            else:
                letter = _template_cover_letter(job_title, job_description, profile)
        latency = time.monotonic() - started
        usage = _usage_from(body)
        await _log_usage(
            "cover_letter_generate",
            model=body.get("model") or _effective_model(),
            prompt_tokens=usage["prompt_tokens"],
            completion_tokens=usage["completion_tokens"],
            latency=latency,
            cost_usd=0.0,
            input_text=text,
            output_text=letter,
            user_id=user_id,
        )
        return letter
    except AIUnavailableError as exc:
        if (settings.AI_FALLBACK_MODE or "template").strip().lower() == "none":
            await _log_usage(
                "cover_letter_generate",
                model=None,
                prompt_tokens=0,
                completion_tokens=0,
                latency=time.monotonic() - started,
                cost_usd=0.0,
                input_text=text,
                output_text="",
                user_id=user_id,
                status="error",
                error=str(exc),
            )
            raise
        latency = time.monotonic() - started
        letter = _template_cover_letter(job_title, job_description, profile)
        await _log_usage(
            "cover_letter_generate",
            model=None,
            prompt_tokens=0,
            completion_tokens=0,
            latency=latency,
            cost_usd=0.0,
            input_text=text,
            output_text=letter,
            user_id=user_id,
            status="template",
            error=str(exc),
        )
        return letter


# ---------------------------------------------------------------------------
# Screening answers
# ---------------------------------------------------------------------------


async def generate_screening_answers(
    job_title: str,
    job_description: str,
    profile: Optional[Dict[str, Any]],
    questions: List[str],
    *,
    user_id: Optional[int] = None,
) -> List[str]:
    """Draft short answers to screening questions (one answer per line)."""
    profile = profile or {}
    text = _format_screening_prompt(job_title, job_description, profile, questions)
    started = time.monotonic()
    try:
        body = await _chat([{"role": "user", "content": text}], model=_effective_model(), max_tokens=4096)
        raw = _extract_content(body)
        latency = time.monotonic() - started
        usage = _usage_from(body)
        await _log_usage(
            "screening_answers",
            model=body.get("model") or _effective_model(),
            prompt_tokens=usage["prompt_tokens"],
            completion_tokens=usage["completion_tokens"],
            latency=latency,
            cost_usd=0.0,
            input_text=text,
            output_text=raw,
            user_id=user_id,
        )
        return _split_answers(raw, len(questions))
    except AIUnavailableError as exc:
        if (settings.AI_FALLBACK_MODE or "template").strip().lower() == "none":
            await _log_usage(
                "screening_answers",
                model=None,
                prompt_tokens=0,
                completion_tokens=0,
                latency=time.monotonic() - started,
                cost_usd=0.0,
                input_text=text,
                output_text="",
                user_id=user_id,
                status="error",
                error=str(exc),
            )
            raise
        latency = time.monotonic() - started
        answers = _template_screening_answers(job_title, profile, questions)
        await _log_usage(
            "screening_answers",
            model=None,
            prompt_tokens=0,
            completion_tokens=0,
            latency=latency,
            cost_usd=0.0,
            input_text=text,
            output_text=str(answers),
            user_id=user_id,
            status="template",
            error=str(exc),
        )
        return answers


# ---------------------------------------------------------------------------
# Match explanation
# ---------------------------------------------------------------------------


async def explain_match(
    match_breakdown: Dict[str, Any], *, user_id: Optional[int] = None
) -> str:
    """Return a natural-language explanation of a match score."""
    reasons = match_breakdown.get("reasons") or []
    missing = match_breakdown.get("missing") or []
    text = (
        "Explain in plain English why this job scored {score:.0f}% for the "
        "candidate. Use only the supplied evidence; do not invent facts. "
        "Strengths: {reasons}. Gaps: {missing}. "
        "Finish with the top 3 factual reasons to apply now or a clear skip "
        "recommendation if the evidence is weak."
    ).format(
        score=float(match_breakdown.get("score", 0.0) * 100),
        reasons="; ".join(str(item) for item in reasons[:8]) or "none supplied",
        missing="; ".join(str(item) for item in missing[:8]) or "none supplied",
    )
    started = time.monotonic()
    try:
        body = await _chat([{"role": "user", "content": text}], model=_effective_model(), max_tokens=1024)
        explanation = _extract_content(body)
        latency = time.monotonic() - started
        usage = _usage_from(body)
        await _log_usage(
            "job_match",
            model=body.get("model") or _effective_model(),
            prompt_tokens=usage["prompt_tokens"],
            completion_tokens=usage["completion_tokens"],
            latency=latency,
            cost_usd=0.0,
            input_text=text,
            output_text=explanation,
            user_id=user_id,
        )
        return explanation
    except AIUnavailableError as exc:
        if (settings.AI_FALLBACK_MODE or "template").strip().lower() == "none":
            await _log_usage(
                "job_match",
                model=None,
                prompt_tokens=0,
                completion_tokens=0,
                latency=time.monotonic() - started,
                cost_usd=0.0,
                input_text=text,
                output_text="",
                user_id=user_id,
                status="error",
                error=str(exc),
            )
            raise
        reasons = match_breakdown.get("reasons") or []
        details = match_breakdown.get("missing") or []
        bullet = "\n".join(f"• {r}" for r in reasons[:5])
        fallback_text = (
            f"Score {match_breakdown.get('score', 0.0):.0%}. "
            f"Strengths: {bullet}\n"
            f"Gaps: {', '.join(details[:3]) if details else 'none'}."
        )
        await _log_usage(
            "job_match",
            model=None,
            prompt_tokens=0,
            completion_tokens=0,
            latency=time.monotonic() - started,
            cost_usd=0.0,
            input_text=text,
            output_text=fallback_text,
            user_id=user_id,
            status="template",
            error=str(exc),
        )
        return fallback_text


# ---------------------------------------------------------------------------
# Internals
# ---------------------------------------------------------------------------


def _skill_diff(
    profile: Dict[str, Any], job_description: str
) -> Tuple[List[str], List[str]]:
    skills = list(profile.get("skills") or [])
    desc = (job_description or "").lower()
    matched = [s for s in skills if s and s.lower() in desc]
    missing = [s for s in skills if s and s.lower() not in desc]
    return matched, missing


def _parse_sections(text: str) -> Dict[str, Any]:
    """Parse model output into resume sections (JSON first, then markdown)."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[-1]
        if cleaned.endswith("```"):
            cleaned = cleaned[:-3]
        cleaned = cleaned.strip()
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict) and parsed:
            return {str(k): v for k, v in parsed.items()}
    except (ValueError, TypeError):
        pass

    sections: Dict[str, Any] = {}
    current: Optional[str] = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("## "):
            current = line[3:].strip().lower()
            sections[current] = []
        elif line.startswith("# "):
            continue
        elif current:
            sections[current].append(line)
    if not sections:
        sections["summary"] = text[:2000]
    return sections


def _format_resume_prompt(
    master_sections: Dict[str, Any],
    job_title: str,
    job_description: str,
    company_summary: Optional[str],
    profile: Dict[str, Any],
) -> str:
    lines = [
        "Rewrite the candidate's resume sections so they pass an Applicant",
        "Tracking System for the target job.",
        "",
        f"Target job: {job_title}",
        f"Job description: {job_description}",
        f"Company summary: {company_summary or 'N/A'}",
        "",
        "Master resume sections (verbatim text):",
    ]
    for key, val in master_sections.items():
        if isinstance(val, list):
            lines.append(f"[{key.upper()}]:")
            for item in val:
                lines.append(f"  - {item}")
        else:
            lines.append(f"[{key.upper()}]: {val}")
    lines += [
        "",
        "Candidate profile:",
        f"  Name: {profile.get('full_name', 'N/A')}",
        f"  Headline: {profile.get('headline', 'N/A')}",
        f"  Location: {profile.get('location', 'N/A')}",
        f"  Total experience (yrs): {profile.get('total_experience_years', 'N/A')}",
        f"  Relevant experience (yrs): {profile.get('relevant_experience_years', 'N/A')}",
        f"  Current designation: {profile.get('current_designation', 'N/A')}",
        f"  Skills: {', '.join(profile.get('skills', [])) or 'N/A'}",
        "",
        "Rules: keep all facts verbatim (never invent dates or qualifications);",
        "mirror the job's keywords and seniority; reorder sections to highlight",
        "job-relevant experience.",
        "",
        "Output ONLY a JSON object with keys summary, experience, education,",
        "technical_skills, projects, achievements.",
    ]
    return "\n".join(lines)


def _template_optimize(
    master_sections: Dict[str, Any],
    job_title: str,
    job_description: str,
    profile: Dict[str, Any],
) -> Dict[str, Any]:
    """Deterministic fallback: keyword-injection and reordering without AI."""
    job_text = f"{job_title} {job_description}".lower()
    skills = profile.get("skills", []) or []
    matched = [s for s in skills if s.lower() in job_text]

    optimized = dict(master_sections)
    optimized["summary"] = (
        optimized.get("summary")
        or profile.get("headline")
        or "Results-driven professional."
    )
    optimized["technical_skills"] = matched or skills

    experience = optimized.get("experience") or []
    if isinstance(experience, list):

        def _weight(exp: Any) -> int:
            e = str(exp).lower()
            return sum(1 for kw in _norm(job_title).split() if kw in e)

        try:
            experience.sort(key=_weight, reverse=True)
        except TypeError:
            pass

    return {
        "optimized_sections": optimized,
        "revision_notes": (
            "Template fallback (AI provider unavailable or returned no usable text)."
        ),
        "provider": "template",
    }


def _cover_letter_profile_facts(profile: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize the facts a cover letter may use (never infer beyond these)."""
    skills_raw = profile.get("skills") or []
    skill_names = [
        str(s.get("name") if isinstance(s, dict) else s).strip()
        for s in skills_raw
        if (s.get("name") if isinstance(s, dict) else s)
    ]
    experience = profile.get("experience") or profile.get("work_experience") or []
    education = profile.get("education") or []
    certifications = profile.get("certifications") or []
    years = profile.get("relevant_experience_years")
    if years in (None, "") and experience:
        years = len(experience)
    return {
        "name": profile.get("full_name") or profile.get("name") or "[Your Name]",
        "headline": profile.get("headline") or profile.get("current_designation") or "",
        "location": profile.get("location") or "",
        "years": years,
        "skills": skill_names,
        "experience": experience,
        "education": education,
        "certifications": certifications,
    }


def _format_cover_letter_prompt(
    job_title: str,
    job_description: str,
    company_summary: Optional[str],
    profile: Dict[str, Any],
) -> str:
    facts = _cover_letter_profile_facts(profile)
    lines = [
        "Write a concise, professional cover letter (3 paragraphs, 200-350 words) tailored to",
        f"this job: {job_title}.",
        f"Job description: {job_description}",
        f"Company summary: {company_summary or 'N/A'}",
        "Candidate profile (use ONLY these facts; do not infer any other qualification):",
        f" - Name: {facts['name']}",
        f" - Current headline: {facts['headline'] or 'N/A'}",
        f" - Location: {facts['location'] or 'N/A'}",
        f" - Relevant experience: {facts['years'] if facts['years'] not in (None, '') else 'N/A'} years",
        f" - Skills: {', '.join(facts['skills'][:12]) or 'N/A'}",
    ]
    for item in facts["experience"][:5]:
        if isinstance(item, dict):
            where = " at ".join(
                part for part in (str(item.get("title") or item.get("designation") or "").strip(),
                                  str(item.get("company") or "").strip()) if part
            )
            if where:
                lines.append(f" - Verified role: {where}")
        else:
            lines.append(f" - Verified role: {item}")
    for item in facts["education"][:3]:
        if isinstance(item, dict):
            degree = str(item.get("degree") or "").strip()
            school = str(item.get("institution") or item.get("school") or "").strip()
            if degree or school:
                detail = degree + (" - " + school if school else "")
                lines.append(f" - Verified education: {detail}")
    lines += [
        "",
        "Rules:",
        f" - The candidate's actual seniority is: {facts['headline'] or 'N/A'}"
        f" with {facts['years'] if facts['years'] not in (None, '') else 'N/A'} years of experience.",
        " - NEVER describe the candidate as a recent graduate, student, intern or entry-level",
        "   unless the profile above explicitly says so. Do not adopt the job ad's seniority framing.",
        f" - Mention the company name explicitly ({company_summary or 'the company'}) and the role ({job_title}).",
        " - Address the letter to 'Dear Hiring Team,' unless the job posting names a specific contact.",
        " - Do not invent employers, job titles, degrees, certifications, tools, metrics, or achievements.",
        " - If a contact detail is not in the profile, use a clearly marked placeholder like [Your email].",
        " - Do not include a mailing address or date unless it is provided.",
        " - Reference the candidate's headline, years of experience, and at least one listed skill.",
        " - Keep it factual, first-person, and output only the letter.",
    ]
    return "\n".join(lines)


_FABRICATION_PATTERNS = (
    r"\bas a recent graduate\b",
    r"\bi am a recent graduate\b",
    r"\bi recently graduated\b",
    r"\bas a (?:recent |new )?(?:college )?student\b",
    r"\bi am an? (?:entry[- ]level|aspiring|junior)\b",
    r"\bas an? (?:entry[- ]level|aspiring|junior)\b",
)


def cover_letter_factual_violations(letter: str, profile: Dict[str, Any]) -> List[str]:
    """Flag first-person claims that contradict the stored profile.

    Conservative by design: only unambiguous seniority/education fabrications are
    flagged, so job-ad wording (e.g. a 'Graduate Analyst' role title) is not
    mistaken for a claim about the candidate.
    """
    text = (letter or "").lower()
    facts = _cover_letter_profile_facts(profile)
    years = facts["years"]
    senior = bool(facts["headline"]) and any(
        token in str(facts["headline"]).lower()
        for token in ("senior", "lead", "principal", "manager", "director", "head")
    )
    try:
        numeric_years = float(years) if years not in (None, "") else 0.0
    except (TypeError, ValueError):
        numeric_years = 0.0
    violations: List[str] = []
    if senior or numeric_years >= 3:
        for pattern in _FABRICATION_PATTERNS:
            match = re.search(pattern, text)
            if match:
                violations.append(match.group(0))
    return violations


def _template_cover_letter(
    job_title: str, job_description: str, profile: Dict[str, Any]
) -> str:
    name = (profile.get("full_name") or "").strip() or "[Your Name]"
    summary = (profile.get("headline") or "").strip() or "[Your Current Title / Summary]"
    years = profile.get("relevant_experience_years")
    years_str = f"{years} years of experience" if years not in (None, "") else "[X] years of experience"
    raw_skills = profile.get("skills", []) or []
    skill_names = [
        str(s.get("name") if isinstance(s, dict) else s).strip()
        for s in raw_skills
        if (s.get("name") if isinstance(s, dict) else s)
    ]
    skills_str = ", ".join(skill_names[:6]) if skill_names else "[Your Verified Skills]"
    return (
        f"[Template draft — AI provider unavailable; customize before use]\n\n"
        f"Dear Hiring Team,\n\n"
        f"I am writing to express my interest in the {job_title} position. "
        f"As a {summary} with {years_str}, my documented background includes {skills_str}.\n\n"
        f"[Add 1-2 specific, factual examples of relevant work from your background here.]\n\n"
        f"Thank you for your time and consideration.\n\n"
        f"Sincerely,\n{name}"
    )


def _format_screening_prompt(job_title, job_description, profile, questions):
    lines = [
        "Draft concise, factual answers (1-3 sentences each) to these screening",
        f"questions about a {job_title} role.",
        f"Job description: {job_description}",
        "Candidate profile:",
        f"  Name: {profile.get('full_name', 'N/A')}",
        f"  Headline: {profile.get('headline', 'N/A')}",
        f"  Location: {profile.get('location', 'N/A')}",
        f"  Relevant experience: {profile.get('relevant_experience_years', 'N/A')} yrs",
        f"  Skills: {', '.join(profile.get('skills', [])) or 'N/A'}",
        "Questions:",
    ]
    lines += [f"  Q{i + 1}. {q}" for i, q in enumerate(questions)]
    lines += [
        "",
        "Answer each briefly and truthfully (do not invent experience).",
        "Output exactly one answer per line, in question order, with no numbering.",
    ]
    return "\n".join(lines)


def _template_screening_answers(job_title, profile, questions):
    years = profile.get("relevant_experience_years")
    skills = [str(s) for s in (profile.get("skills", []) or []) if s]
    parts = ["[Template draft — AI provider unavailable; customize before use]"]
    if isinstance(years, (int, float)):
        parts.append(f"Relevant experience recorded on profile: {years} years.")
    if skills:
        parts.append(f"Profile skills include {', '.join(skills[:5])}.")
    parts.append(
        f"Review and tailor this answer for the {job_title or 'target'} role using only verified experience."
    )
    fallback = " ".join(parts)
    return [fallback for _ in questions]


def _split_answers(text: str, expected: int) -> List[str]:
    parts = [p.strip() for p in text.split("\n") if p.strip()]
    if not parts:
        return [text.strip()]
    if len(parts) == expected:
        return parts
    if len(parts) > expected:
        return parts[:expected]
    return parts + [parts[-1]] * (expected - len(parts))


def _norm(s: str) -> str:
    return " ".join(str(s).lower().split())


# ---------------------------------------------------------------------------
# Usage metering
# ---------------------------------------------------------------------------


async def _log_usage(
    usage_type: str,
    *,
    model: Optional[str],
    prompt_tokens: int,
    completion_tokens: int,
    latency: float,
    cost_usd: Optional[float],
    input_text: str,
    output_text: str,
    user_id: Optional[int] = None,
    status: str = "ok",
    error: Optional[str] = None,
) -> None:
    """Persist an AI usage record. Never let metering crash an AI call.

    ``status`` is "ok" | "fallback" | "template" | "error"; ``error`` is a short
    bounded reason (never credentials or prompt content).
    """
    if user_id is None:
        return
    served = served_by() or {}
    provider_name = served.get("provider_name") or _report_provider()
    served_model = served.get("model")
    # A successful call answered by the user-configured fallback is worth flagging.
    resolved_status = (status or "ok").strip().lower()
    if resolved_status == "ok" and served.get("used_fallback"):
        resolved_status = "fallback"
    resolved_model = model or served_model
    if not resolved_model and resolved_status in {"ok", "fallback"}:
        resolved_model = _effective_model(None)
    log = AIUsageLog(
        user_id=user_id,
        usage_type=usage_type,
        provider=str(provider_name)[:64],
        model=str(resolved_model)[:128] if resolved_model else None,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=prompt_tokens + completion_tokens,
        latency_seconds=latency,
        cost_usd=cost_usd,
        input_text=input_text[:2000] if settings.AI_LOG_CONTENT else "",
        output_text=output_text[:2000] if settings.AI_LOG_CONTENT else "",
        status=resolved_status[:32],
        error=str(error)[:500] if error else None,
    )

    # Prefer the request's own session so the row lands in the same transaction
    # (and is visible to the caller/test that just made the request).
    request_session = ai_config.request_db()
    if request_session is not None:
        try:
            request_session.add(log)
            request_session.flush()
            return
        except Exception:  # noqa: BLE001 - fall back to a dedicated session
            logger.warning("Failed to persist AI usage log via request session")

    session = None
    try:
        session = db_session.SessionLocal()
        session.add(log)
        session.commit()
    except Exception:  # noqa: BLE001 - metering must never break generation
        logger.warning("Failed to persist AI usage log")
    finally:
        if session is not None:
            session.close()


# ---------------------------------------------------------------------------
# Career Assistant / JD Analysis / Skills Gap / Interview Prep
# ---------------------------------------------------------------------------

async def analyze_job_description(
    *,
    job_title: str,
    job_description: str,
    profile: Dict[str, Any],
    user_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Analyze a job description against candidate facts; falls back deterministically."""
    from .match import _extract_required_skills

    required_skills = _extract_required_skills(job_description or "", job_title or "")
    cand_skills_raw = profile.get("skills") or []
    cand_skills = [
        str(s.get("name") if isinstance(s, dict) else s).strip()
        for s in cand_skills_raw
        if (s.get("name") if isinstance(s, dict) else s)
    ]
    cand_lower = {s.lower() for s in cand_skills}
    matched = [s for s in required_skills if s.lower() in cand_lower]
    missing = [s for s in required_skills if s.lower() not in cand_lower]

    if (settings.AI_PROVIDER or "").strip().lower() != "off":
        prompt = (
            f"Analyze this job posting for {job_title} using ONLY the provided job description and candidate profile.\n"
            f"Job description:\n{(job_description or '')[:8000]}\n\n"
            f"Candidate skills: {', '.join(cand_skills) or 'None listed'}\n"
            f"Candidate headline: {profile.get('headline') or 'N/A'}\n\n"
            "Provide: 1) Key responsibilities (3 bullets), 2) Core qualifications, "
            "3) Honest fit assessment based only on listed skills, 4) Resume tailoring tips. "
            "Do not invent skills or experience."
        )
        t0 = time.monotonic()
        try:
            body = await _chat(
                [
                    {"role": "system", "content": "You are a factual career advisor. Never invent candidate facts."},
                    {"role": "user", "content": prompt},
                ],
                max_tokens=900,
                temperature=0.2,
            )
            text = _extract_content(body)
            usage = _usage_from(body)
            await _log_usage(
                "job_analysis",
                model=body.get("model"),
                prompt_tokens=usage["prompt_tokens"],
                completion_tokens=usage["completion_tokens"],
                latency=time.monotonic() - t0,
                cost_usd=None,
                input_text=job_title,
                output_text=text,
                user_id=user_id,
            )
            if text:
                return {
                    "analysis": text,
                    "required_skills": required_skills,
                    "matched_skills": matched,
                    "missing_skills": missing,
                    "provider": str((served_by() or {}).get("provider_name") or _report_provider()),
                    "model": body.get("model") or (served_by() or {}).get("model") or _effective_model(),
                }
        except AIUnavailableError as exc:
            await _log_usage(
                "job_analysis",
                model=None,
                prompt_tokens=0,
                completion_tokens=0,
                latency=time.monotonic() - t0,
                cost_usd=None,
                input_text=job_title,
                output_text="",
                user_id=user_id,
                status="template",
                error=str(exc),
            )

    return {
        "analysis": (
            f"Role: {job_title}\n"
            f"Extracted skills ({len(required_skills)}): {', '.join(required_skills) or 'None extracted'}\n"
            f"Matched from your profile ({len(matched)}): {', '.join(matched) or 'None'}\n"
            f"Missing from your profile ({len(missing)}): {', '.join(missing) or 'None'}\n"
            "Note: This is a deterministic keyword comparison (AI provider unavailable or disabled)."
        ),
        "required_skills": required_skills,
        "matched_skills": matched,
        "missing_skills": missing,
        "provider": "deterministic",
        "model": None,
    }


async def generate_interview_prep(
    *,
    job_title: str,
    job_description: str,
    profile: Dict[str, Any],
    user_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Generate role-specific interview preparation questions and grounded talking points."""
    from .match import _extract_required_skills

    req = _extract_required_skills(job_description or "", job_title or "")
    cand_skills = [
        str(s.get("name") if isinstance(s, dict) else s).strip()
        for s in (profile.get("skills") or [])
        if (s.get("name") if isinstance(s, dict) else s)
    ]

    if (settings.AI_PROVIDER or "").strip().lower() != "off":
        prompt = (
            f"Prepare interview questions and honest talking points for {job_title}.\n"
            f"Job description:\n{(job_description or '')[:8000]}\n"
            f"Candidate headline: {profile.get('headline') or 'N/A'}\n"
            f"Candidate skills: {', '.join(cand_skills) or 'None listed'}\n"
            "Include 5 likely technical/behavioral questions and how to highlight ONLY real listed skills without inventing achievements."
        )
        t0 = time.monotonic()
        try:
            body = await _chat(
                [
                    {"role": "system", "content": "You are a factual interview coach. Never invent candidate experience."},
                    {"role": "user", "content": prompt},
                ],
                max_tokens=1000,
                temperature=0.3,
            )
            text = _extract_content(body)
            usage = _usage_from(body)
            await _log_usage(
                "interview_prep",
                model=body.get("model"),
                prompt_tokens=usage["prompt_tokens"],
                completion_tokens=usage["completion_tokens"],
                latency=time.monotonic() - t0,
                cost_usd=None,
                input_text=job_title,
                output_text=text,
                user_id=user_id,
            )
            if text:
                return {
                    "prep_guide": text,
                    "focus_skills": req[:10],
                    "provider": str((served_by() or {}).get("provider_name") or _report_provider()),
                    "model": body.get("model") or (served_by() or {}).get("model") or _effective_model(),
                }
        except AIUnavailableError as exc:
            await _log_usage(
                "interview_prep",
                model=None,
                prompt_tokens=0,
                completion_tokens=0,
                latency=time.monotonic() - t0,
                cost_usd=None,
                input_text=job_title,
                output_text="",
                user_id=user_id,
                status="template",
                error=str(exc),
            )

    questions = [
        f"Walk through a project where you applied {skill}."
        for skill in (req[:4] or ["your core technical skills"])
    ] + [f"Why are you interested in the {job_title} role, and how does your background fit?"]
    return {
        "prep_guide": "\n".join(f"- {q}" for q in questions),
        "focus_skills": req[:10],
        "provider": "deterministic",
        "model": None,
    }


async def career_assistant_reply(
    *,
    message: str,
    profile: Dict[str, Any],
    job_context: Optional[str] = None,
    user_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Answer a user career-assistant query grounded strictly in profile & job context."""
    skills = [
        str(s.get("name") if isinstance(s, dict) else s).strip()
        for s in (profile.get("skills") or [])
        if (s.get("name") if isinstance(s, dict) else s)
    ]
    prompt = (
        f"Candidate headline: {profile.get('headline') or 'N/A'}\n"
        f"Skills: {', '.join(skills) or 'None listed'}\n"
        f"Job context: {(job_context or 'None provided')[:4000]}\n\n"
        f"User question: {message[:4000]}"
    )
    if (settings.AI_PROVIDER or "").strip().lower() != "off":
        t0 = time.monotonic()
        try:
            body = await _chat(
                [
                    {"role": "system", "content": "You are JobPilot Pro's career assistant. Be concise, factual, and never fabricate candidate experience or credentials."},
                    {"role": "user", "content": prompt},
                ],
                max_tokens=900,
                temperature=0.3,
            )
            text = _extract_content(body)
            usage = _usage_from(body)
            await _log_usage(
                "career_assistant",
                model=body.get("model"),
                prompt_tokens=usage["prompt_tokens"],
                completion_tokens=usage["completion_tokens"],
                latency=time.monotonic() - t0,
                cost_usd=None,
                input_text=message[:500],
                output_text=text,
                user_id=user_id,
            )
            if text:
                return {
                    "reply": text,
                    "provider": str((served_by() or {}).get("provider_name") or _report_provider()),
                    "model": body.get("model") or (served_by() or {}).get("model") or _effective_model(),
                }
        except AIUnavailableError as exc:
            await _log_usage(
                "career_assistant",
                model=None,
                prompt_tokens=0,
                completion_tokens=0,
                latency=time.monotonic() - t0,
                cost_usd=None,
                input_text=message[:500],
                output_text="",
                user_id=user_id,
                status="template",
                error=str(exc),
            )

    return {
        "reply": (
            "The AI model is currently unreachable or disabled. "
            f"Based on your stored profile ({len(skills)} listed skills), review the target role's "
            "required qualifications and tailor your summary with matching verified skills."
        ),
        "provider": "deterministic",
        "model": None,
    }
