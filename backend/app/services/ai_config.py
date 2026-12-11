"""Per-user AI provider configuration, SSRF validation and task routing."""

from __future__ import annotations

import contextvars
import ipaddress
import json
import logging
import re
import socket
import threading
import time
from collections import deque
from datetime import datetime, timezone
from typing import Any, Deque, Dict, List, Optional, Tuple
from urllib.parse import urlsplit

from sqlalchemy.orm import Session

from .. import models
from ..config import is_non_production
from ..core.encryption import decrypt_oauth_secret, encrypt_oauth_secret

logger = logging.getLogger(__name__)

TASK_IDS = [
    "job_analysis",
    "job_matching",
    "resume_tailoring",
    "cover_letter",
    "interview_prep",
    "mock_interview",
    "career_assistant",
    "screening_answers",
]

PROVIDER_CATALOG = [
    {"id": "ollama", "name": "Ollama (local)", "kind": "local", "base_url": "http://127.0.0.1:11434/v1", "requires_key": False, "default_model": "qwen2.5:3b", "free": True},
    {"id": "openai", "name": "OpenAI", "kind": "openai", "base_url": "https://api.openai.com/v1", "requires_key": True, "default_model": "gpt-4o-mini", "free": False},
    {"id": "deepseek", "name": "DeepSeek", "kind": "openai", "base_url": "https://api.deepseek.com/v1", "requires_key": True, "default_model": "deepseek-chat", "free": False},
    {"id": "openrouter", "name": "OpenRouter", "kind": "openai", "base_url": "https://openrouter.ai/api/v1", "requires_key": True, "default_model": "", "free": True},
    {"id": "gemini", "name": "Google Gemini (OpenAI-compatible)", "kind": "gemini", "base_url": "https://generativelanguage.googleapis.com/v1beta/openai", "requires_key": True, "default_model": "gemini-flash-latest", "free": True},
    {"id": "anthropic", "name": "Anthropic Claude", "kind": "anthropic", "base_url": "https://api.anthropic.com/v1", "requires_key": True, "default_model": "claude-3-5-sonnet-latest", "free": False},
    {"id": "groq", "name": "Groq (OpenAI-compatible)", "kind": "openai", "base_url": "https://api.groq.com/openai/v1", "requires_key": True, "default_model": "openai/gpt-oss-20b", "free": True},
    {"id": "custom", "name": "Custom OpenAI-compatible", "kind": "openai", "base_url": "", "requires_key": True, "default_model": "", "free": None},
]

_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
_BLOCKED_HOSTS = {
    "metadata.google.internal",
    "metadata.google.internal.",
    "169.254.169.254",
    "0.0.0.0",
    "metadata",
}

_METADATA_IPS = {
    ipaddress.ip_address("169.254.169.254"),
    ipaddress.ip_address("100.100.100.200"),  # Alibaba metadata
    ipaddress.ip_address("fd00:ec2::254"),  # AWS IPv6 metadata
}


class ProviderValidationError(ValueError):
    pass


def mask_api_key(value: Optional[str]) -> str:
    """A fixed-length mask.

    Deliberately does not echo the last four characters: a masked value must
    never be a usable partial secret in screenshots or support tickets.
    """
    return "•" * 8 if value else ""


def _is_forbidden_ip(address: ipaddress._BaseAddress) -> bool:
    """True for any destination a user-configured URL must never reach."""
    mapped = getattr(address, "ipv4_mapped", None)
    if mapped is not None:
        return _is_forbidden_ip(mapped)
    return bool(
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
        or address in _METADATA_IPS
    )


def _resolve_host_ips(host: str) -> List[ipaddress._BaseAddress]:
    """Resolve a hostname to every address it points at (SSRF re-check).

    A hostname that resolves to a private/link-local address is just as
    dangerous as typing the literal address, so validation cannot be
    string-only.
    """
    try:
        infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError, OSError):
        return []
    addresses: List[ipaddress._BaseAddress] = []
    for info in infos:
        raw = info[4][0]
        # Drop zone identifiers such as ``fe80::1%eth0``.
        raw = raw.split("%", 1)[0]
        try:
            addresses.append(ipaddress.ip_address(raw))
        except ValueError:
            continue
    return addresses


def _normalize_host(host: str) -> str:
    return (host or "").strip().rstrip(".").lower()


