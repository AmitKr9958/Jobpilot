"""Job preferences & filters (how the agent chooses what to apply to)."""

from __future__ import annotations

from sqlalchemy import Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, String, Text, JSON, func, UniqueConstraint, CheckConstraint
from sqlalchemy.orm import relationship

from ..base import Base, SoftDeleteMixin
from ..base import TimestampMixin


class CandidatePreferences(Base, SoftDeleteMixin):
    """Per-user job-discovery + automation preferences."""

    __tablename__ = "candidate_preferences"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)

    # Job discovery
    max_job_age_days = Column(Integer, nullable=False, default=7)
    remote_allowed = Column(Boolean, nullable=False, default=True)
    min_salary = Column(Integer, nullable=True)
    max_salary = Column(Integer, nullable=True)
    min_experience = Column(Integer, nullable=True)
    max_experience = Column(Integer, nullable=True)

    # Location (free text, e.g. "Delhi, Delhi NCR, Remote")
    # Empty by default: the product must never show fabricated preferences as
    # if the candidate had entered them. The user fills these in.
    preferred_locations = Column(String(2048), nullable=False, default="")

    # Enumeration filters
    employment_types = Column(String(1024), nullable=False, default="")
    required_skills = Column(String(2048), nullable=False, default="")
    company_exclusions = Column(String(2048), nullable=False, default="")
    industry_exclusions = Column(String(2048), nullable=False, default="")
    required_technologies = Column(String(1024), nullable=False, default="")
    seniority = Column(String(128), nullable=True, default="")

    # Automation policy
    auto_apply = Column(Boolean, nullable=False, default=False)
    max_applications_per_run = Column(Integer, nullable=False, default=5)
    max_applications_per_day = Column(Integer, nullable=False, default=12)
    delay_between_applications_seconds = Column(Integer, nullable=False, default=8)
    pause_on_captcha = Column(Boolean, nullable=False, default=True)
    pause_on_auth = Column(Boolean, nullable=False, default=True)
    approval_required = Column(Boolean, nullable=False, default=True)
    target_designations = Column(String(2048), nullable=False, default="")
    matching_weights_json = Column(Text, nullable=True)

    user = relationship("User", back_populates="preferences")

    def __repr__(self) -> str:
        return f"<CandidatePreferences user_id={self.user_id} auto_apply={self.auto_apply}>"
