"""Offline tests for the screening-question engine.

Every AI interaction is injected as a plain ``Callable[[str], str]``; the real
local Ollama is only touched by the opt-in smoke test at the bottom, which is
skipped unless ``RUN_AI_LIVE=1``.
"""

from __future__ import annotations

import os

import pytest

from backend.app import models
from backend.app.services.agent import aiclient, knowledge, screening
from backend.app.services.agent.contracts import (
    ANSWER_APPROVED,
    ANSWER_NEEDS_INPUT,
    BrowserField,
    FactDraft,
)

RUN_AI_LIVE = os.environ.get("RUN_AI_LIVE", "").strip().lower() in {"1", "true", "yes"}


FACTS = {
    "employment.total_experience": "10.5 years",
    "employment.team_size": "4",
    "employment.current_company": "Virgin Media",
    "employment.current_designation": "BI Team Lead",
    "skills.list": "Power BI, DAX, SQL, Microsoft Fabric, Azure",
    "certifications.pl_300_status": "PL-300: pursuing, not passed",
    "certifications.dp_700_status": "DP-700: in progress, not passed",
    "preferences.work_authorization": "Authorized to work in India",
    "preferences.willing_to_relocate": "Yes",
    "preferences.notice_period": "30 days",
    "preferences.expected_salary": "18-24 LPA",
    "contact.location": "Noida, India",
    "contact.email": "amit@example.com",
    "personal.full_name": "Amit Kumar",
    "education.highest_degree": "B.Tech in Computer Science",
}

EMPTY: dict[str, str] = {}


@pytest.fixture
def db(test_db):
    session = test_db()
    try:
        yield session
    finally:
        session.close()


# ---------------------------------------------------------------------------
# Classification
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("How many years of Power BI experience do you have?", "power_bi_experience"),
        ("Years of experience with PowerBI", "power_bi_experience"),
        ("How many years of DAX have you used?", "dax_experience"),
        ("Years of Fabric experience?", "fabric_experience"),
        ("How many years of SQL experience do you have?", "sql_experience"),
        ("Do you have a PL-300 certification?", "certifications"),
        ("Have you passed the DP-700 exam?", "certifications"),
        ("What is your expected CTC?", "salary"),
        ("What is your current compensation?", "salary"),
        ("What is your salary expectation?", "salary"),
        ("What is your notice period?", "notice_period"),
        ("How soon can you join?", "notice_period"),
        ("What is your availability to start?", "notice_period"),
        ("Are you willing to relocate to Bangalore?", "location"),
        ("What is your current location?", "location"),
        ("Are you authorized to work in India?", "work_authorization"),
        ("Do you require visa sponsorship?", "work_authorization"),
        ("I confirm that the information provided is accurate", "legal_declaration"),
        ("I certify that I have read the terms and conditions", "legal_declaration"),
        ("Do you consent to a background check?", "legal_declaration"),
        ("How many people did you manage?", "leadership"),
        ("Describe your leadership experience", "leadership"),
        ("What is your highest qualification?", "education"),
        ("Do you have a bachelor's degree?", "education"),
        ("What is your current company?", "employment_history"),
        ("Why are you leaving your current job?", "employment_history"),
        ("What is your full name?", "personal_details"),
        ("What is your phone number?", "personal_details"),
        ("Describe a project you are proud of", "project_experience"),
        ("How many years of total experience do you have?", "technical_experience"),
        ("What are your greatest strengths?", "other"),
    ],
)
def test_classification(question, expected):
    assert screening.classify_question(question) == expected


def test_classification_uses_label_when_question_is_generic():
    assert (
        screening.classify_question("Please answer", label="Expected CTC")
        == "salary"
    )


# ---------------------------------------------------------------------------
# Deterministic answers
# ---------------------------------------------------------------------------


def test_experience_answer_computed_from_dates():
    result = screening.deterministic_answer(
        "How many years of total experience do you have?",
        "technical_experience",
        FACTS,
    )
    assert result.status == ANSWER_APPROVED
    assert result.answer_text == "10.5 years"
    assert result.source_fact_keys == ["employment.total_experience"]
    assert result.generated_by == "deterministic"


