"""Add live-provider uniqueness per user for AI provider configurations.

Revision ID: e1a2b3c4d5e6
Revises: d9f1c2a75e10
Create Date: 2026-12-11

``POST /ai/config`` checked for duplicate provider ids in application code only,
and ``PUT /ai/config/{id}`` could rename a provider onto an existing id, leaving
two live rows with the same ``(user_id, provider_id)`` pair. A partial unique
index fixes it at the storage layer while still allowing a soft-deleted id to be
reused (tombstones are excluded from the index).
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "e1a2b3c4d5e6"
down_revision = "d9f1c2a75e10"
branch_labels = None
depends_on = None

_INDEX = "uq_ai_provider_user_provider_live"


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "ai_provider_configs" not in set(inspector.get_table_names()):
        return
    existing = {index["name"] for index in inspector.get_indexes("ai_provider_configs")}
    if _INDEX in existing:
        return

    # De-duplicate any rows that predate the constraint: keep the oldest live row
    # and soft-delete later duplicates so no user data is destroyed.
    op.execute(
        sa.text(
            """
            UPDATE ai_provider_configs AS dup
               SET is_deleted = true,
                   deleted_at = CURRENT_TIMESTAMP,
                   enabled = false,
                   is_default = false
             WHERE dup.is_deleted = false
               AND EXISTS (
                     SELECT 1 FROM ai_provider_configs AS keep
                      WHERE keep.user_id = dup.user_id
                        AND keep.provider_id = dup.provider_id
                        AND keep.is_deleted = false
                        AND keep.id < dup.id
               )
            """
        )
    )
    dialect = bind.dialect.name
    if dialect == "sqlite":
        where = "is_deleted = 0"
    else:
        where = "is_deleted = false"
    op.execute(
        sa.text(
            f"CREATE UNIQUE INDEX {_INDEX} ON ai_provider_configs (user_id, provider_id) WHERE {where}"
        )
    )


def downgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name
    try:
        op.execute(sa.text(f"DROP INDEX {_INDEX}"))
    except Exception:  # noqa: BLE001 - index may not exist on a partial schema
        if dialect == "postgresql":
            op.execute(sa.text(f"DROP INDEX IF EXISTS {_INDEX}"))
