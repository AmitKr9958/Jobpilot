"""Declarative base + common table mixins."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import Boolean, Column, DateTime, func
from sqlalchemy.orm import DeclarativeBase, declared_attr

from .session import now

# --------------------------------------------------------------------------- #
# Shared mixins
# --------------------------------------------------------------------------- #
class TimestampMixin:
    """created_at / updated_at for every table."""

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    # ``server_onupdate`` alone does not emit an UPDATE value on SQLite (and
    # would require an external PostgreSQL trigger).  A Python-side onupdate
    # keeps updated_at correct on every supported database.
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=now
    )


class SoftDeleteMixin:
    """Soft-delete support: is_deleted flag + deleted_at timestamp."""

    is_deleted: bool = False
    deleted_at: Optional[datetime] = None

    @declared_attr
    def __table_args__(self):  # type: ignore[return-type]
        # Row-level access control: every SELECT must filter is_deleted=False
        # unless the caller is explicitly flagging deletion (admin/restore paths).
        return ({"info": {"soft_delete": True}},)

    def soft_delete(self) -> None:
        self.is_deleted = True
        self.deleted_at = now()


class AuditableMixin:
    """Created/updated by + audit trap (filled by a pre-commit hook if present)."""

    created_by: Optional[int] = None
    updated_by: Optional[int] = None
    audit_payload: Optional[dict] = None


class Base(DeclarativeBase):
    """Base for all JobPilot Pro ORM models."""

    # Universal timestamps + soft delete, mixed in by convention
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=now
    )
    # Soft-delete flag + timestamp (persisted to the DB)
    is_deleted = Column(Boolean, nullable=False, default=False, index=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)

    def soft_delete(self) -> None:
        self.is_deleted = True
        self.deleted_at = now()

    def restore(self) -> None:
        self.is_deleted = False
        self.deleted_at = None

    def __repr__(self):
        cols = {c.name: getattr(self, c.name) for c in self.__table__.columns}
        return f"<{type(self).__name__} {cols}>"
