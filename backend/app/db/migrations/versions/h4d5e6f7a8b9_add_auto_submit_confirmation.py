"""Auto-submit confirmation timestamp (5.0 safety guard).

Revision ID: h4d5e6f7a8b9
Revises: g3c4d5e6f7a8
Create Date: 2026-12-18

Additive only: one nullable column.

Motivation: the 4.0 model defaulted ``auto_submit`` to True, so a database
backup taken before the fix can contain ``auto_submit=true`` rows. Restoring
such a backup would silently re-enable automatic submission. From now on
submission requires BOTH ``auto_submit=true`` and a non-NULL
``auto_submit_confirmed_at``, which is written only when a user explicitly
enables the toggle through the authenticated API. Legacy/restored rows have a
NULL confirmation and therefore fail closed; they stay truthy in the data but
cannot submit.

No data is backfilled: backfilling would grant consent the user never gave.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "h4d5e6f7a8b9"
down_revision = "g3c4d5e6f7a8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "agent_settings" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("agent_settings")}
    # f2b3c4d5e6f7 created the agent tables with ``Table.create`` using the
    # *current* ORM metadata.  A fresh upgrade therefore already has this
    # column (the model was updated with this safety guard before this
    # migration runs).  Be idempotent so a clean migration-only database
    # reaches head instead of failing with DuplicateColumn.
    if "auto_submit_confirmed_at" in columns:
        return
    op.add_column(
        "agent_settings",
        sa.Column("auto_submit_confirmed_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "agent_settings" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("agent_settings")}
    if "auto_submit_confirmed_at" in columns:
        op.drop_column("agent_settings", "auto_submit_confirmed_at")
