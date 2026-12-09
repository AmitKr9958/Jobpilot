"""Add pg_trgm GIN indexes for job/company search (reversible).

Search currently uses leading-wildcard ILIKE (sequential scans). This migration
installs the pg_trgm extension and GIN trigram indexes on the columns used by
job title/description and company-name search.

Safety:
- `CREATE EXTENSION IF NOT EXISTS` is idempotent; if the database role lacks
  permission the migration fails closed (it does not silently skip).
- Indexes are created non-concurrently because migrations run inside a
  transaction; on large production tables run the equivalent CREATE INDEX
  CONCURRENTLY manually before applying this revision.
- `downgrade` drops only the indexes created here, never the extension.
"""

from __future__ import annotations

from alembic import op

revision = "f5c2e8a91d03"
down_revision = "e3f7a9c1b204"
branch_labels = None
depends_on = None

INDEXES = (
    "ix_jobs_title_trgm",
    "ix_jobs_description_trgm",
    "ix_companies_name_trgm",
)


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_jobs_title_trgm "
        "ON jobs USING gin (title gin_trgm_ops)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_jobs_description_trgm "
        "ON jobs USING gin (job_description gin_trgm_ops)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_companies_name_trgm "
        "ON companies USING gin (name gin_trgm_ops)"
    )


def downgrade() -> None:
    for name in INDEXES:
        op.execute(f"DROP INDEX IF EXISTS {name}")