def _parse_numeric_host(host: str) -> Optional[ipaddress._BaseAddress]:
    """Interpret legacy numeric host forms (``2130706433``, ``0x7f000001``, ``0177.0.0.1``).

    ``ipaddress`` only understands dotted-quad text, but URL parsers and
    resolvers also accept integer/hex/octal forms that all point at 127.0.0.1.
    Normalising them closes that SSRF bypass.
    """
    text = host.strip().lower()
    if not text:
        return None
    try:
        if text.isdigit():
            return ipaddress.ip_address(int(text))
        if text.startswith("0x"):
            return ipaddress.ip_address(int(text, 16))
    except (ValueError, ipaddress.AddressValueError, OverflowError):
        return None
    parts = text.split(".")
    if len(parts) == 4 and all(part.isdigit() for part in parts):
        octets = []
        for part in parts:
            # A leading zero means octal in inet_aton-style parsing.
            base = 8 if len(part) > 1 and part.startswith("0") else 10
            try:
                octets.append(int(part, base))
            except ValueError:
                return None
        if all(0 <= octet <= 255 for octet in octets):
            return ipaddress.ip_address(".".join(str(o) for o in octets))
    return None


def validate_base_url(
    base_url: str, *, allow_loopback: Optional[bool] = None, kind: Optional[str] = None
) -> str:
    """Validate a provider base URL against SSRF and scheme rules.

    ``allow_loopback`` defaults to the deployment policy: loopback endpoints are
    a normal local-first affordance in development/test, but are refused in
    deployed environments unless ``AI_ALLOW_LOOPBACK_PROVIDERS=true``.
    """
    from ..config import settings

    if allow_loopback is None:
        allow_loopback = bool(settings.AI_ALLOW_LOOPBACK_PROVIDERS) or is_non_production()

    raw = (base_url or "").strip().rstrip("/")
    parsed = urlsplit(raw)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ProviderValidationError("Base URL must be an absolute http(s) URL")
    if parsed.username or parsed.password:
        raise ProviderValidationError("Credentials must not appear in the base URL")
    if parsed.query or parsed.fragment:
        raise ProviderValidationError("Query strings/fragments are not allowed in the base URL")
    host = _normalize_host(parsed.hostname or "")
    if not host:
        raise ProviderValidationError("Base URL host is required")

    literal_ip: Optional[ipaddress._BaseAddress] = None
    try:
        literal_ip = ipaddress.ip_address(host)
    except ValueError:
        literal_ip = _parse_numeric_host(host)

    if host in _BLOCKED_HOSTS:
        raise ProviderValidationError("This destination is not allowed")

    is_loopback_literal = host in _LOOPBACK_HOSTS or (
        literal_ip is not None
        and (
            literal_ip.is_loopback
            or (getattr(literal_ip, "ipv4_mapped", None) or literal_ip).is_loopback
        )
    )

    if kind == "local" and not is_loopback_literal:
        raise ProviderValidationError(
            "A local (Ollama) provider must point at a loopback address "
            "(127.0.0.1, localhost or [::1])"
        )

    if is_loopback_literal:
        if not allow_loopback:
            raise ProviderValidationError(
                "Loopback provider endpoints are disabled in this deployment"
            )
        return raw  # loopback may use plain http (local Ollama / LM Studio)

    if literal_ip is not None:
        if _is_forbidden_ip(literal_ip):
            raise ProviderValidationError(
                "Private, link-local and metadata destinations are blocked (SSRF protection)"
            )
    else:
        # Re-resolve hostnames: any private/link-local answer is refused.
        resolved = _resolve_host_ips(host)
        if any(_is_forbidden_ip(address) for address in resolved):
            raise ProviderValidationError(
                "This host resolves to a private or link-local address "
                "(SSRF protection)"
            )

    if parsed.scheme != "https":
        raise ProviderValidationError(
            "Remote providers must use HTTPS (HTTP is allowed only for localhost)"
        )
    return raw


def _aad_user(user_id: int) -> tuple[str, str]:  # pragma: no cover - retained for callers
    return str(user_id), "ai_provider"


def store_api_key(db: Session, config: models.AIProviderConfig, api_key: Optional[str]) -> None:
    if api_key is None:
        return
    key = api_key.strip()
    if not key:
        config.encrypted_api_key = None
        return
    config.encrypted_api_key = encrypt_oauth_secret(
        key, user_id=config.user_id, platform=str(config.user_id), field="api_key"
    )


