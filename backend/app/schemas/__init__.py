"""Re-export of every schema used across the API."""

from .base import BaseResponse, Paginated, ErrorDetail, AuditEntry
from .application import ApplicationCreate, ApplicationDocumentRead, ApplicationEventCreate, ApplicationEventRead, ApplicationRead, ApplicationUpdate
from .company import CompanyCreate, CompanyRead, CompanyUpdate
from .cover_letters import CoverLetterCreate, CoverLetterRead, CoverLetterUpdate
from .job import (
    JobBulkCreate, JobBulkCreateOut, JobBulkFailure, JobCreate, JobDeleted, JobDiscoverIn, JobDiscoverOut, JobList,
    JobMatchBatchIn, JobMatchBatchOut, JobMatchRead, JobRead, JobSearch, JobUpdate, MatchResult, RecentlyViewedJobRead, RecommendedJob, JobDuplicate,
)
from .others import (
    AIUsageRead, AuditLogRead, AutomationTaskCreate, AutomationTaskRead,
    AutomationLogRead, InterviewRecordCreate,
    InterviewRecordRead, InterviewRecordUpdate, JobSearchHistoryCreate, JobSearchHistoryRead, NotificationPreferenceCreate,
    NotificationPreferenceRead, NotificationPreferenceUpdate, NotificationRead,
    SavedSearchCreate, SavedSearchRead, SavedSearchUpdate,
    ScreeningAnswerCreate, ScreeningAnswerRead, ScreeningQuestionRead,
    ResumeOptimizeIn, ResumeOptimizeOut, CoverLetterGenerateIn, ScreeningAnswersGenerateIn,
    SubscriptionCreate, SubscriptionRead, SubscriptionUpdate, UserIntegrationCreate,
    UserIntegrationPublic, UserIntegrationRead,
)
from .preferences import PreferencesRead, PreferencesUpdate
from .profile import UserProfileCreate, UserProfileRead, UserProfileUpdate
from .resumes import ResumeCreate, ResumeRead, ResumeUpdate, ResumeVersionCreate, ResumeVersionRead
from .skills import CertificationCreate, CertificationRead, SkillCreate, SkillRead, SkillUpdate
from .user import (
    ChangePasswordRequest, ForgotPasswordRequest, ResetPasswordRequest,
    Token, TokenPayload, UserCreate, UserPublic, UserRead, UserUpdate, VerifyEmailConfirmRequest,
)
from .work_experience import EducationCreate, EducationRead, WorkExperienceCreate, WorkExperienceRead, WorkExperienceUpdate
from .analytics import DashboardStatsRead, TrendTrendRead, StatusDistributionRead, MatchScoreDistributionRead, CompanyDistributionRead
from .scheduled_jobs import ScheduledJobCreate, ScheduledJobRead, ScheduledJobRunRead
from .saved_jobs import SavedJobCreate, SavedJobRead

__all__ = [
    # base / errors
    "BaseResponse", "Paginated", "ErrorDetail", "AuditEntry",
    # auth & users
    "UserCreate", "UserRead", "UserUpdate", "UserPublic", "Token", "TokenPayload",
    # profile
    "UserProfileCreate", "UserProfileRead", "UserProfileUpdate",
    # preferences
    "PreferencesRead", "PreferencesUpdate",
    # jobs
    "JobCreate", "JobUpdate", "JobRead", "JobList", "JobDeleted",
    "JobDiscoverIn", "JobDiscoverOut", "JobMatchBatchIn", "JobMatchBatchOut", "JobMatchRead", "MatchResult",
    "RecommendedJob", "JobDuplicate",
    "JobBulkCreate", "JobSearch",
    # saved jobs
    "SavedJobCreate", "SavedJobRead",
    # scheduled jobs
    "ScheduledJobRead", "ScheduledJobCreate",
    # applications
    "ApplicationRead", "ApplicationCreate", "ApplicationUpdate",
    "ApplicationEventRead", "ApplicationDocumentRead",
    # resumes
    "ResumeRead", "ResumeCreate", "ResumeUpdate", "ResumeVersionRead",
    # cover letters
    "CoverLetterRead", "CoverLetterCreate", "CoverLetterUpdate",
    # companies
    "CompanyRead", "CompanyCreate", "CompanyUpdate",
    # screening
    "ScreeningQuestionRead", "ScreeningAnswerCreate", "ScreeningAnswerRead",
    # interview
    "InterviewRecordCreate", "InterviewRecordRead", "InterviewRecordUpdate",
    # automation
    "AutomationTaskCreate", "AutomationTaskRead", "AutomationLogRead",
    # notifications
    "NotificationRead", "NotificationPreferenceRead", "NotificationPreferenceUpdate",
    # subscriptions
    "SubscriptionRead", "SubscriptionCreate", "SubscriptionUpdate",
    # integrations
    "UserIntegrationRead", "UserIntegrationPublic", "UserIntegrationCreate",
    # skills
    "SkillCreate", "SkillRead", "SkillUpdate",
    "CertificationCreate", "CertificationRead",
    # work/education
    "WorkExperienceCreate", "WorkExperienceRead", "WorkExperienceUpdate",
    "EducationCreate", "EducationRead",
    # ai usage
    "AIUsageRead",
    # search history
    "JobSearchHistoryRead",
    # audit
    "AuditLogRead",
]

# JobPilot 4.0 — autonomous agent schemas
from .agent import (  # noqa: E402,F401
    AgentJobCreate,
    AgentRunOnceOut,
    AgentSettingsUpdate,
    FactIn,
    FactUpdate,
    MissingInfoResolveIn,
    SheetsOAuthCallbackIn,
    SheetsSpreadsheetIn,
    WorkerActionOut,
)

# Phase 5 - human-assisted application execution
from .assisted import (  # noqa: E402,F401
    AssistedActionOut,
    AssistedFollowupIn,
    AssistedImportIn,
    AssistedImportRow,
    AssistedPauseIn,
    AssistedSeedFixturesIn,
    AssistedTrackerImportIn,
)
