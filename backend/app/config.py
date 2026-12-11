"""Central configuration for the backend (pydantic-settings)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Annotated, List

from pydantic import field_validator, Field
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"
        ),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # App identity
    PROJECT_NAME: str = "AI JobPilot Pro"
    VERSION: str = "3.5.0"
    ENVIRONMENT: Annotated[str, Field(default="development")] = "development"

    # Connection strings
    DATABASE_URL: Annotated[
        str,
        Field(
            default="postgresql+psycopg2://jobpilot:jobpilot@localhost:5432/jobpilot"
        ),
    ] = "postgresql+psycopg2://jobpilot:jobpilot@localhost:5432/jobpilot"
    REDIS_URL: Annotated[str, Field(default="redis://localhost:6379/0")] = "redis://localhost:6379/0"

    # Secrets & auth
    SECRET_KEY: Annotated[str, Field(default="jobpilot-local-dev-secret-change-before-deploying-32plus", min_length=32)] = "jobpilot-local-dev-secret-change-before-deploying-32plus"
    ALGORITHM: Annotated[str, Field(default="HS256")] = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: Annotated[int, Field(default=30)] = 30
    PASSWORD_RESET_EXPIRE_MINUTES: Annotated[int, Field(default=30)] = 30
    EMAIL_VERIFICATION_EXPIRE_MINUTES: Annotated[int, Field(default=60 * 24)] = 60 * 24

    # Dedicated AES-256-GCM encryption keys (must never equal SECRET_KEY).
    # Format: base64url/base64/hex 32-byte key, or "kid=key" (previous keys comma-separated).
    RESUME_ENCRYPTION_KEY: Annotated[str, Field(default="")] = ""
    RESUME_ENCRYPTION_PREVIOUS_KEYS: Annotated[str, Field(default="")] = ""
    OAUTH_ENCRYPTION_KEY: Annotated[str, Field(default="")] = ""
    OAUTH_ENCRYPTION_PREVIOUS_KEYS: Annotated[str, Field(default="")] = ""

    # Optional SMTP email delivery (never reported as active unless configured).
    SMTP_HOST: Annotated[str, Field(default="")] = ""
    SMTP_PORT: Annotated[int, Field(default=587)] = 587
    SMTP_USER: Annotated[str, Field(default="")] = ""
    SMTP_PASSWORD: Annotated[str, Field(default="")] = ""
    SMTP_FROM: Annotated[str, Field(default="")] = ""
    SMTP_USE_TLS: Annotated[bool, Field(default=True)] = True
    EMAIL_VERIFICATION_REQUIRED: Annotated[bool, Field(default=False)] = False

    # Proxy trust depth for X-Forwarded-For extraction (right-most trusted hops).
    TRUSTED_PROXY_COUNT: Annotated[int, Field(default=1, ge=0, le=10)] = 1

    # CORS (Frontend Origin) — stored as a list
    BACKEND_CORS_ORIGINS: Annotated[
        List[str],
        NoDecode,
        Field(
            default=[
                "http://localhost:3000",
                "http://127.0.0.1:3000",
                "http://localhost:5173",
                "http://127.0.0.1:5173",
            ]
        ),
    ] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    # Local dev convenience (set CREATE_ALL_ON_START=false in production; migrations own DDL)
    CREATE_ALL_ON_START: Annotated[bool, Field(default=False)] = False

    # Artefacts (encrypted resums, OCR exports, engagement reports)
    ARTIFACTS_DIR: Annotated[str, Field(default="data/artifacts")] = "data/artifacts"

    # AI provider (Ollama / OpenAI-compatible; optional)
    AI_PROVIDER: Annotated[str, Field(default="ollama")] = "ollama"
    # Optional server-side credential for hosted OpenAI-compatible providers.
    # It is never returned to the browser or written to logs.
    AI_API_KEY: Annotated[str, Field(default="")] = ""
    AI_BASE_URL: Annotated[str, Field(default="http://127.0.0.1:11434/v1")] = "http://127.0.0.1:11434/v1"
    AI_MODEL: Annotated[str, Field(default="qwen2.5:3b")] = "qwen2.5:3b"
    # A cold 3B model on a 2-core CPU can take several minutes to load from disk
    # before it emits its first token.  Warm requests are far faster.  Hosted
    # providers should set a shorter timeout explicitly.
    AI_TIMEOUT_SECONDS: Annotated[int, Field(default=300, ge=5, le=900)] = 300
    AI_FALLBACK_MODE: Annotated[str, Field(default="template")] = "template"
    # Reasoning control: Ollama "thinking" models spend the output budget on
    # hidden reasoning and can return empty content. Default to disabling it.
    AI_THINKING: Annotated[bool, Field(default=False)] = False
    # Opt-in: accept a reasoning-only message as the answer when content is empty.
    AI_REASONING_AS_CONTENT: Annotated[bool, Field(default=False)] = False
    # Never persist uploaded resumes or generated letters in usage logs unless
    # an operator explicitly opts in.
    AI_LOG_CONTENT: Annotated[bool, Field(default=False)] = False
    # Human-readable notice shown in the UI.  Empty means local-only.
    AI_PRIVACY_NOTICE: Annotated[str, Field(default="")] = ""

    # AI proxy allowlists are controlled only by backend environment configuration.
    # Never accept an upstream URL from an API request.
    AI_PROXY_ALLOWED_HOSTS: Annotated[str, Field(default="127.0.0.1,localhost,::1")] = "127.0.0.1,localhost,::1"
    AI_ALLOWED_MODELS: Annotated[str, Field(default="")] = ""
    # Per-user provider endpoints may point at loopback (local Ollama / LM Studio).
    # Allowed by default in development/test; a deployed, multi-tenant instance
    # must opt in explicitly because loopback is also where internal services live.
    AI_ALLOW_LOOPBACK_PROVIDERS: Annotated[bool, Field(default=False)] = False

    # Job discovery config (mirrors the existing job-agent policy)
    MAX_JOB_AGE_DAYS: Annotated[int, Field(default=7)] = 7
    HIGH_RELEVANCE_THRESHOLD: Annotated[float, Field(default=0.70)] = 0.70
    MEDIUM_RELEVANCE_THRESHOLD: Annotated[float, Field(default=0.40)] = 0.40

    # Scheduler / background maintenance tasks
    # SCHEDULER_TOKEN authenticates the machine caller of POST /api/v1/tasks/run.
    # Empty token means the endpoint refuses every request (fail closed).
    SCHEDULER_TOKEN: Annotated[str, Field(default="")] = ""
    # In-process APScheduler for per-user scheduled_jobs rows.
    SCHEDULER_ENABLED: Annotated[bool, Field(default=False)] = False

    @field_validator("BACKEND_CORS_ORIGINS", mode="before")
    @classmethod
    def split_cors(cls, v) -> List[str]:
        if isinstance(v, str):
            raw = v.strip()
            if raw.startswith("["):
                parsed = json.loads(raw)
                if not isinstance(parsed, list):
                    raise ValueError("BACKEND_CORS_ORIGINS JSON must be an array")
                return [str(o).strip() for o in parsed if str(o).strip()]
            return [o.strip() for o in raw.split(",") if o.strip()]
        return v

    @property
    def artifacts_path(self) -> Path:
        p = Path(self.ARTIFACTS_DIR)
        p.mkdir(parents=True, exist_ok=True)
        return p


settings = Settings()

_NON_PROD_ENV_NAMES = {"development", "dev", "test", "testing", "local"}


def is_non_production(environment: str | None = None) -> bool:
    """True for local/test environments; False for any deployed environment."""
    env = (environment if environment is not None else settings.ENVIRONMENT or "").strip().lower()
    return env in _NON_PROD_ENV_NAMES


def public_docs_enabled(environment: str | None = None) -> bool:
    """API documentation (Swagger/ReDoc/OpenAPI) is a local-development affordance.

    It is disabled by default in every deployed environment so the schema is not
    publicly enumerable. Health/readiness/version endpoints remain available.
    """
    return is_non_production(environment)
