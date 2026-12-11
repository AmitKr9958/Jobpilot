"""Add ai_usage_logs.status and ai_usage_logs.error (AI failure metering).

Revision ID: c4a7e91b2d63
Revises: a6d3f8c04e21
Create Date: 2026-12-11

Only additive, nullable/defaulted columns so existing rows stay valid:
* ``status`` is NOT NULL with server_default "ok" (every pre-existing row was
  recorded as a successful call by the old code).
* ``error`` is nullable bounded text that never stores credentials or prompt
  content, only a short failure reason.
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "c4a7e91b2d63"
down_revision = "a6d3f8c04e21"
branch_labels = None
depends_on = None


def _columns(inspector: sa.Inspector, table: str) -> set[str]:
    return {column["name"] for column in inspector.get_columns(table)}


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "ai_usage_logs" not in set(inspector.get_table_names()):
        return

    columns = _columns(inspector, "ai_usage_logs")
    if "status" not in columns:
        op.add_column(
            "ai_usage_logs",
            sa.Column("status", sa.String(32), nullable=False, server_default="ok"),
        )
    if "error" not in columns:
        op.add_column(
            "ai_usage_logs",
            sa.Column("error", sa.String(500), nullable=True),
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "ai_usage_logs" not in set(inspector.get_table_names()):
        return

    columns = _columns(inspector, "ai_usage_logs")
    with op.batch_alter_table("ai_usage_logs") as batch_op:
        if "error" in columns:
            batch_op.drop_column("error")
        if "status" in columns:
            batch_op.drop_column("status")
