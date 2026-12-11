"""AI usage metering (tokens, cost, latency) per run."""

from __future__ import annotations

from sqlalchemy import Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, String, Text, JSON, func, UniqueConstraint, CheckConstraint
from sqlalchemy.orm import relationship

from ..base import Base
from ..base import TimestampMixin


class AIUsageLog(Base):
    """Metered AI calls (match scoring, resume rewrite, cover letter, chat)."""

    __tablename__ = "ai_usage_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    usage_type = Column(String(128), nullable=False)  # job_match | resume_generate | cover_letter_generate | chat_assistant
    provider = Column(String(64), nullable=False)  # ollama | anthropic | openai
    model = Column(String(128), nullable=True)
    prompt_tokens = Column(Integer, nullable=False, default=0)
    completion_tokens = Column(Integer, nullable=False, default=0)
    total_tokens = Column(Integer, nullable=False, default=0)
    latency_seconds = Column(Float, nullable=True)
    cost_usd = Column(Float, nullable=True)
    input_text = Column(Text, nullable=True)  # truncated input for audit
    output_text = Column(Text, nullable=True)  # truncated output for audit
    # Outcome of the call: "ok" | "fallback" | "template" | "error".
    # Never contains credentials or request content; just the failure class/message.
    status = Column(String(32), nullable=False, default="ok", server_default="ok")
    error = Column(String(500), nullable=True)  # short bounded failure reason

    user = relationship("User", back_populates="ai_usage")

    def __repr__(self) -> str:
        return f"<AIUsageLog id={self.id} user_id={self.user_id} type={self.usage_type}>"
