"""Provider registry, SSRF destination validation, and safe status reporting.

Only one provider is active at a time; it is selected exclusively by backend
environment variables.  The browser never sends a provider URL or API key.
"""

from __future__ import annotations

from urllib.parse import urlsplit

from fastapi import HTTPException, status

from ..config import settings

# Metadata is descriptive, not a promise of availability.  Free tiers change;
# the verification date and official documentation are recorded so operators
# can re-check before enabling a hosted provider.
PROVIDERS = [
    {
        "id": "ollama",
        "name": "Ollama (local)",
        "kind": "local",
        "endpoint": "http://127.0.0.1:11434/v1",
        "default_model": "qwen2.5:3b",
        "approved_free_models": ["qwen2.5:3b", "qwen3.5:0.8b", "qwen3.5:2b", "qwen3.5:4b"],
        "free": True,
        "paid": False,
        "requires_key": False,
        "verification_date": "2026-12-05",
        "quota": "Unlimited local inference (hardware-bound)",
        "rate_limits": "None (12 GB RAM / CPU host)",
        "context_window": 32768,
        "capabilities": ["chat", "resume_analysis", "job_match", "cover_letter", "screening", "interview_prep"],
        "docs": "https://ollama.com/",
        "privacy": "Prompts stay on this computer.",
        "test_result": "verified_live_local",
    },
    {
        "id": "gemini",
        "name": "Google Gemini API (free-tier models only)",
        "kind": "hosted",
        "endpoint": "https://generativelanguage.googleapis.com/v1beta/openai",
        "default_model": "gemini-flash-latest",
        "approved_free_models": ["gemini-flash-latest", "gemini-4-hydrogen", "gemma-4-26b-a4b-it", "gemma-4-31b-it"],
        "free": True,
        "paid": False,
        "requires_key": True,
        "verification_date": "2026-12-05",
        "quota": "Dynamic per-project free tier in Google AI Studio (no billing linked)",
        "rate_limits": "Per-model RPM/TPM/RPD enforced per project; resets midnight PT",
        "context_window": 1000000,
        "capabilities": ["chat", "resume_analysis", "job_match", "cover_letter", "screening", "interview_prep"],
        "docs": "https://ai.google.dev/gemini-api/docs/pricing",
        "privacy": "Free tier prompts/responses may be reviewed by humans and used by Google to improve products.",
        "test_result": "not_tested_no_key",
    },
    {
        "id": "openrouter",
        "name": "OpenRouter (explicitly :free models only)",
        "kind": "hosted",
        "endpoint": "https://openrouter.ai/api/v1",
        "default_model": "google/gemma-4-26b-a4b-it:free",
        "approved_free_models": [
            "google/gemma-4-26b-a4b-it:free",
            "google/gemma-4-31b-it:free",
            "nvidia/nemotron-3.5-lightning:free",
            "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free",
            "liquid/lfm-3-1.7b:free",
        ],
        "free": True,
        "paid": False,
        "requires_key": True,
        "verification_date": "2026-12-05",
        "quota": "50 RPD (1,000 RPD with >=$10 lifetime credits); never routes to paid models",
        "rate_limits": "20 RPM shared across :free models",
        "context_window": 262144,
        "capabilities": ["chat", "resume_analysis", "job_match", "cover_letter", "screening", "interview_prep"],
        "docs": "https://openrouter.ai/collections/free-models/",
        "privacy": "Prompts leave this computer and are processed by OpenRouter and the upstream free model provider.",
        "test_result": "catalog_verified_no_key",
    },
    {
        "id": "groq",
        "name": "Groq (free developer tier)",
        "kind": "hosted",
        "endpoint": "https://api.groq.com/openai/v1",
        "default_model": "openai/gpt-oss-20b",
        "approved_free_models": ["openai/gpt-oss-20b", "openai/gpt-oss-120b"],
        "free": True,
        "paid": False,
        "requires_key": True,
        "verification_date": "2026-12-05",
        "quota": "1,000 RPD / 200,000 TPD on free developer tier",
        "rate_limits": "30 RPM / 8,000 TPM (combined input+output)",
        "context_window": 131072,
        "capabilities": ["chat", "resume_analysis", "job_match", "cover_letter", "screening"],
        "docs": "https://console.groq.com/docs/rate-limits",
        "privacy": "Prompts leave this computer and are processed by Groq.",
        "test_result": "not_tested_no_key",
    },
]


