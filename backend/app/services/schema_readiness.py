"""Schema-aware readiness validation.

Readiness must answer a stronger question than "is the database reachable?":
*can this process safely serve requests against the schema it was built for?*

On PostgreSQL (the only supported deployment engine) the check verifies:

1. connectivity;
2. the ``alembic_version`` table exists;
3. exactly one revision is recorded;
4. the recorded revision equals the single Alembic head shipped with the code;
5. there is exactly one migration head (multiple heads are unsupported);
6. every critical table and column exists.

On SQLite (development/unit-test only) the Alembic revision has no meaning
because the test harness builds the schema from ``Base.metadata``; the check
therefore validates the critical structures only.

Responses never include connection strings, SQL or credentials.  Technical
detail is logged server-side; callers receive a coarse, safe reason code.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

logger = logging.getLogger("jobpilot.pro.readiness")

_BACKEND_ROOT = Path(__file__).resolve().parents[2]
ALEMBIC_INI = _BACKEND_ROOT / "alembic.ini"

# Structures without which the product cannot serve a single request safely.
CRITICAL_TABLES: tuple[str, ...] = (
    "users",
    "companies",
    "jobs",
    "resumes",
    "resume_sections",
    "candidate_preferences",
    "saved_jobs",
    "applications",
    "job_match_scores",
)

CRITICAL_COLUMNS: dict[str, tuple[str, ...]] = {
    "users": ("id", "email", "password_hash", "role", "is_active", "token_version"),
    "jobs": ("id", "title", "url", "source", "is_deleted"),
    "resumes": ("id", "user_id", "file_path", "status"),
    "candidate_preferences": ("id", "user_id"),
    "saved_jobs": ("id", "user_id", "job_id"),
    "applications": ("id", "user_id", "job_id", "status", "reviewed", "submission_date"),
    "job_match_scores": ("id", "user_id", "job_id"),
}

# Safe, non-sensitive reason codes exposed by the API.
REASON_READY = "ready"
REASON_DATABASE_UNAVAILABLE = "database_unavailable"
REASON_SCHEMA_MISSING = "schema_missing"
REASON_SCHEMA_OUTDATED = "schema_outdated"
REASON_SCHEMA_MULTIPLE_HEADS = "schema_multiple_heads"
REASON_SCHEMA_INCOMPATIBLE = "schema_incompatible"


@dataclass(frozen=True)
class SchemaStatus:
    ok: bool
    reason: str

    @property
    def schema_label(self) -> str:
        """Coarse status for the health payload (never a trace or SQL)."""
        return "ok" if self.ok else self.reason


@lru_cache(maxsize=1)
def expected_heads() -> tuple[str, ...]:
    """The migration heads shipped with this build (never hardcoded)."""
    config = Config(str(ALEMBIC_INI))
    script = ScriptDirectory.from_config(config)
    return tuple(script.get_heads())


def _structure_problems(db: Session) -> list[str]:
    """Return a list of missing critical tables/columns (empty means fine)."""
    inspector = inspect(db.get_bind())
    problems: list[str] = []
    tables = set(inspector.get_table_names(schema="public")) if _is_postgres(db) else set(inspector.get_table_names())
    for table in CRITICAL_TABLES:
        if table not in tables:
            problems.append(f"missing_table:{table}")
            continue
        if table in CRITICAL_COLUMNS:
            try:
                columns = {col["name"] for col in inspector.get_columns(table, schema="public" if _is_postgres(db) else None)}
            except Exception:  # noqa: BLE001 - reflection failure is a schema problem
                problems.append(f"unreadable_table:{table}")
                continue
            for column in CRITICAL_COLUMNS[table]:
                if column not in columns:
                    problems.append(f"missing_column:{table}.{column}")
    return problems


def _is_postgres(db: Session) -> bool:
    try:
        return db.get_bind().dialect.name == "postgresql"
    except Exception:  # noqa: BLE001
        return False


def check_schema(db: Session) -> SchemaStatus:
    """Validate connectivity + schema compatibility for this build."""
    try:
        db.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001 - any connectivity failure is a hard not-ready
        logger.warning("Readiness: database connection failed", exc_info=True)
        return SchemaStatus(False, REASON_DATABASE_UNAVAILABLE)

    if _is_postgres(db):
        try:
            heads = expected_heads()
        except Exception:  # noqa: BLE001 - broken migration configuration must fail closed
            logger.exception("Readiness: could not load Alembic migration configuration")
            return SchemaStatus(False, REASON_SCHEMA_INCOMPATIBLE)

        if len(heads) != 1:
            logger.error("Readiness: repository has %d migration heads: %s", len(heads), heads)
            return SchemaStatus(False, REASON_SCHEMA_MULTIPLE_HEADS)

        try:
            revision_rows = db.execute(text("SELECT version_num FROM alembic_version")).fetchall()
        except Exception:  # noqa: BLE001 - table absent or unreadable
            logger.warning("Readiness: alembic_version is missing or unreadable", exc_info=True)
            return SchemaStatus(False, REASON_SCHEMA_MISSING)

        revisions = [str(row[0]) for row in revision_rows]
        if len(revisions) != 1:
            logger.error("Readiness: expected one alembic revision row, found %s", revisions)
            return SchemaStatus(False, REASON_SCHEMA_MULTIPLE_HEADS)
        if revisions[0] != heads[0]:
            logger.error("Readiness: database revision %s != build head %s", revisions[0], heads[0])
            return SchemaStatus(False, REASON_SCHEMA_OUTDATED)

    problems = _structure_problems(db)
    if problems:
        logger.error("Readiness: schema structure problems: %s", problems)
        return SchemaStatus(False, REASON_SCHEMA_INCOMPATIBLE)

    return SchemaStatus(True, REASON_READY)