def read_api_key(config: models.AIProviderConfig) -> Optional[str]:
    if not config.encrypted_api_key:
        return None
    try:
        return decrypt_oauth_secret(
            config.encrypted_api_key,
            user_id=config.user_id,
            platform=str(config.user_id),
            field="api_key",
        )
    except Exception as exc:  # noqa: BLE001 - never leak ciphertext
        # Fail closed, but do not pretend the provider simply has no key: a
        # rotated/missing encryption key looks identical to "not configured"
        # otherwise, and every AI call silently degrades to a template.
        logger.warning(
            "Stored AI provider key could not be decrypted (%s); re-save the key in AI Settings",
            type(exc).__name__,
        )
        return None


def config_public(config: models.AIProviderConfig) -> Dict[str, Any]:
    key = read_api_key(config)
    return {
        "id": config.id,
        "provider_id": config.provider_id,
        "name": config.name,
        "kind": config.kind,
        "base_url": config.base_url,
        "chat_path": config.chat_path,
        "models_path": config.models_path,
        "default_model": config.default_model,
        "available_models": json.loads(config.available_models_json or "[]"),
        "enabled": config.enabled,
        "is_default": config.is_default,
        "api_key_configured": bool(key),
        "api_key_masked": mask_api_key(key) if key else "",
        "last_test_status": config.last_test_status,
        "last_test_error": config.last_test_error,
        "last_tested_at": config.last_tested_at,
    }


def list_configs(db: Session, user_id: int) -> List[models.AIProviderConfig]:
    return (
        db.query(models.AIProviderConfig)
        .filter(
            models.AIProviderConfig.user_id == user_id,
            models.AIProviderConfig.is_deleted != True,  # noqa: E712
        )
        .order_by(models.AIProviderConfig.id)
        .all()
    )


def get_config(db: Session, user_id: int, config_id: int) -> Optional[models.AIProviderConfig]:
    return (
        db.query(models.AIProviderConfig)
        .filter(
            models.AIProviderConfig.id == config_id,
            models.AIProviderConfig.user_id == user_id,
            models.AIProviderConfig.is_deleted != True,  # noqa: E712
        )
        .first()
    )


def ensure_default_configs(db: Session, user_id: int) -> List[models.AIProviderConfig]:
    """Return the user's providers, provisioning local Ollama only for a new user.

    The "has this user ever been provisioned?" question deliberately counts
    soft-deleted rows too.  Otherwise deleting your last provider would silently
    resurrect Ollama on the next page load, which looks like the app ignoring
    the user's choice.
    """
    configs = list_configs(db, user_id)
    if configs:
        return configs
    ever_provisioned = (
        db.query(models.AIProviderConfig)
        .filter(models.AIProviderConfig.user_id == user_id)
        .first()
    )
    if ever_provisioned is not None:
        return []
    meta = next(p for p in PROVIDER_CATALOG if p["id"] == "ollama")
    config = models.AIProviderConfig(
        user_id=user_id,
        provider_id="ollama",
        name=meta["name"],
        kind=meta["kind"],
        base_url=meta["base_url"],
        chat_path="/chat/completions",
        models_path="/api/tags",
        default_model=meta["default_model"],
        enabled=True,
        is_default=True,
    )
    db.add(config)
    db.commit()
    db.refresh(config)
    return [config]


def set_default_config(db: Session, user_id: int, config: models.AIProviderConfig) -> None:
    for item in list_configs(db, user_id):
        item.is_default = item.id == config.id
    db.flush()


def list_routes(db: Session, user_id: int) -> List[models.AIRoutingRule]:
    return db.query(models.AIRoutingRule).filter(models.AIRoutingRule.user_id == user_id).all()


def resolve_route(db: Session, user_id: int, task: str) -> Tuple[models.AIProviderConfig, str, Optional[models.AIProviderConfig], Optional[str]]:
    configs = ensure_default_configs(db, user_id)
    enabled = {c.id: c for c in configs if c.enabled}
    if not enabled:
        raise ProviderValidationError(
            "No AI provider is enabled. Add or enable one in AI Settings."
        )
    rule = next((r for r in list_routes(db, user_id) if r.task == task), None)
    if rule is not None:
        config = enabled.get(rule.provider_config_id)
        if config is None:
            # Never silently substitute another provider while keeping this
            # route's model: that would send a model id valid only for the
            # disabled provider to a different vendor and mis-attribute the
            # answer. Fail loudly with an actionable message instead.
            raise ProviderValidationError(
                f"The provider selected for '{task.replace('_', ' ')}' is disabled or "
                "deleted. Pick another provider for this task in AI Settings."
            )
        model = (rule.model or config.default_model) or config.default_model
    else:
        config = next((c for c in enabled.values() if c.is_default), None) or next(iter(enabled.values()))
        model = config.default_model or ""
    fallback = enabled.get(rule.fallback_provider_config_id) if rule and rule.fallback_provider_config_id else None
    fallback_model = rule.fallback_model if rule else None
    return config, model, fallback, fallback_model


