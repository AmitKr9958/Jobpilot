"""Clear fabricated preference defaults that were persisted for real accounts.

Revision ID: d9f1c2a75e10
Revises: c4a7e91b2d63
Create Date: 2026-12-11

Before 3.5.0 the ``candidate_preferences`` model shipped non-empty defaults
("Delhi, Gurugram, Noida, Delhi NCR, Remote" and an invented Power-BI skill list)
and ``GET /users/me/preferences`` lazily inserted that row on first read, so
every account looked like it had job preferences the candidate never entered.

New accounts now start empty. This migration cleans up rows that still carry the
*exact* historical default set. It is deliberately conservative: a row is only
cleared when **all** placeholder columns still match the old defaults, which is
strong evidence that the candidate never edited them. Any row where the user
changed even one field is left untouched. The downgrade is intentionally a no-op:
restoring fabricated data would be wrong.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "d9f1c2a75e10"
down_revision = "c4a7e91b2d63"
branch_labels = None
depends_on = None

_HISTORICAL_DEFAULTS = {
    "preferred_locations": "Delhi, Gurugram, Noida, Delhi NCR, Remote",
    "employment_types": "Full Time,Contract,Freelance",
    "required_skills": (
        "Power BI,DAX,Power Query,M,SQL,T-SQL,data modeling,ETL,"
        "dashboard development,reporting automation,analytics,Microsoft Fabric"
    ),
    "required_technologies": "SQL,Power BI,DAX,T-SQL",
}


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "candidate_preferences" not in set(inspector.get_table_names()):
        return
    columns = {column["name"] for column in inspector.get_columns("candidate_preferences")}
    if not set(_HISTORICAL_DEFAULTS).issubset(columns):
        return

    table = sa.table(
        "candidate_preferences",
        *[sa.column(name, sa.String) for name in _HISTORICAL_DEFAULTS],
    )
    conditions = [table.c[name] == value for name, value in _HISTORICAL_DEFAULTS.items()]
    op.execute(
        table.update()
        .where(sa.and_(*conditions))
        .values({name: "" for name in _HISTORICAL_DEFAULTS})
    )


def downgrade() -> None:
    # Never re-introduce fabricated candidate data.
    return