def test_specific_skill_years_answered_when_approved():
    facts = dict(FACTS)
    facts["skills.power_bi_years"] = "10.5 years"
    result = screening.deterministic_answer(
        "How many years of Power BI experience do you have?",
        "power_bi_experience",
        facts,
    )
    assert result.status == ANSWER_APPROVED
    assert result.answer_text == "10.5 years"
    assert "skills.power_bi_years" in result.source_fact_keys


def test_subskill_years_not_inferred_from_aggregate():
    result = screening.deterministic_answer(
        "How many years of Microsoft Fabric experience do you have?",
        "fabric_experience",
        FACTS,  # only the aggregate total is approved; no Fabric years fact
    )
    assert result.status == ANSWER_NEEDS_INPUT
    assert result.answer_text is None
    assert result.blocked_reason and "Fabric" in result.blocked_reason


def test_pl300_answered_truthfully_from_approval():
    result = screening.deterministic_answer(
        "Do you have a PL-300 certification?", "certifications", FACTS
    )
    assert result.status == ANSWER_APPROVED
    assert result.answer_text == "No"
    assert "yes" not in result.answer_text.lower()
    assert result.source_fact_keys == ["certifications.pl_300_status"]

    select = screening.deterministic_answer(
        "Do you have a PL-300 certification?",
        "certifications",
        FACTS,
        options=["Yes", "No"],
        field_type="select",
    )
    assert select.status == ANSWER_APPROVED
    assert select.answer_text == "No"


def test_certified_fact_answers_yes():
    facts = {"certifications.pl_300_status": "PL-300: certified"}
    result = screening.deterministic_answer(
        "Are you PL-300 certified?", "certifications", facts
    )
    assert result.status == ANSWER_APPROVED
    assert result.answer_text == "Yes"


def test_missing_certification_fact_needs_input():
    result = screening.deterministic_answer(
        "Do you have a PL-300 certification?", "certifications", {}
    )
    assert result.status == ANSWER_NEEDS_INPUT
    assert result.blocked_reason


def test_salary_missing_needs_input_and_present_answers():
    missing = screening.deterministic_answer("What is your expected CTC?", "salary", {})
    assert missing.status == ANSWER_NEEDS_INPUT
    assert missing.answer_text is None
    assert "salary" in missing.blocked_reason.lower()

    answered = screening.deterministic_answer("What is your expected CTC?", "salary", FACTS)
    assert answered.status == ANSWER_APPROVED
    assert answered.answer_text == "18-24 LPA"


def test_salary_range_from_preferences():
    facts = {
        "preferences.expected_salary_min": "1800000",
        "preferences.expected_salary_max": "2400000",
    }
    result = screening.deterministic_answer("Expected CTC", "salary", facts)
    assert result.status == ANSWER_APPROVED
    assert result.answer_text == "1800000 - 2400000"


def test_notice_period_and_availability():
    result = screening.deterministic_answer("What is your notice period?", "notice_period", FACTS)
    assert result.status == ANSWER_APPROVED and result.answer_text == "30 days"

    availability = dict(FACTS)
    availability.pop("preferences.notice_period")
    availability["preferences.availability"] = "Immediate"
    result = screening.deterministic_answer("How soon can you join?", "notice_period", availability)
    assert result.status == ANSWER_APPROVED and result.answer_text == "Immediate"


def test_relocation_select_choice():
    result = screening.deterministic_answer(
        "Are you willing to relocate to Pune?",
        "location",
        FACTS,
        options=["Yes", "No", "Maybe"],
        field_type="select",
    )
    assert result.status == ANSWER_APPROVED
    assert result.answer_text == "Yes"


def test_work_authorization_country_mismatch_needs_input():
    result = screening.deterministic_answer(
        "Are you authorized to work in the United States?",
        "work_authorization",
        FACTS,
    )
    assert result.status == ANSWER_NEEDS_INPUT
    assert result.blocked_reason and "does not cover" in result.blocked_reason


