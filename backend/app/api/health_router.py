"""Health / liveness / readiness router.

The two endpoints answer deliberately different questions:

* ``/health``  — liveness. Is the process up and can it reach its database?
  Always HTTP 200 so an orchestrator does not restart a live process merely
  because its schema is stale.
* ``/ready``   — readiness. Can this process safely serve requests with the
  *schema it was built for*? Returns HTTP 503 for an unreachable database, a
  missing/behind/incompatible schema, or unsupported multiple migration heads.

Responses expose only coarse, safe reason codes; technical detail is logged
server-side and never returned.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from ..core import rate_limit
from ..db import session as db_session
from ..services import scheduler as scheduler_svc
from ..services import schema_readiness

router = APIRouter(prefix="/api/v1", tags=["System"])
_STARTED_AT = time.monotonic()


def _payload(db_status: str, schema: schema_readiness.SchemaStatus) -> dict:
    from .. import config as cfg

    ready = db_status == "ok" and schema.ok
    return {
        "service": cfg.settings.PROJECT_NAME,
        "version": cfg.settings.VERSION,
        "database": db_status,
        "schema": schema.schema_label,
        "readiness": "ready" if ready else "degraded",
        "rate_limit_backend": rate_limit.backend_mode(),
        "scheduler_running": scheduler_svc.is_running(),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/health")
def health(db: Session = Depends(db_session.get_db)):
    """Liveness probe: HTTP 200 whenever the process can answer.

    ``readiness`` in the body still reports the real serving state so a human
    or a monitoring system can see schema problems without the probe failing.
    """
    schema = schema_readiness.check_schema(db)
    db_status = "ok" if schema.reason != schema_readiness.REASON_DATABASE_UNAVAILABLE else "unavailable"
    payload = _payload(db_status, schema)
    payload["app_status"] = "ok"
    payload["uptime_seconds"] = int(time.monotonic() - _STARTED_AT)
    return payload


@router.get("/ready")
def readiness(response: Response, db: Session = Depends(db_session.get_db)):
    """Readiness probe: HTTP 200 only with a reachable, current schema."""
    schema = schema_readiness.check_schema(db)
    db_status = "ok" if schema.reason != schema_readiness.REASON_DATABASE_UNAVAILABLE else "unavailable"
    ready = db_status == "ok" and schema.ok
    payload = _payload(db_status, schema)
    payload["status"] = "ready" if ready else "not_ready"
    if not ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return payload
