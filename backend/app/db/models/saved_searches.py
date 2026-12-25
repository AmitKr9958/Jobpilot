"""User saved job searches and alert toggles."""

from __future__ import annotations

from sqlalchemy import Boolean, Column, ForeignKey, Integer, String
from sqlalchemy.orm import relationship

from ..base import Base


class SavedSearch(Base):
    """A reusable job search query + filter preset saved by a user."""

    __tablename__ = "saved_searches"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(200), nullable=False)
    query = Column(String(512), nullable=False, default="")
    filters_json = Column(String(10000), nullable=True)
    is_alert_enabled = Column(Boolean, nullable=False, default=False)

    user = relationship("User")