def test_legal_declaration_blocked_without_approval():
    result = screening.deterministic_answer(
        "I confirm that the information provided is accurate",
        "legal_declaration",
        FACTS,
    )
    assert result.status == ANSWER_NEEDS_INPUT
    assert result.blocked_reason and "USER_APPROVED" in result.blocked_reason


def test_legal_declaration_answered_with_explicit_approval():
    facts = {"legal.general_declaration": "Yes, I confirm"}
    result = screening.deterministic_answer(
        "I confirm that the information provided is accurate", "legal_declaration", facts
    )
    assert result.status == ANSWER_APPROVED
    assert result.answer_text == "Yes"


def test_personal_details_from_approved_facts():
    assert (
        screening.deterministic_answer("What is your full name?", "personal_details", FACTS).answer_text
        == "Amit Kumar"
    )
    assert (
        screening.deterministic_answer("What is your email?", "personal_details", FACTS).answer_text
        == "amit@example.com"
    )
    assert (
        screening.deterministic_answer("What is your first name?", "personal_details", FACTS).answer_text
        == "Amit"
    )


def test_number_field_formats_numeric_only():
    result = screening.deterministic_answer(
        "How many years of total experience do you have?",
        "technical_experience",
        FACTS,
        field_type="number",
    )
    assert result.status == ANSWER_APPROVED
    assert result.answer_text == "10.5"


def test_years_range_select_option():
    result = screening.deterministic_answer(
        "How many years of total experience do you have?",
        "technical_experience",
        FACTS,
        options=["0-2 years", "3-5 years", "6-10 years", "10+ years"],
        field_type="select",
    )
    assert result.status == ANSWER_APPROVED
    assert result.answer_text == "10+ years"


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def test_validate_rejects_empty_and_over_length():
    ok, reason = screening.validate_answer_text(
        "   ", question_text="Email?", facts=FACTS
    )
    assert not ok and "empty" in reason.lower()

    ok, reason = screening.validate_answer_text(
        "10.5 years of experience", question_text="Years?", facts=FACTS, max_length=5
    )
    assert not ok and "allows" in reason


def test_validate_rejects_select_value_not_in_options():
    ok, reason = screening.validate_answer_text(
        "Maybe",
        question_text="Are you willing to relocate?",
        facts=FACTS,
        options=["Yes", "No"],
    )
    assert not ok
    assert "option" in reason.lower()

    ok, _ = screening.validate_answer_text(
        "Yes",
        question_text="Are you willing to relocate?",
        facts=FACTS,
        options=["Yes", "No"],
    )
    assert ok


def test_validate_rejects_invented_year():
    facts = {"employment.role_1_start_date": "2020-01-01", "employment.role_1_company": "Contoso"}
    ok, reason = screening.validate_answer_text(
        "I joined Contoso in 2019.",
        question_text="When did you join Contoso?",
        facts=facts,
    )
    assert not ok
    assert "2019" in reason

    ok, _ = screening.validate_answer_text(
        "I joined Contoso in 2020.",
        question_text="When did you join Contoso?",
        facts=facts,
    )
    assert ok


def test_validate_rejects_invented_number_and_percentage():
    ok, reason = screening.validate_answer_text(
        "I have 12 years of experience.",
        question_text="Describe your experience.",
        facts={"employment.total_experience": "10.5 years"},
    )
    assert not ok and "12" in reason

    ok, reason = screening.validate_answer_text(
        "I improved reporting speed by 45%.",
        question_text="Describe an achievement.",
        facts={"employment.total_experience": "10.5 years"},
    )
    assert not ok and "45" in reason

    ok, reason = screening.validate_answer_text(
        "My expected salary is 25 LPA.",
        question_text="Expected salary?",
        facts={"preferences.expected_salary": "18-24 LPA"},
    )
    assert not ok and "25" in reason


