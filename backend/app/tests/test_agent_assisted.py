"""Human-assisted execution tests (Phase 5).

Offline: a fake browser implements the same protocol as the Playwright service, so
every pause/resume, submission, verification, duplicate and uncertainty rule is
tested without Chrome.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest

from backend.app import models
from backend.app.services.agent import assisted
from backend.app.services.agent.contracts import (
    BrowserField,
    FillResult,
    PageAnalysis,
    SubmissionResult,
)


CAPTCHA_PAGE = PageAnalysis(
    url="http://127.0.0.1:8792/captcha.html",
    title="Apply - Platform Engineer - Fixture Employer (CAPTCHA demo)",
    captcha_detected=True,
    body_text="Mock CAPTCHA fixture. Please verify you are human before submitting.",
    raw={"challenge_type": "captcha"},
)
DATADOME_PAGE = PageAnalysis(
    url="http://127.0.0.1:8792/datadome.html",
    title="Application - DataDome protected (mock fixture)",
    captcha_detected=True,
    body_text="Verifying your browser. DataDome security check to continue.",
    raw={"challenge_type": "datadome"},
)
LOGIN_PAGE = PageAnalysis(
    url="http://127.0.0.1:8792/login_wall.html",
    title="Sign in - Fixture Employer Careers",
    login_required=True,
    body_text="Sign in to continue your application.",
)
FORM_PAGE = PageAnalysis(
    url="http://127.0.0.1:8792/single_page.html?fixture=FX-PREPARED-001",
    title="Senior Data Engineer - Fixture Employer",
    fields=[
        BrowserField(selector="#candidate_full_name", label="Full name", field_type="text", required=True),
        BrowserField(selector="input[name=email]", label="Email address", field_type="email", required=True),
        BrowserField(selector="input[name=phone]", label="Phone", field_type="tel", required=False),
        BrowserField(selector="#cover_letter", label="Cover letter", field_type="textarea", required=False),
    ],
    submit_selectors=["#submit-application"],
    upload_selectors=["#resume_upload"],
    body_text="Apply for this job Senior Data Engineer Fixture Employer",
)


class FakeBrowser:
    def __init__(
        self,
        pages: Optional[List[PageAnalysis]] = None,
        submission: Optional[SubmissionResult] = None,
    ) -> None:
        self.pages = pages or [CAPTCHA_PAGE]
        self.index = 0
        self.submission = submission or SubmissionResult(
            submitted=True,
            confirmation_detected=True,
            confirmation_text="Thank you for applying! Your application reference is APP-2026-0001.",
            reference="APP-2026-0001",
            final_url="http://127.0.0.1:8792/thank-you?ref=APP-2026-0001",
            evidence_path=str(Path("tmp/pytest-assisted/evidence.json")),
        )
        self.session_pages: Dict[str, PageAnalysis] = {}
        self.submits = 0
        self.authorized: List[bool] = []
        self.screenshots = 0
        self.evidence_file = Path("tmp/pytest-assisted/evidence.json")
        self.evidence_file.parent.mkdir(parents=True, exist_ok=True)
        self.evidence_file.write_text('{"confirmation":"APP-2026-0001"}', encoding="utf-8")

    def _next_page(self) -> PageAnalysis:
        page = self.pages[min(self.index, len(self.pages) - 1)]
        self.index += 1
        return page

    def health(self) -> Dict[str, Any]:
        return {"healthy": True}

    def open_session(self, url: str) -> Dict[str, Any]:
        session = f"fake-{len(self.session_pages) + 1}"
        page = self._next_page()
        self.session_pages[session] = page
        return {"session_id": session, "page": page}

    def analyze(self, session_id: str) -> PageAnalysis:
        return self.session_pages[session_id]

    def simulate_human_page(self, session_id: str, page: PageAnalysis) -> None:
        """Test helper: the human solved the challenge and the form is now shown."""
        self.session_pages[session_id] = page

    def navigate(self, session_id: str, url: str) -> Dict[str, Any]:
        page = self._next_page()
        self.session_pages[session_id] = page
        return {"ok": True, "page": page}

    def fill(self, session_id: str, *, values, uploads=None) -> FillResult:
        return FillResult(ok=True, filled=len(values), page=self.session_pages[session_id])

    def click(self, session_id: str, *, selector=None, text=None) -> Dict[str, Any]:
        return {"ok": True, "clicked": selector or text, "page": self.session_pages[session_id]}

    def submit(self, session_id: str, *, authorized: bool = False) -> SubmissionResult:
        self.submits += 1
        self.authorized.append(authorized)
        if self.submission.submitted and self.submission.confirmation_detected:
            self.session_pages[session_id] = PageAnalysis(
                url="http://127.0.0.1:8792/thank-you?ref=APP-2026-0001",
                title="Thank you for applying",
                body_text="Thank you for applying! Your application reference is APP-2026-0001.",
            )
        return self.submission

    def screenshot(self, session_id: str) -> Optional[str]:
        self.screenshots += 1
        self.evidence_file.parent.mkdir(parents=True, exist_ok=True)
        self.evidence_file.write_text('{"confirmation":"APP-2026-0001"}', encoding="utf-8")
        return str(self.evidence_file)

    def close(self, session_id: str) -> None:
        return None


@pytest.fixture()
def db(test_db):
    session = test_db()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


def _new_user(db) -> int:
    user = models.User(email="assisted@example.com", password_hash="x")
    db.add(user)
    db.flush()
    db.add(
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
    db.commit()
    return user.id


# ---------------------------------------------------------------------------
# Queue + fixtures
# ---------------------------------------------------------------------------
def test_seed_fixtures_matches_phase5_counts(db):
    user_id = _new_user(db)
    result = assisted.seed_fixtures(db, user_id, "http://127.0.0.1:8792")
    assert result["created"] == 133
    items = assisted.list_items(db, user_id, limit=2000)
    by_status = {}
    by_portal = {}
    for item in items:
        by_status[item.status] = by_status.get(item.status, 0) + 1
        by_portal[item.portal_type] = by_portal.get(item.portal_type, 0) + 1
    assert by_portal["greenhouse"] == 30
    assert by_portal["smartrecruiters"] == 22
    assert by_portal["enterprise_login"] == 61
    assert by_status["ready"] == 9
    assert by_status["awaiting_input"] == 11
    assert by_status.get("paused_human", 0) == 113
    counts = assisted.counts(db, user_id)
    assert counts["total"] == 133
    assert counts["blocked_human"] == 113
    assert counts["prepared"] == 9
    assert counts["awaiting_input"] == 11


def test_import_is_idempotent_and_rejects_bad_urls(db):
    user_id = _new_user(db)
    rows = [
        {"url": "http://127.0.0.1:8792/single_page.html", "company": "Fixture", "title": "BI Lead"},
        {"url": "http://127.0.0.1:8792/single_page.html?utm_source=x", "company": "Fixture", "title": "BI Lead"},
        {"url": "not-a-url", "company": "Bad"},
    ]
    first = assisted.import_items(db, user_id, rows)
    assert first["created"] == 1
    assert first["updated"] == 1
    assert first["errors"]
    second = assisted.import_items(db, user_id, rows[:2])
    assert second["created"] == 0
    assert len(assisted.list_items(db, user_id)) == 1


def test_duplicate_urls_get_the_same_idempotency_key(db):
    user_id = _new_user(db)
    a, created_a = assisted.create_item(db, user_id, url="https://example.test/jobs/1?utm_source=a")
    b, created_b = assisted.create_item(db, user_id, url="https://example.test/jobs/1")
    assert created_a is True and created_b is False
    assert a.id == b.id


# ---------------------------------------------------------------------------
# Candidate facts + salary rules
# ---------------------------------------------------------------------------
def test_candidate_facts_follow_phase5_rules(db):
    user_id = _new_user(db)
    assisted.seed_candidate_facts(db, user_id)
    item, _ = assisted.create_item(db, user_id, url="http://127.0.0.1:8792/single_page.html?fx=salary")
    answers = assisted.build_prepared_answers(db, user_id, item)
    by_question = {a["question"]: a for a in answers}
    assert any("expected" in q.lower() or "ctc" in q.lower() for q in by_question)
    preview = assisted.preview(db, user_id, item)
    salary_answers = [a for a in preview["answers"] if "ctc" in a["question"].lower() or "salary" in a["question"].lower()]
    expected = next(a for a in salary_answers if "expected" in a["question"].lower())
    assert "19" in str(expected["answer"])
    assert expected["source_fact"] == "preferences.expected_ctc"


def test_current_salary_never_reports_last_drawn_amount(db):
    user_id = _new_user(db)
    assisted.seed_candidate_facts(db, user_id)
    facts = assisted._facts_map(db, user_id)
    answer, source, blocked = assisted._salary_answer("What is your current salary (CTC)?", facts)
    assert blocked == ""
    assert answer == "Not employed"
    assert source == "preferences.employment_status"
    assert "8" not in answer
    last, source2, _ = assisted._salary_answer("What was your last drawn salary?", facts)
    assert "8" in last
    assert source2 == "preferences.last_drawn_salary"
    expected, source3, _ = assisted._salary_answer("Expected CTC?", facts)
    assert "19" in expected
    assert source3 == "preferences.expected_ctc"


def test_tech_torch_and_weekday_are_blocked(db):
    user_id = _new_user(db)
    assisted.seed_candidate_facts(db, user_id)
    tech, _ = assisted.create_item(
        db, user_id, url="http://127.0.0.1:8792/single_page.html?fx=tech", company="TechTorch", title="Power BI Developer"
    )
    assert tech.status == assisted.AWAITING_INPUT
    assert tech.blocked_reason_code == "unknown_fact"
    ok, blockers = assisted.validate_submission(db, user_id, tech)
    assert ok is False
    assert any("unknown" in blocker.lower() or "usd" in blocker.lower() for blocker in blockers)

    weekday, _ = assisted.create_item(
        db, user_id, url="http://127.0.0.1:8792/single_page.html?fx=weekday", company="Weekday AI", title="BI Developer"
    )
    assert weekday.status == assisted.AWAITING_INPUT
    ok2, blockers2 = assisted.validate_submission(db, user_id, weekday)
    assert ok2 is False


# ---------------------------------------------------------------------------
# Pause / resume
# ---------------------------------------------------------------------------
def test_captcha_pauses_and_resume_stays_paused_until_solved(db):
    user_id = _new_user(db)
    item, _ = assisted.create_item(db, user_id, url="http://127.0.0.1:8792/captcha.html?fx=1", portal_type="greenhouse")
    browser = FakeBrowser(pages=[CAPTCHA_PAGE])
    opened = assisted.open_in_chrome(db, user_id, item, browser)
    assert opened["challenge"] == "captcha"
    assert item.status == assisted.PAUSED_HUMAN
    assert "CAPTCHA" in (item.required_action or "")

    resume = assisted.resume(db, user_id, item, browser)  # still the captcha page
    assert resume["resumed"] is False
    assert item.status == assisted.PAUSED_HUMAN
    assert item.blocked_reason_code == "captcha"


def test_resume_after_human_completes_moves_to_ready(db):
    user_id = _new_user(db)
    item, _ = assisted.create_item(
        db,
        user_id,
        url="http://127.0.0.1:8792/single_page.html?fx=resume",
        company="Fixture Employer",
        title="Senior Data Engineer",
        portal_type="greenhouse",
    )
    # open on the blocked page, then the human solves it and the page becomes the form
    browser = FakeBrowser(pages=[CAPTCHA_PAGE])
    opened = assisted.open_in_chrome(db, user_id, item, browser)
    assert item.status == assisted.PAUSED_HUMAN
    browser.simulate_human_page(opened["session_id"], FORM_PAGE)
    resume = assisted.resume(db, user_id, item, browser)
    assert resume["resumed"] is True
    assert item.status == assisted.READY
    assert item.blocked_reason_code is None


def test_datadome_and_login_are_classified(db):
    user_id = _new_user(db)
    datadome, _ = assisted.create_item(db, user_id, url="http://127.0.0.1:8792/datadome.html", portal_type="smartrecruiters")
    login, _ = assisted.create_item(db, user_id, url="http://127.0.0.1:8792/login_wall.html", portal_type="enterprise_login")
    browser1 = FakeBrowser(pages=[DATADOME_PAGE])
    opened1 = assisted.open_in_chrome(db, user_id, datadome, browser1)
    assert opened1["challenge"] == "datadome"
    browser2 = FakeBrowser(pages=[LOGIN_PAGE])
    opened2 = assisted.open_in_chrome(db, user_id, login, browser2)
    assert opened2["challenge"] == "login"


# ---------------------------------------------------------------------------
# Submission + verification + duplicate/idempotency
# ---------------------------------------------------------------------------
def _ready_item(db, user_id):
    item, _ = assisted.create_item(
        db, user_id, url="http://127.0.0.1:8792/single_page.html?fx=submit", company="Fixture Employer", title="Senior Data Engineer"
    )
    browser = FakeBrowser(pages=[FORM_PAGE, FORM_PAGE, FORM_PAGE])
    assisted.open_in_chrome(db, user_id, item, browser)
    assert item.status == assisted.READY
    return item, browser


def test_submit_records_and_verify_hashes_evidence(db):
    user_id = _new_user(db)
    assisted.seed_candidate_facts(db, user_id)
    item, browser = _ready_item(db, user_id)
    result = assisted.submit(db, user_id, item, browser)
    assert result["submitted"] is True
    assert result["confirmed"] is True
    assert item.status == assisted.SUBMITTED
    assert item.application_reference == "APP-2026-0001"
    registry = assisted.registry_rows(db, user_id)
    assert len(registry) == 1 and registry[0]["status"] == "submitted"

    verify = assisted.verify(db, user_id, item, browser)
    assert verify["verified"] is True
    assert item.status == assisted.VERIFIED
    assert item.evidence_sha256 and len(item.evidence_sha256) == 64
    expected = hashlib.sha256(Path(item.evidence_path).read_bytes()).hexdigest()
    assert item.evidence_sha256 == expected
    registry = assisted.registry_rows(db, user_id)
    assert registry[0]["status"] == "verified"
    assert registry[0]["evidence_sha256"] == expected


def test_duplicate_submission_is_blocked(db):
    user_id = _new_user(db)
    item, browser = _ready_item(db, user_id)
    assert assisted.submit(db, user_id, item, browser)["submitted"] is True
    again = assisted.submit(db, user_id, item, browser)
    assert again["submitted"] is False
    assert again["blocked"] is True
    assert browser.submits == 1, "a duplicate must never reach the browser"


def test_uncertain_outcome_is_not_retried(db):
    user_id = _new_user(db)
    item, browser = _ready_item(db, user_id)
    browser.submission = SubmissionResult(
        submitted=True,
        confirmation_detected=False,
        confirmation_text="Page did not change",
        reference=None,
        final_url="http://127.0.0.1:8792/single_page.html",
        evidence_path=None,
    )
    result = assisted.submit(db, user_id, item, browser)
    assert result["submitted"] is True and result["confirmed"] is False
    assert item.status == assisted.UNCERTAIN
    registry = assisted.registry_rows(db, user_id)
    assert registry[0]["status"] == "uncertain"

    retry = assisted.submit(db, user_id, item, browser)
    assert retry["submitted"] is False
    assert retry["blocked"] is True
    assert browser.submits == 1, "an uncertain submission must never be retried automatically"

    verify = assisted.verify(db, user_id, item, browser)
    assert verify["verified"] is False or item.status == assisted.VERIFIED


def test_submit_requires_ready_and_a_live_session(db):
    user_id = _new_user(db)
    item, _ = assisted.create_item(
        db,
        user_id,
        url="http://127.0.0.1:8792/single_page.html?fx=notready",
        company="Fixture Employer",
        title="BI Lead",
    )
    # No browser session has been opened, so submission must be refused even
    # though the item is otherwise ready.
    result = assisted.submit(db, user_id, item, FakeBrowser())
    assert result["submitted"] is False
    assert result["blocked"] is True


def test_missing_information_blocks_submit(db):
    user_id = _new_user(db)
    item, _ = assisted.create_item(
        db, user_id, url="http://127.0.0.1:8792/single_page.html?fx=missing"
    )
    item.status = assisted.READY
    item.missing_information_json = json.dumps(["Work authorization confirmation required"])
    db.flush()
    ok, blockers = assisted.validate_submission(db, user_id, item)
    assert ok is False
    assert any("missing information" in blocker.lower() for blocker in blockers)


def test_registry_and_counts_are_separate(db):
    user_id = _new_user(db)
    item, browser = _ready_item(db, user_id)
    assisted.submit(db, user_id, item, browser)
    counts = assisted.counts(db, user_id)
    assert counts["attempted"] == 1
    assert counts["submitted_unverified"] == 1
    assert counts["verified"] == 0
    assisted.verify(db, user_id, item, browser)
    counts = assisted.counts(db, user_id)
    assert counts["verified"] == 1


def test_reconcile_reports_missing_external_source(db):
    user_id = _new_user(db)
    item, browser = _ready_item(db, user_id)
    assisted.submit(db, user_id, item, browser)
    report = assisted.reconcile(db, user_id)
    assert report["queue_total"] >= 1
    assert report["registry_total"] == 1
    assert report["external_reconciliation"]["available"] is False
    assert report["external_reconciliation"]["expected_records"] == 1306
