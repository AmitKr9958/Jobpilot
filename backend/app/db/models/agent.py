"""JobPilot 4.0 — Autonomous Application Agent tables.

All tables are additive and namespaced with ``agent_`` so the existing product
(profile, résumé, AI providers, applications) keeps working unchanged.

Design notes
------------
* The local database is the **authoritative execution record**; Google Sheets is
  only an external queue/reporting surface. A ``AgentJob`` row mirrors a sheet row
  through a stable ``external_job_id`` and a per-user ``dedupe_key``.
* ``AgentKnowledgeFact`` carries provenance for every fact. Only VERIFIED or
  USER_APPROVED facts may be used for consequential answers.
* ``AgentAttempt`` is append-only: every open/analyze/fill/submit/confirm action is
  recorded for audit. Rows are never deleted.
* ``AgentWorkerRun`` is the heartbeat/lease record that prevents two workers from
  processing the same queue.
"""

from __future__ import annotations

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)

from ..base import Base


class AgentSettings(Base):
    """Per-user autonomous-agent configuration (one row per user)."""

    __tablename__ = "agent_settings"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)

    # Google Sheets queue
    sheets_enabled = Column(Boolean, nullable=False, default=False)
    sheets_spreadsheet_id = Column(String(256), nullable=True)
    sheets_tab = Column(String(128), nullable=False, default="Sheet1")
    sheets_sync_cursor = Column(String(64), nullable=True)  # last processed sheet row key
    sheets_last_sync_at = Column(DateTime(timezone=True), nullable=True)
    sheets_last_error = Column(String(1000), nullable=True)

    # Execution policy
    # Safety default: nothing is submitted without an explicit opt-in. The 4.0
    # model shipped with default=True, which contradicted the product promise
    # ("Nothing is submitted automatically") and the worker's authorized=True
    # submit path. Verified in the 2026-12-18 validation run; see
    # docs/VALIDATION_REPORT_2026-12-18.md.
    auto_submit = Column(Boolean, nullable=False, default=False)
    # Proof that auto_submit was turned on *by a deliberate user action*, not by
    # restoring a pre-4.0.1 backup. A row with auto_submit=true and NULL here is
    # legacy/restored state and must fail closed. See the 5.0 safety guard.
    auto_submit_confirmed_at = Column(DateTime(timezone=True), nullable=True)
    paused = Column(Boolean, nullable=False, default=False)
    emergency_stop = Column(Boolean, nullable=False, default=False)
    pause_reason = Column(String(500), nullable=True)
    max_attempts = Column(Integer, nullable=False, default=3)
    daily_submission_limit = Column(Integer, nullable=False, default=25)
    headless = Column(Boolean, nullable=False, default=True)
    browser_timeout_seconds = Column(Integer, nullable=False, default=120)
    ai_model = Column(String(128), nullable=True)  # e.g. qwen3.5:2b
    ai_provider_config_id = Column(Integer, nullable=True)  # per-user AI provider (nullable = default)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), server_onupdate=func.now())


class AgentJob(Base):
    """A job-application queue entry (mirrors one Google Sheets row)."""

    __tablename__ = "agent_jobs"
    __table_args__ = (
        UniqueConstraint("user_id", "dedupe_key", name="uq_agent_job_user_dedupe"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)

    source = Column(String(32), nullable=False, default="google_sheets")  # google_sheets | manual | api
    external_job_id = Column(String(256), nullable=True)  # "Job_ID" column when present
    sheet_row_key = Column(String(256), nullable=True)  # stable row identity used for idempotent writes
    dedupe_key = Column(String(512), nullable=False, index=True)  # canonical url hash / external id

    company = Column(String(512), nullable=True)
    title = Column(String(512), nullable=True)
    url = Column(String(2048), nullable=False)
    location = Column(String(512), nullable=True)
    description = Column(Text, nullable=True)
    employment_type = Column(String(128), nullable=True)
    salary_range = Column(String(256), nullable=True)
    priority = Column(Integer, nullable=False, default=3)  # 1 = highest

    status = Column(String(32), nullable=False, default="pending", index=True)
    # pending | processing | awaiting_input | ready_to_submit | submitted |
    # unconfirmed | failed | skipped | duplicate | blocked
    match_score = Column(Float, nullable=True)
    match_reason = Column(Text, nullable=True)
    resume_version_id = Column(Integer, ForeignKey("resume_versions.id", ondelete="SET NULL"), nullable=True)

    application_reference = Column(String(512), nullable=True)
    attempts = Column(Integer, nullable=False, default=0)
    next_attempt_at = Column(DateTime(timezone=True), nullable=True)
    last_error = Column(Text, nullable=True)
    raw_payload_json = Column(Text, nullable=True)

    last_processed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), server_onupdate=func.now())


