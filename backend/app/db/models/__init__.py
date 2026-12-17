"""All 33 ORM models for the JobPilot Pro database."""

from .audit_logs import AuditLog
from .applications import Application
from .application_documents import ApplicationDocument
from .application_events import ApplicationEvent
from .automation_logs import AutomationLog
from .automation_tasks import AutomationTask
from .candidate_preferences import CandidatePreferences
from .companies import Company
from .company_career_pages import CompanyCareerPage
from .certifications import Certification
from .cover_letters import CoverLetter
from .education import Education
from .interview_preparation import InterviewPreparation
from .interview_records import InterviewRecord
from .jobs import Job
from .saved_jobs import SavedJob
from .job_match_scores import JobMatchScore
from .job_sources import JobSource
from .job_search_history import JobSearchHistory
from .notifications import Notification
from .notification_preferences import NotificationPreference
from .resumes import Resume
from .resume_sections import ResumeSection
from .resume_versions import ResumeVersion
from .recently_viewed_jobs import RecentlyViewedJob
from .revoked_tokens import RevokedToken
from .saved_searches import SavedSearch
from .scheduled_jobs import ScheduledJob
from .scheduled_job_runs import ScheduledJobRun
from .screening_answers import ScreeningAnswer
from .screening_questions import ScreeningQuestion
from .skills import Skill
from .subscriptions import Subscription
from .user_integrations import UserIntegration
from .user_profiles import UserProfile
from .users import User
from .work_experience import WorkExperience
from .ai_usage_logs import AIUsageLog

__all__ = [
    "AuditLog", "Application", "ApplicationDocument", "ApplicationEvent",
    "AutomationLog", "AutomationTask", "CandidatePreferences", "Company",
    "CompanyCareerPage", "CoverLetter", "Education", "InterviewPreparation",
    "InterviewRecord", "Job", "JobMatchScore", "SavedJob", "JobSource", "JobSearchHistory",
    "Notification", "NotificationPreference", "RecentlyViewedJob", "Resume", "ResumeSection",
    "ResumeVersion", "RevokedToken", "SavedSearch", "ScheduledJob", "ScheduledJobRun",
    "ScreeningAnswer", "ScreeningQuestion", "Skill",
    "Subscription", "UserIntegration", "UserProfile", "User",
    "WorkExperience", "AIUsageLog", "AIProviderConfig", "AIRoutingRule",
]

from .ai_provider_configs import AIProviderConfig, AIRoutingRule



# JobPilot 4.0 — autonomous application agent
from .agent import (
    AgentActivity,
    AgentAnswer,
    AgentApplication,
    AgentAttempt,
    AgentAtsProfile,
    AgentJob,
    AgentKnowledgeFact,
    AgentMissingInfo,
    AgentQuestion,
    AgentSession,
    AgentSettings,
    AgentSubmissionRegistry,
    AgentWorkerRun,
    AgentAssistedItem,
)
