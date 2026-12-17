"""Human-assisted application execution tables (Phase 5).

Revision ID: g3c4d5e6f7a8
Revises: f2b3c4d5e6f7
Create Date: 2026-12-17

Additive only: two tables. ``agent_assisted_items`` is the human-assisted queue
(portal-blocked, prepared, missing-information applications) and
``agent_submission_registry`` is the idempotent submission/verification ledger.
No existing table is altered.
"""

from __future__ import annotations

from alembic import op

revision = "g3c4d5e6f7a8"
down_revision = "f2b3c4d5e6f7"
branch_labels = None
depends_on = None

_TABLES = ["agent_assisted_items", "agent_submission_registry"]


def _tables() -> dict:
    from backend.app.db.models.agent import AgentAssistedItem, AgentSubmissionRegistry

    return {
        AgentAssistedItem.__tablename__: AgentAssistedItem.__table__,
        AgentSubmissionRegistry.__tablename__: AgentSubmissionRegistry.__table__,
    }


def upgrade() -> None:
    bind = op.get_bind()
    for table in _tables().values():
        table.create(bind, checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    for table in reversed(list(_tables().values())):
        table.drop(bind, checkfirst=True)
