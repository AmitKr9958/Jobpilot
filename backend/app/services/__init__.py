"""Service package.

Modules are the source of truth.  The compatibility re-exports below are kept
because the existing routers call ``services.<function>``; removing them caused
runtime AttributeErrors that unit tests did not catch.
"""

from . import ai
from . import ai_providers
from . import job
from . import job_dedupe
from . import job_sources
from . import match
from . import resume
from . import resume_compare
from . import system_services
from . import user
from . import work_experience

from .job import get_by_id as job_get_by_id
from .resume import (
    company_get_by_name,
    company_list,
    company_upsert,
    cover_letter_get_by_user_and_job,
    cover_letter_upsert,
    resume_create,
    resume_generate_version,
    resume_list_by_user,
)
from .system_services import (
    application_create,
    application_create_event,
    application_get_by_id,
    application_get_by_job,
    application_list_by_user,
    application_mark_submitted,
    application_update,
    audit_create,
    automation_log_add,
    automation_task_create,
    integration_get_by_user_and_platform,
    integration_get_decrypted,
    integration_list_by_user,
    integration_revoke,
    integration_upsert,
    interview_create,
    interview_get_by_id,
    interview_list_by_user,
    interview_update,
    notification_list,
    notification_mark_read,
    notification_preference_upsert,
    screening_a_add,
    screening_q_get_by_job,
    search_history_add,
    subscription_get_by_user,
    subscription_upsert,
)
from .work_experience import (
    cert_get_by_user,
    cert_upsert,
    education_get_by_user,
    education_upsert,
    skill_get_by_user,
    skill_upsert,
    work_get_by_user,
    work_upsert,
)

__all__ = [
    "ai",
    "ai_providers",
    "job",
    "job_sources",
    "match",
    "resume",
    "system_services",
    "user",
    "work_experience",
    "job_get_by_id",
    "application_create",
    "application_create_event",
    "application_get_by_id",
    "application_get_by_job",
    "application_list_by_user",
    "application_mark_submitted",
    "application_update",
    "audit_create",
    "automation_log_add",
    "automation_task_create",
    "company_get_by_name",
    "company_list",
    "company_upsert",
    "cover_letter_get_by_user_and_job",
    "cover_letter_upsert",
    "integration_get_by_user_and_platform",
    "integration_get_decrypted",
    "integration_list_by_user",
    "integration_revoke",
    "integration_upsert",
    "interview_create",
    "interview_get_by_id",
    "interview_list_by_user",
    "interview_update",
    "notification_list",
    "notification_mark_read",
    "notification_preference_upsert",
    "resume_create",
    "resume_generate_version",
    "resume_list_by_user",
    "screening_a_add",
    "screening_q_get_by_job",
    "search_history_add",
    "subscription_get_by_user",
    "subscription_upsert",
    "skill_get_by_user",
    "skill_upsert",
    "education_get_by_user",
    "education_upsert",
    "work_get_by_user",
    "work_upsert",
    "cert_get_by_user",
    "cert_upsert",
]

from . import ai_config

