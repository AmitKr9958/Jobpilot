"""Application factory + entrypoint for AI JobPilot Pro backend."""

from __future__ import annotations

import logging
import os
import re
import secrets
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from . import config
from .config import settings
from .core import security
from .db.session import engine, get_db, SessionLocal
from .db.base import Base
from .api import (
    analytics_router, ai_proxy_router, ai_usage_router, application_router,
    audit_router, auth_router, automation_router, company_router,
    cover_letter_router, health_router, integration_router, interview_router,
    job_router, jobs_router, notification_router, resume_router,
    saved_jobs_router, screening_router, search_history_router, subscription_router,
    tasks_router, users_router, agent_router, assisted_router, links_router,
    admin_router,
)
from .api.ai_config_router import router as ai_config_router
from .services.ai_config import ProviderValidationError

# --------------------------------------------------------------------------- #
# Logging
# --------------------------------------------------------------------------- #
logging.basicConfig(
    level=logging.INFO if settings.ENVIRONMENT == "development" else logging.WARNING,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)
logger = logging.getLogger("jobpilot.pro")
STARTED_AT = time.monotonic()

_NON_PROD_ENVS = {"development", "dev", "test", "testing", "local"}
_IS_DEPLOYED_ENV = settings.ENVIRONMENT.strip().lower() not in _NON_PROD_ENVS

# A wildcard origin combined with credentialed requests is invalid and
# dangerous.  Fail closed in deployed environments instead of silently weakening CORS.
if "*" in settings.BACKEND_CORS_ORIGINS:
    if _IS_DEPLOYED_ENV:
        raise RuntimeError(
            "Wildcard CORS is forbidden outside dev/test; configure explicit origins"
        )
    logger.warning("Wildcard CORS configured in a non-production environment")

if _IS_DEPLOYED_ENV and (
    settings.SECRET_KEY == "jobpilot-local-dev-secret-change-before-deploying-32plus"
    or len(settings.SECRET_KEY.strip()) < 32
):
    raise RuntimeError(
        "Default or short SECRET_KEY is forbidden outside dev/test; configure a 32+ char secret"
    )

if _IS_DEPLOYED_ENV:
    from .core.encryption import validate_encryption_configuration

    validate_encryption_configuration()

# Fail closed if a deployed environment would silently rely on process-local
# rate limiting (not shared across workers).
if _IS_DEPLOYED_ENV:
    from .core import rate_limit as _rate_limit

    _rate_limit.assert_production_configuration()


from sqlalchemy import text
from sqlalchemy import inspect as sqlalchemy_inspect

# --------------------------------------------------------------------------- #
# Lifespan
# --------------------------------------------------------------------------- #
@asynccontextmanager
async def lifespan(app: FastAPI):
    # DEV-only: create all tables so `uvicorn app.main:app` works out of the box.
    # In deployed environments, provision Postgres + run `alembic upgrade head`.
    if settings.CREATE_ALL_ON_START and not _IS_DEPLOYED_ENV:
        with SessionLocal() as session:
            inspector = sqlalchemy_inspect(engine)
            tables = inspector.get_table_names()
            if not tables:
                Base.metadata.create_all(bind=engine)
                logger.info("Created all tables from Base.metadata (dev bootstrap).")

    if settings.SCHEDULER_ENABLED:
        try:
            from .services.scheduler import start_scheduler

            start_scheduler()
            logger.info("Background scheduler started.")
        except Exception:
            logger.exception("Background scheduler failed to start.")
    else:
        logger.info("Background scheduler disabled (SCHEDULER_ENABLED=false).")

    try:
        yield
    finally:
        if settings.SCHEDULER_ENABLED:
            try:
                from .services.scheduler import shutdown_scheduler

                shutdown_scheduler()
            except Exception:
                logger.exception("Background scheduler shutdown error.")


app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description=(
        "AI JobPilot Pro — job search, resume optimisation, and application automation.\n"
        "Docs: /docs | OpenAPI: /openapi.json"
    ),
    lifespan=lifespan,
    # Documentation is a local-development affordance; disabled by default in
    # deployed environments so the API schema is not publicly enumerable.
    docs_url="/docs" if config.public_docs_enabled() else None,
    redoc_url="/redoc" if config.public_docs_enabled() else None,
    openapi_url="/openapi.json" if config.public_docs_enabled() else None,
)

_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    raw_id = request.headers.get("X-Request-ID", "").strip()
    req_id = raw_id if _REQUEST_ID_RE.match(raw_id) else secrets.token_hex(8)
    request.state.request_id = req_id
    started = time.monotonic()
    response = await call_next(request)
    elapsed_ms = int((time.monotonic() - started) * 1000)
    response.headers.setdefault("X-Request-ID", req_id)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault(
        "Permissions-Policy", "geolocation=(), microphone=(), camera=()"
    )
    if request.url.path.startswith("/api/v1/") and request.url.path not in {
        "/api/v1/health",
        "/api/v1/ready",
        "/api/v1/version",
    }:
        response.headers.setdefault("Cache-Control", "no-store")
    if _IS_DEPLOYED_ENV:
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=63072000; includeSubDomains; preload"
        )
    if response.status_code >= 500:
        logger.warning(
            "HTTP %s method=%s path=%s request_id=%s duration_ms=%s",
            response.status_code,
            request.method,
            request.url.path,
            req_id,
            elapsed_ms,
        )
    return response


# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.BACKEND_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept", "Origin", "X-Requested-With"],
    expose_headers=["Content-Disposition"],
)

# Routers
app.include_router(health_router, tags=["System"])
app.include_router(auth_router, prefix="/api/v1/auth", tags=["Authentication"])
app.include_router(users_router, prefix="/api/v1/users", tags=["Users"])
app.include_router(jobs_router, prefix="/api/v1/jobs", tags=["Jobs"])
app.include_router(application_router, prefix="/api/v1/applications", tags=["Applications"])
app.include_router(resume_router, prefix="/api/v1/resumes", tags=["Resumes"])
app.include_router(saved_jobs_router, prefix="/api/v1/saved-jobs", tags=["Saved Jobs"])
app.include_router(cover_letter_router, prefix="/api/v1/cover-letters", tags=["Cover Letters"])
app.include_router(company_router, prefix="/api/v1/companies", tags=["Companies"])
app.include_router(screening_router, prefix="/api/v1/screening", tags=["Screening"])
app.include_router(interview_router, prefix="/api/v1/interviews", tags=["Interviews"])
app.include_router(automation_router, prefix="/api/v1/automation", tags=["Automation"])
app.include_router(notification_router, prefix="/api/v1/notifications", tags=["Notifications"])
app.include_router(subscription_router, prefix="/api/v1/subscriptions", tags=["Subscriptions"])
app.include_router(integration_router, prefix="/api/v1/integrations", tags=["Integrations"])
app.include_router(audit_router, prefix="/api/v1/audit", tags=["Admin"])
app.include_router(analytics_router, prefix="/api/v1/analytics", tags=["Analytics"])
app.include_router(ai_usage_router, prefix="/api/v1/ai-usage", tags=["AI"])
app.include_router(ai_proxy_router, prefix="/api/v1/ai", tags=["AI Proxy"])
app.include_router(ai_config_router, prefix="/api/v1/ai/config", tags=["AI Providers"])
app.include_router(search_history_router, prefix="/api/v1/search-history", tags=["Search"])
app.include_router(tasks_router, prefix="/api/v1/tasks", tags=["Tasks"])
app.include_router(agent_router, prefix="/api/v1", tags=["Autonomous Agent"])
app.include_router(assisted_router, prefix="/api/v1", tags=["Human-Assisted Applications"])
app.include_router(links_router, prefix="/api/v1", tags=["Application Links"])
app.include_router(admin_router, prefix="/api/v1", tags=["Admin"])

# Custom error payloads for a clean, documented API
@app.exception_handler(security.PolicyViolation)
async def policy_handler(request, exc):
    return JSONResponse(status_code=403, content={"detail": str(exc), "code": "policy_violation"})


@app.exception_handler(ProviderValidationError)
async def provider_config_error_handler(request, exc: ProviderValidationError):
    """AI-provider configuration problems are user errors, not server faults.

    Without this handler they fell through to the generic 500 handler, e.g. after
    a user deleted or disabled their last provider: the UI showed an opaque
    "Internal server error" instead of telling them to fix AI Settings.
    """
    return JSONResponse(
        status_code=409,
        content={"detail": str(exc), "code": "ai_provider_configuration"},
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    req_id = getattr(request.state, "request_id", None) or secrets.token_hex(8)
    logger.error(
        "Unhandled %s on %s %s request_id=%s",
        type(exc).__name__,
        request.method,
        request.url.path,
        req_id,
    )
    headers = {"X-Request-ID": req_id}
    origin = request.headers.get("origin")
    if origin and (
        origin in settings.BACKEND_CORS_ORIGINS
        or (not _IS_DEPLOYED_ENV and "*" in settings.BACKEND_CORS_ORIGINS)
    ):
        headers["Access-Control-Allow-Origin"] = origin
        headers["Access-Control-Allow-Credentials"] = "true"
        headers["Vary"] = "Origin"
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error", "request_id": req_id},
        headers=headers,
    )


@app.get("/", include_in_schema=False)
async def root():
    return {
        "service": settings.PROJECT_NAME,
        "status": "ok",
    }


@app.get("/api/v1/version", tags=["System"])
async def version():
    """Deployment identity used to verify which commit is actually live."""
    commit = (
        os.environ.get("RENDER_GIT_COMMIT")
        or os.environ.get("VERCEL_GIT_COMMIT_SHA")
        or os.environ.get("GIT_COMMIT")
        or "unknown"
    )
    return {
        "service": settings.PROJECT_NAME,
        "version": settings.VERSION,
        "commit": commit[:40],
        "uptime_seconds": int(time.monotonic() - STARTED_AT),
    }
