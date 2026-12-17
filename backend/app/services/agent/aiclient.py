"""Thin, injectable AI wrapper for the autonomous application agent.

The agent must run at **zero cost**: this module only ever talks to a local
Ollama-compatible ``/v1/chat/completions`` endpoint derived from the backend
settings (``AI_BASE_URL`` / ``AI_MODEL``). It never hard-codes a paid provider,
never logs prompts, and never logs credentials or API keys.

Contract
--------
``agent_ai_call(model=None, timeout=120)`` returns a plain
``Callable[[str], str]`` so callers (and tests) can inject any function with the
same shape. The returned callable additionally exposes:

* ``.model``  – the model identifier that was requested
* ``.provider`` – ``"ollama"`` (the only supported backend)

Any transport/protocol failure raises :class:`AgentAIUnavailable`, which the
screening engine converts into ``NEEDS_USER_INPUT`` — it never guesses.

``noop()`` is the deterministic fallback callable (returns an empty string).
``ollama_available()`` is a cheap opt-in health probe used by the UI/worker; it
is never called from pytest unless explicitly invoked.
"""

from __future__ import annotations

from typing import Any, Callable, Optional

import httpx

from ...config import settings

__all__ = [
    "AgentAIUnavailable",
    "agent_ai_call",
    "ollama_available",
    "noop",
]

DEFAULT_PROVIDER = "ollama"


class AgentAIUnavailable(RuntimeError):
    """The configured local AI provider is unreachable or returned no text."""


def _base_url(base_url: Optional[str] = None) -> str:
    """Resolve the OpenAI-compatible base URL (never hard-coded to a paid API)."""
    candidate = (base_url or getattr(settings, "AI_BASE_URL", "") or "").strip()
    if not candidate:
        raise AgentAIUnavailable("No AI base URL is configured.")
    return candidate.rstrip("/")


def _default_model(model: Optional[str] = None) -> str:
    candidate = (model or getattr(settings, "AI_MODEL", "") or "").strip()
    if not candidate:
        raise AgentAIUnavailable("No AI model is configured.")
    return candidate


def _headers() -> dict[str, str]:
    # A local Ollama server needs no credential. If an operator explicitly
    # configured a key we pass it through, but it is never logged.
    key = (getattr(settings, "AI_API_KEY", "") or "").strip()
    return {"Authorization": f"Bearer {key}"} if key else {}


def noop(prompt: str = "") -> str:
    """Deterministic fallback: never invents an answer."""
    return ""


noop.model = None  # type: ignore[attr-defined]
noop.provider = DEFAULT_PROVIDER  # type: ignore[attr-defined]


def ollama_available(
    *,
    timeout: float = 2.0,
    base_url: Optional[str] = None,
    http_client: Optional[httpx.Client] = None,
) -> bool:
    """Return True when the configured local provider answers a model listing.

    Never raises: this is a health probe, not a work path.
    """
    try:
        url = f"{_base_url(base_url)}/models"
    except AgentAIUnavailable:
        return False
    try:
        if http_client is not None:
            response = http_client.get(url, timeout=timeout)
        else:
            with httpx.Client(timeout=timeout) as client:
                response = client.get(url, headers=_headers())
        response.raise_for_status()
        body = response.json()
    except Exception:  # noqa: BLE001 - health probe must not raise
        return False
    data = body.get("data") if isinstance(body, dict) else None
    return isinstance(data, list)


def _extract_text(body: Any) -> str:
    if not isinstance(body, dict):
        raise AgentAIUnavailable("AI provider returned a non-object response.")
    choices = body.get("choices") or []
    if not choices or not isinstance(choices[0], dict):
        raise AgentAIUnavailable("AI provider returned no completion choices.")
    message = choices[0].get("message") or {}
    content = message.get("content")
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        return "".join(
            str(part.get("text") or "")
            for part in content
            if isinstance(part, dict)
        ).strip()
    return ""


def agent_ai_call(
    model: Optional[str] = None,
    timeout: int = 120,
    *,
    temperature: float = 0.2,
    max_tokens: int = 256,
    base_url: Optional[str] = None,
    http_client: Optional[httpx.Client] = None,
) -> Callable[[str], str]:
    """Build a sync ``Callable[[str], str]`` bound to the local provider.

    ``http_client`` exists purely for deterministic tests; production callers
    leave it unset and a short-lived ``httpx.Client`` is created per call.
    """
    resolved_base = _base_url(base_url)
    resolved_model = _default_model(model)
    url = f"{resolved_base}/chat/completions"

    def call(prompt: str) -> str:
        payload = {
            "model": resolved_model,
            "messages": [{"role": "user", "content": str(prompt or "")}],
            "max_tokens": max_tokens,
            "temperature": temperature,
            "stream": False,
        }
        try:
            if http_client is not None:
                response = http_client.post(url, json=payload, headers=_headers())
            else:
                with httpx.Client(timeout=timeout) as client:
                    response = client.post(url, json=payload, headers=_headers())
            response.raise_for_status()
            body = response.json()
        except httpx.TimeoutException as exc:
            raise AgentAIUnavailable("Local AI provider timed out.") from exc
        except httpx.HTTPError as exc:
            raise AgentAIUnavailable(
                f"Local AI provider request failed ({type(exc).__name__})."
            ) from exc
        except ValueError as exc:
            raise AgentAIUnavailable("Local AI provider returned a non-JSON response.") from exc
        text = _extract_text(body)
        if not text:
            raise AgentAIUnavailable("Local AI provider returned no usable text.")
        return text

    call.model = resolved_model  # type: ignore[attr-defined]
    call.provider = DEFAULT_PROVIDER  # type: ignore[attr-defined]
    call.base_url = resolved_base  # type: ignore[attr-defined]
    return call
