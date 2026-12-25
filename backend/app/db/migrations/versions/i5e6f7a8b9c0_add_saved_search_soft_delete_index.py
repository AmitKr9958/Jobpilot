"""Add the soft-delete index declared by the SavedSearch ORM model.

Revision ID: i5e6f7a8b9c0
Revises: h4d5e6f7a8b9
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "i5e6f7a8b9c0"
down_revision: Union[str, Sequence[str], None] = "h4d5e6f7a8b9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_INDEX = "ix_saved_searches_is_deleted"


def _index_names(bind: sa.Connection, table: str) -> set[str]:
    inspector = sa.inspect(bind)
    if table not in inspector.get_table_names():
        return set()
    return {row["name"] for row in inspector.get_indexes(table)}


def upgrade() -> None:
    bind = op.get_bind()
    if "saved_searches" not in sa.inspect(bind).get_table_names():
        return
    if _INDEX not in _index_names(bind, "saved_searches"):
        op.create_index(_INDEX, "saved_searches", ["is_deleted"], unique=False)


def downgrade() -> None:
    bind = op.get_bind()
    if _INDEX in _index_names(bind, "saved_searches"):
        op.drop_index(_INDEX, table_name="saved_searches")
