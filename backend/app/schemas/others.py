"""Screening, interview, automation, notification, subscription, integration, audit, ai-usage, search-history schemas."""

from datetime import date, datetime


from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, ConfigDict



# --------------------------------------------------------------------------- #
# Screening
# --------------------------------------------------------------------------- #
class ScreeningQuestionRead(BaseModel):
    id: int
    company_id: Optional[int] = None
    job_id: Optional[int] = None
    question: str
    position: Optional[str] = None
    required: bool = True
    placeholder: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)



class ScreeningAnswerCreate(BaseModel):
    application_id: int
    question_id: int
    answer_text: Optional[str] = None


class ScreeningAnswerRead(BaseModel):
    id: int
    application_id: int
    question_id: int
    answer_text: Optional[str] = None
    is_optional: bool = False
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

# Interview
# --------------------------------------------------------------------------- #
class InterviewRecordRead(BaseModel):
    id: int
    user_id: int
    application_id: Optional[int] = None
    job_id: Optional[int] = None
    stage: str
    status: str = "upcoming"
    scheduled_date: Optional[date] = None
    interview_date: Optional[date] = None
    interviewer: Optional[str] = None
    notes: Optional[str] = None

    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class InterviewRecordCreate(BaseModel):
    job_id: int
    application_id: Optional[int] = None
    stage: str
    status: str = "upcoming"
    scheduled_date: Optional[date] = None
    interview_date: Optional[date] = None
    interviewer: Optional[str] = None
    notes: Optional[str] = None


class InterviewRecordUpdate(BaseModel):
    stage: Optional[str] = None
    status: Optional[str] = None
    scheduled_date: Optional[date] = None
    interview_date: Optional[date] = None
    interviewer: Optional[str] = None
    notes: Optional[str] = None


# --------------------------------------------------------------------------- #
# Automation
# --------------------------------------------------------------------------- #
class AutomationTaskCreate(BaseModel):
    task_type: str
    payload_json: Optional[str] = None


class AutomationTaskRead(BaseModel):
    id: int
    user_id: int
    task_type: str
    status: str = "queued"
    payload_json: Optional[str] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)



class AutomationLogRead(BaseModel):
    id: int
    task_id: int
    level: str
    message: str
    payload_json: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)



# --------------------------------------------------------------------------- #
# Notification / Subscription / Integration / Audit / AI usage / Search history
# --------------------------------------------------------------------------- #
class NotificationRead(BaseModel):
    id: int
    user_id: int
    channel: str
    title: str
    body: Optional[str] = None
    severity: str = "info"
    is_read: bool = False
    is_dismissed: bool = False
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)



class NotificationPreferenceRead(BaseModel):
    id: int
    user_id: int
    channel: str
    is_enabled: bool = True
    frequency: str = "immediate"
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)



class SubscriptionRead(BaseModel):
    id: int
    user_id: int
    plan: str
    status: str = "active"
    current_period_end: Optional[date] = None
    off_count: int = 0
    seat_count: int = 1
    is_active: bool = True
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)



class UserIntegrationRead(BaseModel):
    """Public integration metadata. Credentials are write-only."""

    id: int
    user_id: int
    platform: str
    is_active: bool = True
    expires_at: Optional[date] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class UserIntegrationPublic(UserIntegrationRead):
    """Alias used by the API so credential fields can never be serialized."""

    pass



class AIUsageRead(BaseModel):
    id: int
    user_id: int
    usage_type: str
    provider: str
    model: Optional[str] = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    latency_seconds: Optional[float] = None
    cost_usd: Optional[float] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)



class ResumeOptimizeIn(BaseModel):
    """Request to generate an AI-optimized job-specific resume."""

    master_sections: Dict[str, Any] = Field(default_factory=dict)
    job_id: Optional[int] = None
    job_title: str = Field(min_length=1, max_length=512)
    job_description: str = Field(min_length=1, max_length=25000)
    company_summary: Optional[str] = Field(default=None, max_length=5000)
    profile: Dict[str, Any] = Field(default_factory=dict)
    hosted_consent: bool = False


class ResumeOptimizeOut(BaseModel):
    """AI-optimized resume output."""

    optimized_sections: Dict[str, Any] = Field(default_factory=dict)
    revision_notes: str = ""
    matched_skills: List[str] = Field(default_factory=list)
    missing_skills: List[str] = Field(default_factory=list)
    provider: str = "ollama"
    model: Optional[str] = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_seconds: float = 0.0


class CoverLetterGenerateIn(BaseModel):
    """Request to draft a cover letter."""

    job_title: str = Field(min_length=1, max_length=512)
    job_description: str = Field(min_length=1, max_length=25000)
    company_summary: Optional[str] = Field(default=None, max_length=5000)
    profile: Dict[str, Any] = Field(default_factory=dict)
    hosted_consent: bool = False


class ScreeningAnswersGenerateIn(BaseModel):
    """Request to draft screening-question answers."""

    job_title: str = Field(min_length=1, max_length=512)
    job_description: str = Field(min_length=1, max_length=25000)
    profile: Dict[str, Any] = Field(default_factory=dict)
    questions: List[str] = Field(default_factory=list, max_length=25)
    hosted_consent: bool = False


class JobSearchHistoryRead(BaseModel):
    id: int
    user_id: int
    query: str
    filters_json: Optional[str] = None
    result_count: int = 0
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)



# Audit log (referenced by admin endpoints)
class SubscriptionCreate(BaseModel):
    plan: str = "freelance"
    status: str = "active"
    current_period_end: Optional[str] = None


class SubscriptionUpdate(BaseModel):
    plan: Optional[str] = None
    status: Optional[str] = None
    current_period_end: Optional[str] = None


class UserIntegrationCreate(BaseModel):
    access_token: Optional[str] = None
    refresh_token: Optional[str] = None
    expires_at: Optional[date] = None
    is_active: bool = True


class NotificationPreferenceCreate(BaseModel):
    channel: str
    is_enabled: bool = True
    frequency: str = "immediate"


class NotificationPreferenceUpdate(BaseModel):
    is_enabled: Optional[bool] = None
    frequency: Optional[str] = None


class JobSearchHistoryCreate(BaseModel):
    query: str
    filters_json: Optional[str] = None
    result_count: int = 0


class SavedSearchCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    query: str = Field(default="", max_length=512)
    filters_json: Optional[str] = Field(default="{}", max_length=10000)
    is_alert_enabled: bool = False


class SavedSearchUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    query: Optional[str] = Field(default=None, max_length=512)
    filters_json: Optional[str] = Field(default=None, max_length=10000)
    is_alert_enabled: Optional[bool] = None


class SavedSearchRead(BaseModel):
    id: int
    user_id: int
    name: str
    query: str
    filters_json: Optional[str] = None
    is_alert_enabled: bool = False
    is_deleted: bool = False
    created_at: datetime
    updated_at: datetime
    deleted_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class AuditLogRead(BaseModel):
    id: int
    user_id: Optional[int] = None
    action: str
    entity_type: str
    entity_id: int
    ip_address: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)



