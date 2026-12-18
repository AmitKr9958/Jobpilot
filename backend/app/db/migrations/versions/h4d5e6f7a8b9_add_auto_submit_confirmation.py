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
    op.add_column(
        "agent_settings",
        sa.Column("auto_submit_confirmed_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("agent_settings", "auto_submit_confirmed_at")