def is_trusted_destination(base_url: str | None = None) -> tuple[bool, str]:
    """Validate upstream AI endpoint against host allowlist, HTTPS & key rules."""
    url = (base_url or settings.AI_BASE_URL or "").strip()
    parsed = urlsplit(url)
    allowed_hosts = {
        item.strip().lower()
        for item in settings.AI_PROXY_ALLOWED_HOSTS.split(",")
        if item.strip()
    }
    host = (parsed.hostname or "").lower()
    provider = (settings.AI_PROVIDER or "ollama").strip().lower()
    hosted_provider = provider not in {"ollama", "local"}
    if (
        parsed.scheme not in {"http", "https"}
        or (hosted_provider and parsed.scheme != "https")
        or (hosted_provider and not (settings.AI_API_KEY or "").strip())
        or not host
        or host not in allowed_hosts
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
    ):
        return False, "AI provider endpoint is not allowed by server configuration"
    is_openrouter = provider == "openrouter" or (parsed.hostname or "").lower() == "openrouter.ai"
    if is_openrouter and settings.AI_MODEL and not settings.AI_MODEL.endswith(":free"):
        return False, "OpenRouter requires an explicit :free model variant"
    return True, ""


def _endpoint_host() -> str:
    parsed = urlsplit(settings.AI_BASE_URL)
    return (parsed.hostname or "").lower()


def is_loopback_provider(base_url: str | None = None) -> bool:
    """True when the AI endpoint that will serve a request runs on this machine.

    The per-user provider configuration (AI Settings) can point anywhere, so the
    consent gate must inspect the *resolved request target* rather than only the
    server-wide ``AI_BASE_URL``. Otherwise a user-configured hosted provider
    would transmit résumé data with ``hosted_consent=false``.
    """
    url = (base_url or "").strip()
    if not url:
        from . import ai_config

        target = ai_config.active_target() or {}
        url = str(target.get("base_url") or "")
    if not url:
        url = settings.AI_BASE_URL
    return (urlsplit(url).hostname or "").lower() in {"127.0.0.1", "localhost", "::1"}


def validate_openrouter_model(model_name: str | None) -> tuple[bool, str]:
    """Ensure OpenRouter endpoints only run explicit :free model variants."""
    provider = (settings.AI_PROVIDER or "ollama").strip().lower()
    is_openrouter = provider == "openrouter" or _endpoint_host() == "openrouter.ai"
    if is_openrouter and model_name and not str(model_name).strip().endswith(":free"):
        return False, "OpenRouter requires an explicit :free model variant"
    return True, ""


def enforce_hosted_consent(hosted_consent: bool, base_url: str | None = None) -> None:
    """Require explicit user opt-in before transmitting profile/resume data off-device."""
    if not is_loopback_provider(base_url) and not hosted_consent:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Explicit user consent is required before sending profile, resume, or job data to a hosted AI provider.",
        )


def current_status() -> dict:
    provider = (settings.AI_PROVIDER or "ollama").lower()
    meta = next((p for p in PROVIDERS if p["id"] == provider), None)
    if meta is None:
        meta = {
            "id": provider,
            "name": provider,
            "kind": "openai-compatible",
            "free": False,
            "paid": None,
            "requires_key": True,
            "docs": "",
            "privacy": "Unknown provider; review its data policy before use.",
        }
    return {
        **meta,
        "enabled": True,
        "model": settings.AI_MODEL,
        "endpoint_host": _endpoint_host(),
        "api_key_configured": bool((settings.AI_API_KEY or "").strip()),
        "timeout_seconds": settings.AI_TIMEOUT_SECONDS,
        "fallback_mode": settings.AI_FALLBACK_MODE,
        "thinking_enabled": settings.AI_THINKING,
        "privacy_notice": settings.AI_PRIVACY_NOTICE,
        "is_local": is_loopback_provider(),
    }


def registry() -> dict:
    provider = (settings.AI_PROVIDER or "ollama").lower()
    entries = []
    for item in PROVIDERS:
        entries.append(
            {
                **item,
                "enabled": item["id"] == provider,
                "configured": (
                    item["id"] == provider
                    and (
                        not item["requires_key"]
                        or bool((settings.AI_API_KEY or "").strip())
                    )
                ),
            }
        )
    return {
        "active": current_status(),
        "providers": entries,
        "note": (
            "Hosted providers are opt-in through Render/local environment variables. "
            "JobPilot never switches to a paid provider automatically."
        ),
    }