class AgentApplication(Base):
    """One application execution record per queued job (1:1 with AgentJob)."""

    __tablename__ = "agent_applications"
    __table_args__ = (
        UniqueConstraint("agent_job_id", name="uq_agent_application_job"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    agent_job_id = Column(Integer, ForeignKey("agent_jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    application_id = Column(Integer, ForeignKey("applications.id", ondelete="SET NULL"), nullable=True)

    status = Column(String(32), nullable=False, default="queued", index=True)
    # queued | analyzing | filling | awaiting_input | ready_to_submit |
    # submitting | submitted | unconfirmed | failed | blocked | skipped
    ats_platform = Column(String(64), nullable=True)
    ats_confidence = Column(Float, nullable=True)
    current_url = Column(String(2048), nullable=True)
    form_snapshot_json = Column(Text, nullable=True)
    validation_json = Column(Text, nullable=True)
    confirmation_reference = Column(String(512), nullable=True)
    confirmation_text = Column(Text, nullable=True)
    evidence_path = Column(String(1024), nullable=True)
    submitted_at = Column(DateTime(timezone=True), nullable=True)
    error_details = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), server_onupdate=func.now())


class AgentAttempt(Base):
    """Append-only audit of every agent action (never deleted)."""

    __tablename__ = "agent_attempts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    application_id = Column(Integer, ForeignKey("agent_applications.id", ondelete="CASCADE"), nullable=True, index=True)
    attempt_no = Column(Integer, nullable=False, default=1)
    action = Column(String(32), nullable=False)  # open | analyze | fill | submit | confirm | recover
    result = Column(String(32), nullable=False, default="ok")  # ok | failed | blocked | skipped
    error = Column(Text, nullable=True)
    evidence_json = Column(Text, nullable=True)
    started_at = Column(DateTime(timezone=True), server_default=func.now())
    finished_at = Column(DateTime(timezone=True), nullable=True)


class AgentQuestion(Base):
    """A form question discovered on an application page."""

    __tablename__ = "agent_questions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    application_id = Column(Integer, ForeignKey("agent_applications.id", ondelete="CASCADE"), nullable=False, index=True)
    field_selector = Column(String(1024), nullable=True)
    label = Column(String(1024), nullable=True)
    question_text = Column(Text, nullable=True)
    field_type = Column(String(32), nullable=False, default="text")  # text | textarea | select | radio | checkbox | file | date | number
    options_json = Column(Text, nullable=True)
    required = Column(Boolean, nullable=False, default=False)
    max_length = Column(Integer, nullable=True)
    category = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class AgentAnswer(Base):
    """Generated / approved answer for one question."""

    __tablename__ = "agent_answers"
    __table_args__ = (UniqueConstraint("question_id", name="uq_agent_answer_question"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    question_id = Column(Integer, ForeignKey("agent_questions.id", ondelete="CASCADE"), nullable=False, index=True)
    answer_text = Column(Text, nullable=True)
    source_fact_ids_json = Column(Text, nullable=True)
    status = Column(String(32), nullable=False, default="needs_user_input")
    # approved | needs_user_input | rejected | conflicting
    generated_by = Column(String(32), nullable=False, default="deterministic")  # deterministic | ollama | user
    model = Column(String(128), nullable=True)
    confidence = Column(Float, nullable=True)
    approved_by_user = Column(Boolean, nullable=False, default=False)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), server_onupdate=func.now())


class AgentMissingInfo(Base):
    """Inbox of questions the agent could not answer from approved facts."""

    __tablename__ = "agent_missing_info"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    application_id = Column(Integer, ForeignKey("agent_applications.id", ondelete="CASCADE"), nullable=True, index=True)
    question_id = Column(Integer, ForeignKey("agent_questions.id", ondelete="CASCADE"), nullable=True)
    question_text = Column(Text, nullable=True)
    reason = Column(String(512), nullable=True)
    resolved = Column(Boolean, nullable=False, default=False, index=True)
    resolution_answer = Column(Text, nullable=True)
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class AgentKnowledgeFact(Base):
    """One provenance-tracked professional fact."""

    __tablename__ = "agent_knowledge_facts"
    __table_args__ = (
        UniqueConstraint("user_id", "category", "key", name="uq_agent_fact_user_category_key"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    category = Column(String(64), nullable=False, index=True)
    key = Column(String(128), nullable=False)
    value_json = Column(Text, nullable=True)  # JSON (string/number/list/object)
    display_value = Column(Text, nullable=True)  # human-readable rendering for answers

    status = Column(String(32), nullable=False, default="NEEDS_USER_INPUT", index=True)
    # VERIFIED | USER_APPROVED | INFERRED | NEEDS_USER_INPUT |
    # CONFLICTING_INFORMATION | EXPIRED
    confidence = Column(Float, nullable=True)
    source_document = Column(String(512), nullable=True)
    source_excerpt = Column(Text, nullable=True)
    provenance_json = Column(Text, nullable=True)  # {"resume_id":..., "section":..., "extracted_at":...}
    verified_at = Column(DateTime(timezone=True), nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), server_onupdate=func.now())


class AgentSession(Base):
    """Browser session state for crash recovery (no cookies/tokens stored)."""

    __tablename__ = "agent_sessions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    application_id = Column(Integer, ForeignKey("agent_applications.id", ondelete="CASCADE"), nullable=True, index=True)
    session_token = Column(String(128), nullable=False, unique=True)
    state = Column(String(32), nullable=False, default="open")  # open | closed | crashed
    last_url = Column(String(2048), nullable=True)
    step_index = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), server_onupdate=func.now())


class AgentWorkerRun(Base):
    """Worker heartbeat/lease — at most one active run per user."""

    __tablename__ = "agent_worker_runs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    worker_id = Column(String(128), nullable=False)
    pid = Column(Integer, nullable=True)
    hostname = Column(String(128), nullable=True)
    status = Column(String(32), nullable=False, default="running")  # running | paused | stopped | crashed
    heartbeat_at = Column(DateTime(timezone=True), server_default=func.now())
    started_at = Column(DateTime(timezone=True), server_default=func.now())
    stopped_at = Column(DateTime(timezone=True), nullable=True)
    last_job_id = Column(Integer, nullable=True)
    config_json = Column(Text, nullable=True)


class AgentActivity(Base):
    """Human-readable activity stream for the dashboard."""

    __tablename__ = "agent_activity"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    agent_job_id = Column(Integer, nullable=True, index=True)
    application_id = Column(Integer, nullable=True, index=True)
    level = Column(String(16), nullable=False, default="info")  # info | warn | error
    event = Column(String(64), nullable=False)
    message = Column(Text, nullable=True)
    detail_json = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)


