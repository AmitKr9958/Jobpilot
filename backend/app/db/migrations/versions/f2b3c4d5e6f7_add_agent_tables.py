"""Add JobPilot 4.0 autonomous-agent tables.

Revision ID: f2b3c4d5e6f7
Revises: e1a2b3c4d5e6
Create Date: 2026-12-16

Additive only: twelve new ``agent_*`` tables. No existing table is altered, so
the 3.5.0 product keeps working unchanged and downgrade simply drops the new
tables (application history inside them is the only thing lost, which is why the
rollback guide tells the operator to back up first).
"""

from __future__ import annotations

from alembic import op

revision = "f2b3c4d5e6f7"
down_revision = "e1a2b3c4d5e6"
branch_labels = None
depends_on = None

_AGENT_TABLES = [
    "agent_settings",
    "agent_jobs",
    "agent_applications",
    "agent_attempts",
    "agent_questions",
    "agent_answers",
    "agent_missing_info",
    "agent_knowledge_facts",
    "agent_sessions",
    "agent_worker_runs",
    "agent_activity",
    "agent_ats_profiles",
]


def _tables() -> dict:
    from backend.app.db.models.agent import (
        AgentActivity,
        AgentAnswer,
        AgentApplication,
        AgentAttempt,
        AgentAtsProfile,
        AgentJob,
        AgentKnowledgeFact,
        AgentMissingInfo,
        AgentQuestion,
        AgentSession,
        AgentSettings,
        AgentWorkerRun,
    )

    models = [
        AgentSettings,
        AgentJob,
        AgentApplication,
        AgentAttempt,
        AgentQuestion,
        AgentAnswer,
        AgentMissingInfo,
        AgentKnowledgeFact,
        AgentSession,
        AgentWorkerRun,
        AgentActivity,
        AgentAtsProfile,
    ]
    return {model.__tablename__: model.__table__ for model in models}


def upgrade() -> None:
    bind = op.get_bind()
    for table in _tables().values():
        table.create(bind, checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    for table in reversed(list(_tables().values())):
        table.drop(bind, checkfirst=True)