def route_public(rule: models.AIRoutingRule, configs: Dict[int, models.AIProviderConfig]) -> Dict[str, Any]:
    primary = configs.get(rule.provider_config_id)
    fallback = configs.get(rule.fallback_provider_config_id) if rule.fallback_provider_config_id else None
    return {
        "task": rule.task,
        "provider_config_id": rule.provider_config_id,
        "provider_name": primary.name if primary else None,
        "model": rule.model,
        "fallback_provider_config_id": rule.fallback_provider_config_id,
        "fallback_provider_name": fallback.name if fallback else None,
        "fallback_model": rule.fallback_model,
    }


def validate_config_payload(payload: Dict[str, Any], *, require_id: bool) -> Dict[str, Any]:
    provider_id = str(payload.get("provider_id") or "custom").strip().lower()
    if require_id and not re.fullmatch(r"[a-z0-9_-]{2,32}", provider_id):
        raise ProviderValidationError("Invalid provider id")
    name = str(payload.get("name") or provider_id).strip()
    if not name or len(name) > 120:
        raise ProviderValidationError("Provider name is required (max 120 chars)")
    kind = str(payload.get("kind") or "openai").strip().lower()
    if kind not in {"openai", "anthropic", "gemini", "local"}:
        raise ProviderValidationError("Unsupported provider kind")
    base_url = validate_base_url(str(payload.get("base_url") or ""), kind=kind)
    chat_path = _validate_api_path(
        str(payload.get("chat_path") or "/chat/completions").strip(), "Chat path"
    )
    models_path = _validate_api_path(
        str(payload.get("models_path") or "/models").strip(), "Models path"
    )
    model = str(payload.get("default_model") or "").strip()
    if model and not re.fullmatch(r"[A-Za-z0-9._:/@+-]{1,256}", model):
        raise ProviderValidationError("Model id contains unsupported characters")
    return {
        "provider_id": provider_id,
        "name": name,
        "kind": kind,
        "base_url": base_url,
        "chat_path": chat_path[:128],
        "models_path": models_path[:128],
        "default_model": model[:256],
    }


def _validate_api_path(path: str, label: str) -> str:
    """Reject traversal/query/fragment in user-supplied API sub-paths.

    ``/../../admin`` would otherwise be normalised by the HTTP client into the
    provider origin's ``/admin``, escaping the configured base path.
    """
    if not path.startswith("/"):
        raise ProviderValidationError(f"{label} must start with '/'")
    if path.startswith("//"):
        raise ProviderValidationError(f"{label} must not start with '//'")
    if any(ch in path for ch in ("?", "#", "\\", "\x00")):
        raise ProviderValidationError(f"{label} must not contain a query, fragment or backslash")
    segments = [segment for segment in path.split("/") if segment]
    if any(segment in {".", ".."} for segment in segments):
        raise ProviderValidationError(f"{label} must not contain '.' or '..' segments")
    return path


_ACTIVE_TARGET: contextvars.ContextVar[Optional[Dict[str, Any]]] = contextvars.ContextVar(
    "active_ai_target", default=None
)

# The request-scoped DB session, so usage metering is written through the same
# transaction the request already owns instead of an unrelated connection.
_REQUEST_DB: contextvars.ContextVar[Optional[Session]] = contextvars.ContextVar(
    "ai_request_db", default=None
)


def request_db() -> Optional[Session]:
    """The DB session bound to the in-flight request, if any."""
    return _REQUEST_DB.get()


# ---------------------------------------------------------------------------
# Provider probe rate limiting (Test Connection / model discovery)
# ---------------------------------------------------------------------------
_PROBE_WINDOW_SECONDS = 60.0
_PROBE_MAX_CALLS = 20
_PROBE_MAX_USERS = 5_000
_probe_lock = threading.Lock()
_probe_hits: Dict[Tuple[int, str], Deque[float]] = {}