def test_validate_rejects_certification_contradiction():
    ok, reason = screening.validate_answer_text(
        "Yes, I am PL-300 certified.",
        question_text="Are you PL-300 certified?",
        facts={"certifications.pl_300_status": "PL-300: pursuing, not passed"},
    )
    assert not ok
    assert "contradict" in reason.lower()


# ---------------------------------------------------------------------------
# AI-assisted drafting (injected fake callables only)
# ---------------------------------------------------------------------------


def test_ai_good_answer_passes_validation(db):
    calls = []

    def fake_ai(prompt: str) -> str:
        calls.append(prompt)
        return "I have 10.5 years of experience and have led a team of 4 analysts."

    fake_ai.model = "fake-ollama-model"

    result = screening.draft_answer(
        db,
        1,
        "Describe your experience leading teams.",
        facts=FACTS,
        ai_call=fake_ai,
    )
    assert result.status == ANSWER_APPROVED
    assert result.generated_by == "ollama"
    assert result.model == "fake-ollama-model"
    assert "10.5" in result.answer_text and "4" in result.answer_text
    # The prompt contains only the supplied approved facts and the question.
    assert len(calls) == 1
    assert "10.5 years" in calls[0]
    assert "NEEDS_USER_INPUT" in calls[0]


def test_ai_hallucinated_number_falls_back_to_needs_input(db):
    def fake_ai(prompt: str) -> str:
        return "I have 12 years of experience leading 4 analysts."

    fake_ai.model = "fake-ollama-model"

    result = screening.draft_answer(
        db,
        1,
        "Describe your experience leading teams.",
        facts=FACTS,
        ai_call=fake_ai,
    )
    assert result.status == ANSWER_NEEDS_INPUT
    assert result.answer_text is None
    assert "12" in result.blocked_reason
    assert "rejected" in result.blocked_reason.lower()


def test_ai_hallucinated_year_falls_back_to_needs_input(db):
    def fake_ai(prompt: str) -> str:
        return "I have delivered dashboards since 2018."

    result = screening.draft_answer(
        db,
        1,
        "Describe your dashboard work.",
        facts={"employment.team_size": "4"},
        ai_call=fake_ai,
    )
    assert result.status == ANSWER_NEEDS_INPUT
    assert "2018" in result.blocked_reason


def test_ai_is_not_called_when_deterministic_answer_exists(db):
    calls = []

    def fake_ai(prompt: str) -> str:
        calls.append(prompt)
        return "Something else entirely"

    result = screening.draft_answer(
        db,
        1,
        "What is your notice period?",
        facts=FACTS,
        ai_call=fake_ai,
    )
    assert result.status == ANSWER_APPROVED
    assert result.answer_text == "30 days"
    assert result.generated_by == "deterministic"
    assert calls == []


def test_draft_answer_returns_needs_input_without_ai(db):
    result = screening.draft_answer(
        db,
        1,
        "Describe your experience leading teams.",
        facts=FACTS,
        ai_call=None,
    )
    assert result.status == ANSWER_NEEDS_INPUT
    assert result.blocked_reason


def test_ai_unavailable_is_needs_input(db):
    def broken_ai(prompt: str) -> str:
        raise aiclient.AgentAIUnavailable("no local model")

    result = screening.draft_answer(
        db,
        1,
        "Describe your experience leading teams.",
        facts=FACTS,
        ai_call=broken_ai,
    )
    assert result.status == ANSWER_NEEDS_INPUT
    assert "unavailable" in result.blocked_reason.lower()


def test_character_limit_blocks_overlong_deterministic_answer(db):
    result = screening.draft_answer(
        db,
        1,
        "What is your expected CTC?",
        facts=FACTS,
        max_length=4,
    )
    assert result.status == ANSWER_NEEDS_INPUT
    assert "characters" in result.blocked_reason.lower()


def test_draft_answer_works_with_plain_approved_dict(db):
    # This is exactly how the orchestrator calls it: a plain dict, no ORM facts.
    result = screening.draft_answer(
        db,
        999,
        "What is your expected CTC?",
        facts={"preferences.expected_salary": "18-24 LPA"},
    )
    assert result.status == ANSWER_APPROVED
    assert result.answer_text == "18-24 LPA"