class AgentAtsProfile(Base):
    """Per-platform adapter configuration and verification status."""

    __tablename__ = "agent_ats_profiles"
    __table_args__ = (UniqueConstraint("platform", name="uq_agent_ats_platform"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    platform = Column(String(64), nullable=False)
    display_name = Column(String(128), nullable=True)
    url_patterns_json = Column(Text, nullable=True)
    selector_hints_json = Column(Text, nullable=True)
    verified = Column(Boolean, nullable=False, default=False)
    verified_at = Column(DateTime(timezone=True), nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), server_onupdate=func.now())


class AgentAssistedItem(Base):
    """Human-assisted application queue item (Phase 5 workflow).

    Portal-blocked applications are tracked separately from the fully autonomous
    queue: a human completes CAPTCHA/DataDome/login, then the assistant re-checks
    the page, previews verified answers and submits only when every gate passes.
    """

    __tablename__ = "agent_assisted_items"
    __table_args__ = (
        UniqueConstraint("user_id", "idempotency_key", name="uq_assisted_user_idem"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    external_id = Column(String(128), nullable=True, index=True)
    company = Column(String(512), nullable=True)
    title = Column(String(512), nullable=True)
    url = Column(String(2048), nullable=False)
    portal_type = Column(String(64), nullable=False, default="generic")
    match_score = Column(Float, nullable=True)
    status = Column(String(40), nullable=False, default="blocked", index=True)
    # blocked | paused_human | ready | prepared | awaiting_input | submitting |
    # submitted | verified | uncertain | manual_followup | failed | skipped
    required_action = Column(String(255), nullable=True)
    blocked_reason_code = Column(String(64), nullable=True)  # captcha | datadome | login | unknown_fact | missing_info
    prepared_answers_json = Column(Text, nullable=True)
    missing_information_json = Column(Text, nullable=True)
    browser_session_id = Column(String(128), nullable=True)
    verification_status = Column(String(32), nullable=False, default="unverified")
    # unverified | submitted_unverified | verified | uncertain | manual_followup
    application_reference = Column(String(512), nullable=True)
    submitted_at = Column(DateTime(timezone=True), nullable=True)
    verified_at = Column(DateTime(timezone=True), nullable=True)
    evidence_path = Column(String(1024), nullable=True)
    evidence_sha256 = Column(String(64), nullable=True)
    idempotency_key = Column(String(256), nullable=False)
    manual_followup = Column(Boolean, nullable=False, default=False)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), server_onupdate=func.now())


class AgentSubmissionRegistry(Base):
    """Idempotent record of submission attempts and independent verification.

    One row per attempt key. A submission only counts when this row reaches
    ``verified``; ``uncertain`` rows block automatic retries forever.
    """

    __tablename__ = "agent_submission_registry"
    __table_args__ = (
        UniqueConstraint("user_id", "idempotency_key", name="uq_registry_user_idem"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    assisted_item_id = Column(Integer, ForeignKey("agent_assisted_items.id", ondelete="SET NULL"), nullable=True, index=True)
    idempotency_key = Column(String(256), nullable=False, index=True)
    portal_type = Column(String(64), nullable=True)
    company = Column(String(512), nullable=True)
    title = Column(String(512), nullable=True)
    status = Column(String(32), nullable=False, default="attempted", index=True)
    # attempted | submitted | verified | uncertain | blocked | manual_followup
    application_reference = Column(String(512), nullable=True)
    evidence_path = Column(String(1024), nullable=True)
    evidence_sha256 = Column(String(64), nullable=True)
    notes = Column(Text, nullable=True)
    attempted_at = Column(DateTime(timezone=True), server_default=func.now())
    submitted_at = Column(DateTime(timezone=True), nullable=True)
    verified_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), server_onupdate=func.now())
