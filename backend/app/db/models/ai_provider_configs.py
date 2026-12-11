"""Per-user AI provider config."""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy import Boolean, Column, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import relationship

from ..base import Base


class AIProviderConfig(Base):
    """A user-owned AI provider endpoint with an encrypted API key."""

    __tablename__ = "ai_provider_configs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    provider_id = Column(String(64), nullable=False)
    name = Column(String(120), nullable=False)
    kind = Column(String(32), nullable=False, default="openai")
    base_url = Column(String(1024), nullable=False)
    chat_path = Column(String(128), nullable=False, default="/chat/completions")
    models_path = Column(String(128), nullable=True, default="/models")
    encrypted_api_key = Column(Text, nullable=True)
    default_model = Column(String(256), nullable=False, default="")
    available_models_json = Column(Text, nullable=True, default="[]")
    enabled = Column(Boolean, nullable=False, default=True)
    is_default = Column(Boolean, nullable=False, default=False)
    last_test_status = Column(String(32), nullable=True)
    last_test_error = Column(String(500), nullable=True)
    last_tested_at = Column(String(64), nullable=True)

    user = relationship("User", backref="ai_provider_configs")

    # Live provider ids are unique per user. Soft-deleted tombstones are excluded
    # so a deleted id can be reused (and keeps its audit history).
    __table_args__ = (
        Index(
            "uq_ai_provider_user_provider_live",
            "user_id",
            "provider_id",
            unique=True,
            postgresql_where=sa.text("is_deleted = false"),
            sqlite_where=sa.text("is_deleted = 0"),
        ),
    )

    def __repr__(self) -> str:
        return f"<AIProviderConfig user_id={self.user_id} provider_id={self.provider_id}>"


class AIRoutingRule(Base):
    """Per-task provider/model routing (e.g. cover letters -> model X)."""

    __tablename__ = "ai_routing_rules"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    task = Column(String(64), nullable=False)
    provider_config_id = Column(Integer, ForeignKey("ai_provider_configs.id", ondelete="CASCADE"), nullable=False)
    model = Column(String(256), nullable=False)
    fallback_provider_config_id = Column(Integer, ForeignKey("ai_provider_configs.id", ondelete="SET NULL"), nullable=True)
    fallback_model = Column(String(256), nullable=True)

    user = relationship("User", backref="ai_routing_rules")

    # Mirrors the production migration so dev/test create_all() is equally strict.
    __table_args__ = (UniqueConstraint("user_id", "task", name="uq_ai_routing_user_task"),)

    def __repr__(self) -> str:
        return f"<AIRoutingRule user_id={self.user_id} task={self.task}>"