# ---------------------------------------------------------------------------
# screen_form
# ---------------------------------------------------------------------------


def test_screen_form_preserves_order_and_skips_uploads(db):
    fields = [
        BrowserField(selector="#resume", label="Upload your resume", field_type="file"),
        BrowserField(selector="#email", label="Email address", field_type="email"),
        BrowserField(
            selector="#relocate",
            label="Are you willing to relocate?",
            field_type="select",
            options=["Yes", "No"],
        ),
        BrowserField(selector="#hidden", label="Internal id", field_type="hidden"),
        BrowserField(selector="#name", label="Full name", field_type="text"),
        BrowserField(selector="#cv", label="Attach CV", field_type="file"),
    ]
    answers = screening.screen_form(db, 1, fields, facts=FACTS)
    assert [answer.question_text for answer in answers] == [
        "Email address",
        "Are you willing to relocate?",
        "Full name",
    ]
    assert answers[0].answer_text == "amit@example.com"
    assert answers[1].answer_text == "Yes"
    assert answers[2].answer_text == "Amit Kumar"
    assert all(answer.status == ANSWER_APPROVED for answer in answers)


def test_screen_form_uses_approved_fact_map_when_not_supplied(db):
    user = models.User(email="screen-form@example.com", password_hash="not-a-real-hash")
    db.add(user)
    db.commit()
    knowledge.upsert_fact(
        db,
        user.id,
        FactDraft(
            category="preferences",
            key="notice_period",
            value="30 days",
            display_value="30 days",
            status=knowledge.FACT_VERIFIED,
        ),
    )
    answers = screening.screen_form(
        db,
        user.id,
        [BrowserField(selector="#notice", label="Notice period", field_type="text")],
    )
    assert len(answers) == 1
    assert answers[0].status == ANSWER_APPROVED
    assert answers[0].answer_text == "30 days"


# ---------------------------------------------------------------------------
# aiclient wrapper (offline; fake transport only)
# ---------------------------------------------------------------------------


class _FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise aiclient.httpx.HTTPStatusError(
                "boom", request=None, response=self  # type: ignore[arg-type]
            )

    def json(self):
        return self._payload


class _FakeHttpClient:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    def post(self, url, json=None, headers=None):
        self.calls.append({"url": url, "json": json, "headers": headers})
        return _FakeResponse(self.payload)

    def get(self, url, timeout=None, headers=None):
        self.calls.append({"url": url})
        return _FakeResponse(self.payload)


def test_aiclient_noop_is_deterministic():
    assert aiclient.noop("any prompt") == ""
    assert aiclient.noop() == ""


def test_aiclient_agent_ai_call_uses_configured_provider_and_fake_transport():
    fake = _FakeHttpClient(
        {"choices": [{"message": {"content": "  Answered from facts.  "}}]}
    )
    call = aiclient.agent_ai_call(model="test-model:1b", http_client=fake)
    assert call("prompt") == "Answered from facts."
    assert call.model == "test-model:1b"
    assert call.provider == "ollama"
    assert fake.calls[0]["url"].endswith("/chat/completions")
    assert fake.calls[0]["json"]["model"] == "test-model:1b"


def test_aiclient_availability_probe_handles_failure():
    class _Down:
        def get(self, url, timeout=None, headers=None):
            raise RuntimeError("connection refused")

    assert aiclient.ollama_available(http_client=_Down()) is False


def test_aiclient_availability_probe_reports_models():
    fake = _FakeHttpClient({"data": [{"id": "local-model"}]})
    assert aiclient.ollama_available(http_client=fake) is True


@pytest.mark.skipif(
    not RUN_AI_LIVE,
    reason="Live Ollama smoke test requires RUN_AI_LIVE=1 and a running local model.",
)
def test_live_ollama_smoke():
    assert aiclient.ollama_available(timeout=5.0) is True
    call = aiclient.agent_ai_call(timeout=120)
    assert call.model