def check_probe_rate_limit(user_id: int, bucket: str) -> None:
    """Refuse unbounded provider probing (SSRF amplification / port scanning).

    Twenty outbound probes per rolling minute per user is far more than a human
    configuring providers needs, and it keeps the endpoint from becoming a
    general-purpose network scanner.
    """
    now = time.monotonic()
    key = (int(user_id), bucket)
    with _probe_lock:
        if len(_probe_hits) > _PROBE_MAX_USERS:
            _probe_hits.clear()
        hits = _probe_hits.setdefault(key, deque())
        while hits and now - hits[0] > _PROBE_WINDOW_SECONDS:
            hits.popleft()
        if len(hits) >= _PROBE_MAX_CALLS:
            raise ProviderValidationError(
                "Too many connection tests in a short time. Wait a minute and try again."
            )
        hits.append(now)


def reset_probe_rate_limit() -> None:
    """Clear probe counters (test isolation / operator recovery only)."""
    with _probe_lock:
        _probe_hits.clear()


def _target_payload(
    config: models.AIProviderConfig, model: Optional[str]
) -> Dict[str, Any]:
    """Fully-resolved server-side target (includes the decrypted key).

    The API key lives only in this request-scoped mapping.  It is never placed on
    an ORM object that a response model could serialize.
    """
    return {
        "config_id": config.id,
        "provider_id": config.provider_id,
        "provider_name": config.name,
        "kind": config.kind,
        "base_url": config.base_url,
        "chat_path": config.chat_path or "/chat/completions",
        "models_path": config.models_path,
        "model": model or config.default_model or "",
        "api_key": read_api_key(config),
    }


def activate_target(
    user_id: int, task: str, *, db: Optional[Session] = None
) -> Optional[Dict[str, Any]]:
    """Resolve the user's provider/model/API key for a task into request context.

    Pass the request-scoped ``db`` session when available so routing reads the
    same database as the rest of the request (including test fixtures).  Only
    falls back to a short-lived session for background call sites.
    """
    if db is not None:
        return _activate_with_session(db, user_id, task)

    from ..db.session import SessionLocal

    session = SessionLocal()
    try:
        return _activate_with_session(session, user_id, task)
    finally:
        session.close()


def _activate_with_session(db: Session, user_id: int, task: str) -> Dict[str, Any]:
    _REQUEST_DB.set(db)
    config, model, fallback, fallback_model = resolve_route(db, user_id, task)
    target: Dict[str, Any] = {
        "user_id": user_id,
        "task": task,
        **_target_payload(config, model),
    }
    if fallback is not None:
        target["fallback"] = {
            "user_id": user_id,
            "task": task,
            **_target_payload(fallback, fallback_model),
        }
    _ACTIVE_TARGET.set(target)
    return target


def resolve_active_config() -> Tuple[
    Optional[Dict[str, Any]],
    Optional[str],
    Optional[Dict[str, Any]],
    Optional[str],
    Optional[str],
]:
    """Return (target, api_key, fallback_target, fallback_key, model).

    Reads only the request-scoped context; no database access, so the routing
    selection can never drift from what was resolved at activation time.
    """
    target = _ACTIVE_TARGET.get()
    if not target:
        return None, None, None, None, None
    fallback = target.get("fallback") or None
    return (
        target,
        target.get("api_key"),
        fallback,
        (fallback or {}).get("api_key"),
        target.get("model"),
    )


def reset_target(token=None) -> None:
    """Clear the request-scoped provider target and request DB binding."""
    if token is not None:
        _ACTIVE_TARGET.reset(token)
    else:
        _ACTIVE_TARGET.set(None)
    _REQUEST_DB.set(None)
    # Attribution must not survive into the next call of the same request
    # context (for example the cover-letter factual-consistency retry).
    try:
        from . import ai as ai_service

        ai_service.reset_served_by()
    except Exception:  # noqa: BLE001 - attribution reset is best-effort
        pass


def active_target() -> Optional[Dict[str, Any]]:
    """Return the provider/model selected for the current request, if any."""
    return _ACTIVE_TARGET.get()


def fallback_target() -> Optional[Dict[str, Any]]:
    """Return the configured fallback target, if the user enabled one."""
    target = _ACTIVE_TARGET.get()
    if not target:
        return None
    fallback = target.get("fallback")
    if not isinstance(fallback, dict):
        return None
    if not (fallback.get("base_url") and fallback.get("model")):
        return None
    return fallback
