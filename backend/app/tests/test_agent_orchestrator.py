"""Orchestrator tests for the JobPilot 4.0 autonomous agent.

These tests exercise the queue, eligibility, validation policy and the worker
state machine with a **fake browser** and the real database. They deliberately do
not require Chrome, the browser service, Google Sheets or Ollama, so they run in
CI and prove the orchestration independently of those integrations.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import pytest

from backend.app.services.agent import eligibility, queue, submission, worker
from backend.app.services.agent import screening as screening_module
from backend.app.services.agent.contracts import (
    ANSWER_APPROVED,
    ANSWER_NEEDS_INPUT,
    BrowserField,
    FillResult,
    PageAnalysis,
    ScreenedAnswer,
    SubmissionResult,
)


# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------
class FakeBrowser:
    """Implements BrowserClientProtocol without a real browser."""

    def __init__(
        self,
        *,
        page: Optional[PageAnalysis] = None,
        fill_page: Optional[PageAnalysis] = None,
        submission: Optional[SubmissionResult] = None,
        unavailable: bool = False,
    ) -> None:
        self.page = page or PageAnalysis(url="https://example.test/apply", submit_selectors=["#submit"])
        self.fill_page = fill_page or self.page
        self.submission = submission or SubmissionResult(
            submitted=True,
            confirmation_detected=True,
            confirmation_text="Thank you for applying. your application reference APP-2026-0001",
            reference="APP-2026-0001",
            final_url="https://example.test/thank-you",
            evidence_path="tmp/agent-evidence/fake.json",
        )
        self.unavailable = unavailable
        self.calls: List[str] = []
        self.filled_values: List[Dict[str, str]] = []
        self.uploads: List[Dict[str, str]] = []
        self.submit_authorized: Optional[bool] = None
        self.session_seq = 0

    def health(self) -> Dict[str, Any]:
        return {"healthy": not self.unavailable}

    def open_session(self, url: str) -> Dict[str, Any]:
        self.calls.append("open")
        if self.unavailable:
            from backend.app.services.agent.browser_client import BrowserUnavailable

            raise BrowserUnavailable("browser down")
        self.session_seq += 1
        return {"session_id": f"fake-{self.session_seq}", "page": self.page}

    def analyze(self, session_id: str) -> PageAnalysis:
        return self.page

    def fill(self, session_id: str, *, values, uploads=None) -> FillResult:
        self.calls.append("fill")
        self.filled_values = list(values)
        self.uploads = list(uploads or [])
        return FillResult(ok=True, filled=len(values), page=self.fill_page)

    def click(self, session_id: str, *, selector=None, text=None) -> Dict[str, Any]:
        self.calls.append(f"click:{text or selector}")
        return {"ok": True, "clicked": text or selector, "page": self.fill_page}

    def submit(self, session_id: str, *, authorized: bool = False) -> SubmissionResult:
        self.calls.append("submit")
        self.submit_authorized = authorized
        return self.submission

    def screenshot(self, session_id: str) -> Optional[str]:
        return "tmp/agent-evidence/shot.png"

    def close(self, session_id: str) -> None:
        self.calls.append("close")


def _auth(client, email: str) -> Dict[str, str]:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPass123",
            "full_name": "Agent Test User",
        },
    )
    if resp.status_code == 409:
        resp = client.post(
            "/api/v1/auth/login",
            data={"username": email, "password": "StrongPass123"},
        )
    assert resp.status_code in {200, 201}, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _seed_profile(db) -> int:
    """Create a user + profile/preferences directly, returning the user id."""
    from backend.app import models

    session = db()
    try:
        user = models.User(email="worker350@example.com", password_hash="x")
        session.add(user)
        session.flush()
        session.add(
            models.UserProfile(
                user_id=user.id,
                full_name="Priya Nair",
                email="priya@example.com",
                phone="+91 90000 11111",
                location="Noida, India",
                headline="Senior Power BI Developer",
                total_experience_years=10,
            )
        )
        session.add(
            models.CandidatePreferences(
                user_id=user.id,
                preferred_locations="Noida, Remote",
                target_designations="Senior Power BI Developer, BI Lead",
                remote_allowed=True,
                auto_apply=False,
                approval_required=True,
            )
        )
        session.add(models.Skill(user_id=user.id, name="Power BI", proficiency=5))
        session.add(models.Skill(user_id=user.id, name="DAX", proficiency=5))
        session.commit()
        return user.id
    finally:
        session.close()


def _add_job(db, user_id: int, *, url="https://example.test/jobs/1", title="Senior Power BI Developer", location="Noida, India"):
    from backend.app import models

    session = db()
    try:
        job = models.AgentJob(
            user_id=user_id,
            dedupe_key=queue.dedupe_key_for(url),
            url=url,
            company="Contoso Analytics",
            title=title,
            location=location,
            description="Power BI, DAX, SQL. 8-12 years experience.",
            status="pending",
            priority=1,
        )
        session.add(job)
        session.commit()
        session.refresh(job)
        return job.id
    finally:
        session.close()


@pytest.fixture()
def fake_screening(monkeypatch):
    """Replace the screening engine with a deterministic identity-aware fake."""

    def fake_draft(db, user_id, question_text, *, facts, options=None, field_type="text", max_length=None, ai_call=None, prefer_ai=True):
        lowered = (question_text or "").lower()
        for needle, key in (
            ("name", "personal.full_name"),
            ("email", "contact.email"),
            ("phone", "contact.phone"),
            ("location", "personal.location"),
        ):
            if needle in lowered and facts.get(key):
                return ScreenedAnswer(
                    question_text=question_text,
                    category="personal_details",
                    answer_text=facts[key],
                    status=ANSWER_APPROVED,
                    source_fact_keys=[key],
                    generated_by="deterministic",
                )
        if "salary" in lowered:
            return ScreenedAnswer(
                question_text=question_text,
                category="salary",
                answer_text=None,
                status=ANSWER_NEEDS_INPUT,
                blocked_reason="Expected salary is not approved in the knowledge base",
            )
        return ScreenedAnswer(
            question_text=question_text,
            category="other",
            answer_text=None,
            status=ANSWER_NEEDS_INPUT,
            blocked_reason="No approved fact",
        )

    monkeypatch.setattr(screening_module, "draft_answer", fake_draft)
    monkeypatch.setattr(
        screening_module,
        "classify_question",
        lambda text, label="": "salary" if "salary" in (text or "").lower() else "personal_details",
    )
    return fake_draft


def _page_with(fields: List[BrowserField], *, submit=True, captcha=False, login=False) -> PageAnalysis:
    return PageAnalysis(
        url="https://example.test/jobs/1/apply",
        ats_platform="generic",
        ats_confidence=0.5,
        fields=fields,
        submit_selectors=["#submit"] if submit else [],
        upload_selectors=[],
        captcha_detected=captcha,
        login_required=login,
    )


def _standard_fields() -> List[BrowserField]:
    return [
        BrowserField(selector="#name", label="Full name", field_type="text", required=True),
        BrowserField(selector="#email", label="Email address", field_type="email", required=True),
        BrowserField(selector="#phone", label="Phone", field_type="tel", required=False),
        BrowserField(selector="#submit", label="Submit application", field_type="submit", required=False),
    ]


# ---------------------------------------------------------------------------
# Queue
# ---------------------------------------------------------------------------
def test_canonical_url_and_dedupe_key():
    assert queue.canonical_url("https://Example.com/jobs/1/?utm_source=x#frag") == "https://example.com/jobs/1"
    assert queue.dedupe_key_for("https://example.com/jobs/1") == queue.dedupe_key_for(
        "https://example.com/jobs/1/?utm_source=spam"
    )
    assert queue.dedupe_key_for("https://x.test/a", "JOB-7").startswith("ext:")


def test_manual_job_is_idempotent(client, test_db):
    user_id = _seed_profile(test_db)
    session = test_db()
    try:
        first = queue.add_manual_job(session, user_id, {"url": "https://example.test/jobs/9", "title": "BI Lead"})
        second = queue.add_manual_job(session, user_id, {"url": "https://example.test/jobs/9/?utm_source=a", "title": "BI Lead"})
        assert first.id == second.id
        session.commit()
        assert session.query(type(first)).filter_by(user_id=user_id).count() == 1
    finally:
        session.close()


def test_claim_next_job_is_exclusive(client, test_db):
    user_id = _seed_profile(test_db)
    job_id = _add_job(test_db, user_id)
    session = test_db()
    try:
        first = queue.claim_next_job(session, user_id)
        second = queue.claim_next_job(session, user_id)
        assert first is not None and first.id == job_id
        assert second is None, "a claimed job must not be claimable twice"
        session.commit()
    finally:
        session.close()


# ---------------------------------------------------------------------------
# Eligibility
# ---------------------------------------------------------------------------
def test_eligibility_scores_target_role(client, test_db):
    from backend.app import models

    user_id = _seed_profile(test_db)
    job_id = _add_job(test_db, user_id)
    session = test_db()
    try:
        job = session.get(models.AgentJob, job_id)
        result = eligibility.evaluate(session, user_id, job)
        assert result["eligible"] is True, result
        assert result["score"] >= 60, result
        assert any("Noida" in reason or "location" in reason.lower() for reason in result["reasons"])
    finally:
        session.close()


def test_eligibility_blocks_out_of_scope_role(client, test_db):
    from backend.app import models

    user_id = _seed_profile(test_db)
    job_id = _add_job(test_db, user_id, url="https://example.test/jobs/2", title="Sous Chef", location="Pune, India")
    session = test_db()
    try:
        job = session.get(models.AgentJob, job_id)
        result = eligibility.evaluate(session, user_id, job)
        assert result["eligible"] is False
        assert result["blockers"]
    finally:
        session.close()


# ---------------------------------------------------------------------------
# Validation policy
# ---------------------------------------------------------------------------
def test_validation_blocks_captcha_and_login(client, test_db):
    from backend.app import models

    user_id = _seed_profile(test_db)
    session = test_db()
    try:
        job = models.AgentJob(
            user_id=user_id, dedupe_key="k1", url="https://example.test/j1", status="processing"
        )
        session.add(job)
        session.flush()
        application = models.AgentApplication(
            user_id=user_id, agent_job_id=job.id, status="filling"
        )
        session.add(application)
        session.flush()
        settings_row = queue.get_settings(session, user_id)
        page = _page_with([], captcha=True, login=True)
        outcome = submission.validate_application(
            session, user_id, job, application,
            page=page, questions=[], answers={}, settings_row=settings_row,
        )
        assert outcome.ok is False
        assert any("CAPTCHA" in blocker for blocker in outcome.blockers)
        assert any("Login" in blocker for blocker in outcome.blockers)
        session.rollback()
    finally:
        session.close()


def test_validation_blocks_unapproved_legal_declaration(client, test_db):
    from backend.app import models

    user_id = _seed_profile(test_db)
    session = test_db()
    try:
        job = models.AgentJob(user_id=user_id, dedupe_key="k2", url="https://example.test/j2", status="processing")
        session.add(job)
        session.flush()
        application = models.AgentApplication(user_id=user_id, agent_job_id=job.id, status="filling")
        session.add(application)
        session.flush()
        question = models.AgentQuestion(
            user_id=user_id, application_id=application.id, question_text="I certify the above is true",
            label="Declaration", field_type="checkbox", required=True, category="legal_declaration",
        )
        session.add(question)
        session.flush()
        answer = models.AgentAnswer(
            user_id=user_id, question_id=question.id, answer_text="yes", status="approved",
            generated_by="deterministic", approved_by_user=False,
        )
        session.add(answer)
        session.flush()
        settings_row = queue.get_settings(session, user_id)
        outcome = submission.validate_application(
            session, user_id, job, application,
            page=_page_with([], submit=True), questions=[question], answers={question.id: answer},
            settings_row=settings_row,
        )
        assert outcome.ok is False
        assert any("consequential" in blocker.lower() for blocker in outcome.blockers)
        assert any(
            "legal declaration" in item.lower()
            for item in outcome.consequential_unapproved
        )
        session.rollback()
    finally:
        session.close()


# ---------------------------------------------------------------------------
# Worker state machine
# ---------------------------------------------------------------------------
def test_worker_submits_once_and_records_confirmation(client, test_db, fake_screening, monkeypatch):
    from backend.app import models

    user_id = _seed_profile(test_db)
    job_id = _add_job(test_db, user_id)
    page = _page_with(_standard_fields())
    browser = FakeBrowser(page=page)

    # Use the profile fallback facts by making the knowledge engine unavailable.
    monkeypatch.setattr(
        "backend.app.services.agent.knowledge.approved_fact_map",
        lambda db, uid: {
            "personal.full_name": "Priya Nair",
            "contact.email": "priya@example.com",
            "contact.phone": "+91 90000 11111",
            "personal.location": "Noida, India",
        },
    )
    monkeypatch.setattr(
        "backend.app.services.agent.knowledge.facts_for_prompt", lambda *a, **k: ""
    )

    session = test_db()
    try:
        # This test exercises the autonomous submit path, so it must opt in
        # explicitly now that the safety default is auto_submit=False.
        settings_row = (
            session.query(models.AgentSettings).filter_by(user_id=user_id).first()
        )
        if settings_row is None:
            settings_row = models.AgentSettings(user_id=user_id)
            session.add(settings_row)
        settings_row.auto_submit = True
        settings_row.auto_submit_confirmed_at = datetime.now(timezone.utc)
        session.commit()
        result = worker.run_once(session, user_id, browser=browser)
        assert result["processed"] == 1, result
        job = session.get(models.AgentJob, job_id)
        assert job.status == "submitted", (job.status, job.last_error)
        application = session.query(models.AgentApplication).filter_by(agent_job_id=job_id).one()
        assert application.status == "submitted"
        assert application.confirmation_reference == "APP-2026-0001"
        assert browser.submit_authorized is True
        # exactly one submit call
        assert browser.calls.count("submit") == 1
        attempts = session.query(models.AgentAttempt).filter_by(application_id=application.id).all()
        actions = {attempt.action for attempt in attempts}
        assert {"open", "fill", "submit"} <= actions
        activities = session.query(models.AgentActivity).filter_by(user_id=user_id).all()
        assert any(activity.event == "submitted" for activity in activities)
    finally:
        session.close()


def test_worker_stops_before_submit_when_auto_submit_disabled(client, test_db, fake_screening, monkeypatch):
    from backend.app import models

    user_id = _seed_profile(test_db)
    job_id = _add_job(test_db, user_id)
    browser = FakeBrowser(page=_page_with(_standard_fields()))
    monkeypatch.setattr(
        "backend.app.services.agent.knowledge.approved_fact_map",
        lambda db, uid: {
            "personal.full_name": "Priya Nair",
            "contact.email": "priya@example.com",
            "personal.location": "Noida, India",
        },
    )

    session = test_db()
    try:
        settings_row = queue.get_settings(session, user_id)
        settings_row.auto_submit = False
        session.commit()
        result = worker.run_once(session, user_id, browser=browser)
        assert result["processed"] == 1
        job = session.get(models.AgentJob, job_id)
        assert job.status == "ready_to_submit", (job.status, job.last_error)
        assert "submit" not in browser.calls
    finally:
        session.close()


def test_worker_refuses_legacy_unconfirmed_auto_submit(client, test_db, fake_screening, monkeypatch):
    """A restored pre-4.0.1 backup has auto_submit=true but no confirmation.

    The worker must treat that as manual-only: truthy flag, no consent, no submit.
    """
    from backend.app import models

    user_id = _seed_profile(test_db)
    job_id = _add_job(test_db, user_id)
    browser = FakeBrowser(page=_page_with(_standard_fields()))
    monkeypatch.setattr(
        "backend.app.services.agent.knowledge.approved_fact_map",
        lambda db, uid: {
            "personal.full_name": "Priya Nair",
            "contact.email": "priya@example.com",
            "personal.location": "Noida, India",
        },
    )

    session = test_db()
    try:
        settings_row = queue.get_settings(session, user_id)
        settings_row.auto_submit = True
        settings_row.auto_submit_confirmed_at = None
        session.commit()

        worker.run_once(session, user_id, browser=browser)

        job = session.get(models.AgentJob, job_id)
        assert job.status == "ready_to_submit", (job.status, job.last_error)
        assert "submit" not in browser.calls
        assert browser.submit_authorized is None
    finally:
        session.close()


def test_worker_blocks_on_captcha_and_creates_missing_info(client, test_db, fake_screening, monkeypatch):
    from backend.app import models

    user_id = _seed_profile(test_db)
    job_id = _add_job(test_db, user_id)
    browser = FakeBrowser(page=_page_with([], captcha=True))
    monkeypatch.setattr(
        "backend.app.services.agent.knowledge.approved_fact_map", lambda db, uid: {}
    )

    session = test_db()
    try:
        worker.run_once(session, user_id, browser=browser)
        job = session.get(models.AgentJob, job_id)
        assert job.status in {"awaiting_input", "blocked"}
        assert "submit" not in browser.calls
        missing = session.query(models.AgentMissingInfo).filter_by(user_id=user_id).all()
        assert missing and any("CAPTCHA" in (row.reason or "") for row in missing)
        application = session.query(models.AgentApplication).filter_by(agent_job_id=job_id).one()
        assert application.status == "blocked"
    finally:
        session.close()


def test_worker_leaves_job_awaiting_input_when_required_fact_missing(client, test_db, monkeypatch):
    from backend.app import models

    user_id = _seed_profile(test_db)
    job_id = _add_job(test_db, user_id)
    page = _page_with(
        [
            BrowserField(selector="#name", label="Full name", required=True),
            BrowserField(selector="#salary", label="Expected salary", required=True),
        ]
    )
    browser = FakeBrowser(page=page)
    # Screening fake never answers salary → required field unresolved.
    def fake_draft(db, user_id, question_text, **kwargs):
        lowered = (question_text or "").lower()
        if "name" in lowered:
            return ScreenedAnswer(question_text=question_text, category="personal_details",
                                  answer_text="Priya Nair", status=ANSWER_APPROVED, source_fact_keys=["personal.full_name"])
        return ScreenedAnswer(question_text=question_text, category="salary", answer_text=None,
                              status=ANSWER_NEEDS_INPUT, blocked_reason="Expected salary is not approved")

    monkeypatch.setattr(screening_module, "draft_answer", fake_draft)
    monkeypatch.setattr(screening_module, "classify_question", lambda text, label="": "salary" if "salary" in (text or "").lower() else "personal_details")
    monkeypatch.setattr("backend.app.services.agent.knowledge.approved_fact_map", lambda db, uid: {"personal.full_name": "Priya Nair"})

    session = test_db()
    try:
        worker.run_once(session, user_id, browser=browser)
        job = session.get(models.AgentJob, job_id)
        assert job.status == "awaiting_input", (job.status, job.last_error)
        assert "submit" not in browser.calls
        assert session.query(models.AgentMissingInfo).filter_by(user_id=user_id).count() >= 1
    finally:
        session.close()


def test_worker_marks_duplicate_without_touching_second_url(client, test_db, fake_screening, monkeypatch):
    from backend.app import models

    user_id = _seed_profile(test_db)
    _add_job(test_db, user_id, url="https://example.test/jobs/dup", title="Senior Power BI Developer")
    # Second job with the same canonical URL but different dedupe key (different query).
    session = test_db()
    try:
        duplicate = models.AgentJob(
            user_id=user_id,
            dedupe_key=queue.dedupe_key_for("https://example.test/jobs/dup", "OTHER"),
            url="https://example.test/jobs/dup?ref=linkedin",
            company="Contoso",
            title="Senior Power BI Developer",
            location="Noida, India",
            status="processing",
            priority=2,
        )
        session.add(duplicate)
        session.commit()
        duplicate_id = duplicate.id
    finally:
        session.close()

    browser = FakeBrowser(page=_page_with(_standard_fields()))
    monkeypatch.setattr("backend.app.services.agent.knowledge.approved_fact_map", lambda db, uid: {
        "personal.full_name": "Priya Nair", "contact.email": "priya@example.com",
    })
    session = test_db()
    try:
        # Claim the duplicate manually via the same claim path is racy; call process directly.
        job = session.get(models.AgentJob, duplicate_id)
        result = worker.process_job(session, user_id, job, browser=browser)
        session.commit()
        assert result["status"] == "duplicate", result
        assert "submit" not in browser.calls
    finally:
        session.close()


def test_worker_recovers_from_interrupted_run(client, test_db):
    from datetime import datetime, timedelta, timezone
    from backend.app import models

    user_id = _seed_profile(test_db)
    job_id = _add_job(test_db, user_id)
    session = test_db()
    try:
        job = session.get(models.AgentJob, job_id)
        job.status = "processing"
        job.last_processed_at = datetime.now(timezone.utc) - timedelta(hours=2)
        session.commit()
        recovered = worker.recover_stale(session, user_id)
        session.commit()
        assert recovered >= 1
        session.refresh(job)
        assert job.status == "pending"
    finally:
        session.close()


def test_emergency_stop_prevents_processing(client, test_db):
    user_id = _seed_profile(test_db)
    _add_job(test_db, user_id)
    session = test_db()
    try:
        worker.emergency_stop(session, user_id)
        session.commit()
        result = worker.run_once(session, user_id, browser=FakeBrowser())
        assert result["processed"] == 0
        assert result["skipped_reason"] == "emergency_stop"
    finally:
        session.close()


def test_browser_unavailable_requeues_with_backoff(client, test_db):
    from backend.app import models

    user_id = _seed_profile(test_db)
    job_id = _add_job(test_db, user_id)
    browser = FakeBrowser(unavailable=True)
    session = test_db()
    try:
        result = worker.run_once(session, user_id, browser=browser)
        assert result["processed"] == 1
        job = session.get(models.AgentJob, job_id)
        assert job.status == "pending", job.status
        assert job.next_attempt_at is not None
        activity = session.query(models.AgentActivity).filter_by(user_id=user_id, event="browser_unavailable").first()
        assert activity is not None
    finally:
        session.close()


def test_stale_application_stage_is_marked_unconfirmed(client, test_db):
    from datetime import datetime, timedelta, timezone
    from backend.app import models

    user_id = _seed_profile(test_db)
    job_id = _add_job(test_db, user_id)
    session = test_db()
    try:
        application = models.AgentApplication(
            user_id=user_id, agent_job_id=job_id, status="submitting",
            updated_at=datetime.now(timezone.utc) - timedelta(hours=1),
        )
        session.add(application)
        session.commit()
        worker.recover_stale(session, user_id)
        session.commit()
        session.refresh(application)
        assert application.status == "unconfirmed", "a possible submit must never be retried blindly"
    finally:
        session.close()


# ---------------------------------------------------------------------------
# API surface smoke
# ---------------------------------------------------------------------------
def test_agent_api_status_requires_auth(client):
    assert client.get("/api/v1/agent/status").status_code == 401


def test_agent_api_settings_roundtrip(client):
    headers = _auth(client, "agent-api@example.com")
    status_resp = client.get("/api/v1/agent/status", headers=headers)
    assert status_resp.status_code == 200, status_resp.text
    body = status_resp.json()
    assert "worker" in body and "stats" in body and "settings" in body
    updated = client.put(
        "/api/v1/agent/settings",
        headers=headers,
        json={"auto_submit": False, "max_attempts": 2, "ai_model": "qwen3.5:2b"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["auto_submit"] is False
    assert updated.json()["max_attempts"] == 2


def test_auto_submit_toggle_records_explicit_confirmation(client):
    """Enabling auto-submit through the API is the only way to get consent.

    Disabling clears the confirmation, so a later restore cannot resurrect it.
    """
    headers = _auth(client, "auto-submit-consent@example.com")

    enabled = client.put("/api/v1/agent/settings", headers=headers, json={"auto_submit": True})
    assert enabled.status_code == 200, enabled.text
    assert enabled.json()["auto_submit"] is True
    assert enabled.json()["auto_submit_confirmed"] is True

    disabled = client.put("/api/v1/agent/settings", headers=headers, json={"auto_submit": False})
    assert disabled.status_code == 200
    assert disabled.json()["auto_submit"] is False
    assert disabled.json()["auto_submit_confirmed"] is False


def test_agent_job_api_and_retry(client):
    headers = _auth(client, "agent-job-api@example.com")
    created = client.post(
        "/api/v1/agent/jobs",
        headers=headers,
        json={
            "url": "https://example.test/jobs/api-1",
            "company": "Contoso",
            "title": "Senior Power BI Developer",
            "location": "Noida, India",
            "priority": "high",
        },
    )
    assert created.status_code == 201, created.text
    job = created.json()
    assert job["status"] == "pending"
    assert job["priority"] == 1
    listed = client.get("/api/v1/agent/jobs", headers=headers)
    assert listed.status_code == 200
    assert any(item["id"] == job["id"] for item in listed.json()["items"])
    # Manual retry is allowed for a pending job and must not duplicate it.
    retried = client.post(f"/api/v1/agent/jobs/{job['id']}/retry", headers=headers)
    assert retried.status_code == 200
    assert len(client.get("/api/v1/agent/jobs", headers=headers).json()["items"]) == 1

def test_new_agent_settings_default_to_manual_submit(client):
    """Safety guard: a fresh settings row must not authorize automatic submission.

    The 4.0 model defaulted auto_submit to True, which let the worker call
    browser.submit(authorized=True). The product promise is human-confirmed
    submission; this test pins the default.
    """
    headers = _auth(client, "auto-submit-default@example.com")
    resp = client.get("/api/v1/agent/settings", headers=headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["auto_submit"] is False
    assert resp.json()["auto_submit_confirmed"] is False
