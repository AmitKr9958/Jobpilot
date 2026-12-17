"""Offline tests for the provenance-tracked professional knowledge engine.

No network, no AI: every fact is derived from rows created in the isolated
in-memory database. A separate opt-in live smoke test lives in
``test_agent_screening.py`` and is skipped unless ``RUN_AI_LIVE=1``.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

import pytest

from backend.app import models
from backend.app.services.agent import knowledge
from backend.app.services.agent.contracts import (
    FACT_CONFLICTING,
    FACT_EXPIRED,
    FACT_INFERRED,
    FACT_NEEDS_USER_INPUT,
    FACT_USER_APPROVED,
    FACT_VERIFIED,
    FactDraft,
)

BASELINE_KEYS = [
    ("preferences", "expected_salary"),
    ("preferences", "current_salary"),
    ("preferences", "notice_period"),
    ("preferences", "availability"),
    ("preferences", "work_authorization"),
    ("preferences", "willing_to_relocate"),
    ("preferences", "preferred_locations"),
    ("employment", "total_experience"),
    ("employment", "current_designation"),
    ("employment", "current_company"),
    ("certifications", "pl_300_status"),
    ("certifications", "dp_700_status"),
]


# ---------------------------------------------------------------------------
# Fixtures / builders
# ---------------------------------------------------------------------------


@pytest.fixture
def db(test_db):
    session = test_db()
    try:
        yield session
    finally:
        session.close()


def _user(db, email="knowledge@example.com"):
    user = models.User(email=email, password_hash="not-a-real-hash")
    db.add(user)
    db.commit()
    return user


def _profile(db, user, **overrides):
    values = dict(
        user_id=user.id,
        full_name="Amit Kumar",
        email="amit.kumar@example.com",
        phone="+91 98765 43210",
        location="Noida, India",
        linkedin_url="https://www.linkedin.com/in/amit-kumar",
        headline="Senior Power BI Developer / BI Team Lead",
        bio_summary=(
            "Senior Power BI developer and BI team lead with a decade of "
            "experience building semantic models and dashboards."
        ),
    )
    values.update(overrides)
    profile = models.UserProfile(**values)
    db.add(profile)
    db.commit()
    return profile


def _role(db, user, company, designation, start, end, *, current=False, responsibilities="", achievements=""):
    role = models.WorkExperience(
        user_id=user.id,
        company=company,
        designation=designation,
        start_date=start,
        end_date=end,
        current=current,
        responsibilities=responsibilities,
        achievements=achievements,
    )
    db.add(role)
    db.commit()
    return role


def _resume(db, user, sections):
    resume = models.Resume(
        user_id=user.id,
        title="Master resume",
        file_path="artifacts/master.pdf",
        file_type="pdf",
        is_master=True,
        status="ready",
    )
    db.add(resume)
    db.commit()
    for index, (section_type, content) in enumerate(sections.items()):
        db.add(
            models.ResumeSection(
                resume_id=resume.id,
                section_type=section_type,
                title=section_type.title(),
                content=content,
                order_index=index,
            )
        )
    db.commit()
    return resume


def _baseline_user(db, email="knowledge@example.com"):
    """Profile + dated roles producing exactly 126 months = 10.5 years."""
    user = _user(db, email)
    profile = _profile(db, user)
    _role(
        db,
        user,
        "Brightspeed",
        "Senior Power BI Developer",
        date(2015, 1, 1),
        date(2019, 12, 31),
        responsibilities=(
            "Built 40+ Power BI dashboards for Brightspeed using DAX, semantic "
            "models, RLS and incremental refresh. Led a team of 4 analysts."
        ),
    )
    _role(
        db,
        user,
        "Virgin Media",
        "BI Team Lead",
        date(2020, 1, 1),
        date(2025, 8, 31),
        responsibilities=(
            "Owned the on-premises data gateway and drove Fabric/Azure exposure "
            "across the BI estate."
        ),
    )
    for name in ("Power BI", "DAX", "SQL", "Microsoft Fabric", "Azure", "RLS"):
        db.add(models.Skill(user_id=user.id, name=name, proficiency=4.5, is_core=True))
    db.add(
        models.Education(
            user_id=user.id,
            school="Delhi Technological University",
            degree="B.Tech",
            field_of_study="Computer Science",
            end_date=date(2014, 6, 30),
        )
    )
    db.add(
        models.Certification(
            user_id=user.id,
            name="PL-300 Microsoft Power BI Data Analyst",
            issuer="Microsoft",
            description="Pursuing, not passed",
        )
    )
    db.add(
        models.Certification(
            user_id=user.id,
            name="DP-700 Fabric Analytics Engineer",
            issuer="Microsoft",
            description="In progress, not passed",
        )
    )
    db.add(
        models.CandidatePreferences(
            user_id=user.id,
            min_salary=1800000,
            max_salary=2400000,
            preferred_locations="Noida, Delhi NCR, Remote",
        )
    )
    db.commit()
    _resume(
        db,
        user,
        {
            "summary": (
                "Senior Power BI developer / BI team lead with 10.5 years of "
                "experience delivering 40+ dashboards for Brightspeed and Virgin "
                "Media, leading a team of 4 analysts."
            ),
            "skills": (
                "Power BI, DAX, Semantic Models, RLS, Incremental Refresh, "
                "On-premises Data Gateway, Microsoft Fabric, Azure"
            ),
            "experience": (
                "Brightspeed - Senior Power BI Developer (2015-2019): 40+ "
                "dashboards, DAX, semantic models.\n"
                "Virgin Media - BI Team Lead (2020-2025): Fabric and Azure "
                "exposure."
            ),
            "education": "B.Tech in Computer Science - Delhi Technological University (2014)",
            "certifications": "PL-300 - Pursuing, not passed\nDP-700 - In progress, not passed",
        },
    )
    return user, profile


def _fact_row(db, user_id, category, key):
    return (
        db.query(models.AgentKnowledgeFact)
        .filter(
            models.AgentKnowledgeFact.user_id == user_id,
            models.AgentKnowledgeFact.category == category,
            models.AgentKnowledgeFact.key == key,
        )
        .first()
    )


# ---------------------------------------------------------------------------
# Seeding
# ---------------------------------------------------------------------------


def test_seed_derives_facts_with_provenance_and_statuses(db):
    user, _profile_row = _baseline_user(db)
    changed = knowledge.seed_from_profile_and_resume(db, user.id)
    assert changed > 0

    total = knowledge.get_fact(db, user.id, "employment", "total_experience")
    assert total is not None
    assert total.status == FACT_VERIFIED
    # 59 months (2015-01..2019-12) + 67 months (2020-01..2025-08) = 126 = 10.5y
    assert total.value == 10.5
    assert total.display_value == "10.5 years"
    row = _fact_row(db, user.id, "employment", "total_experience")
    provenance = json.loads(row.provenance_json)
    assert provenance["method"] == "computed_from_dates"
    assert provenance["months"] == 126

    full_name = knowledge.get_fact(db, user.id, "personal", "full_name")
    assert full_name.status == FACT_VERIFIED and full_name.value == "Amit Kumar"
    headline = knowledge.get_fact(db, user.id, "personal", "headline")
    assert headline.value == "Senior Power BI Developer / BI Team Lead"

    email = knowledge.get_fact(db, user.id, "contact", "email")
    assert email.status == FACT_VERIFIED and email.value == "amit.kumar@example.com"

    skills = knowledge.get_fact(db, user.id, "skills", "list")
    assert skills.status == FACT_VERIFIED
    assert "DAX" in skills.value
    assert "Microsoft Fabric" in skills.value

    education = knowledge.get_fact(db, user.id, "education", "summary")
    assert education.status == FACT_VERIFIED and "B.Tech" in education.display_value

    team_size = knowledge.get_fact(db, user.id, "employment", "team_size")
    assert team_size.status == FACT_INFERRED and team_size.value == 4
    dashboards = knowledge.get_fact(db, user.id, "employment", "dashboards_delivered")
    assert dashboards.status == FACT_INFERRED and "40+" in dashboards.display_value

    pl300 = knowledge.get_fact(db, user.id, "certifications", "pl_300_status")
    assert pl300 is not None
    assert "not passed" in pl300.display_value.lower()
    assert pl300.value["passed"] is False
    dp700 = knowledge.get_fact(db, user.id, "certifications", "dp_700_status")
    assert dp700.value["passed"] is False

    languages = knowledge.get_fact(db, user.id, "languages", "list")
    assert languages.status == FACT_NEEDS_USER_INPUT

    current_company = knowledge.get_fact(db, user.id, "employment", "current_company")
    assert current_company.status == FACT_NEEDS_USER_INPUT


def test_seed_is_idempotent(db):
    user, _ = _baseline_user(db)
    first = knowledge.seed_from_profile_and_resume(db, user.id)
    assert first > 0
    second = knowledge.seed_from_profile_and_resume(db, user.id)
    assert second == 0


def test_overlapping_roles_are_not_double_counted(db):
    user = _user(db, "overlap@example.com")
    _profile(db, user)
    _role(db, user, "A", "Analyst", date(2020, 1, 1), date(2021, 12, 31))
    _role(db, user, "B", "Analyst", date(2020, 6, 1), date(2021, 6, 30))
    knowledge.seed_from_profile_and_resume(db, user.id)
    total = knowledge.get_fact(db, user.id, "employment", "total_experience")
    # Merged interval 2020-01-01..2021-12-31 = 23 months, not 34.
    assert total.value == 1.9
    assert total.display_value == "1.9 years"


def test_open_ended_role_counts_until_today(db, monkeypatch):
    monkeypatch.setattr(knowledge, "_today", lambda: date(2026, 1, 1))
    user = _user(db, "current-role@example.com")
    _profile(db, user)
    _role(
        db,
        user,
        "Contoso",
        "BI Developer",
        date(2024, 1, 1),
        None,
        current=True,
    )
    knowledge.seed_from_profile_and_resume(db, user.id)
    total = knowledge.get_fact(db, user.id, "employment", "total_experience")
    assert total.value == 2
    assert knowledge.get_fact(db, user.id, "employment", "current_company").display_value == "Contoso"


# ---------------------------------------------------------------------------
# Approval / conflicts
# ---------------------------------------------------------------------------


def test_reseed_keeps_user_approved_fact(db):
    user, _ = _baseline_user(db)
    knowledge.seed_from_profile_and_resume(db, user.id)
    headline = knowledge.get_fact(db, user.id, "personal", "headline")
    approved = knowledge.set_fact_status(
        db, user.id, headline.id, FACT_VERIFIED, user_approval=True
    )
    assert approved.status == FACT_USER_APPROVED
    assert approved.approved_at is not None

    changed = knowledge.seed_from_profile_and_resume(db, user.id)
    assert changed == 0
    again = knowledge.get_fact(db, user.id, "personal", "headline")
    assert again.status == FACT_USER_APPROVED
    assert again.value == "Senior Power BI Developer / BI Team Lead"


def test_changed_source_marks_conflict_instead_of_overwriting(db):
    user, profile = _baseline_user(db)
    knowledge.seed_from_profile_and_resume(db, user.id)
    headline = knowledge.get_fact(db, user.id, "personal", "headline")
    knowledge.set_fact_status(db, user.id, headline.id, FACT_VERIFIED, user_approval=True)

    profile.headline = "BI Manager"
    db.commit()
    changed = knowledge.seed_from_profile_and_resume(db, user.id)
    assert changed >= 1

    conflicting = knowledge.get_fact(db, user.id, "personal", "headline")
    assert conflicting.status == FACT_CONFLICTING
    # The user's approved value is preserved, not silently replaced.
    assert conflicting.value == "Senior Power BI Developer / BI Team Lead"
    assert "employment.total_experience" in knowledge.approved_fact_map(db, user.id)
    assert "personal.headline" not in knowledge.approved_fact_map(db, user.id)

    row = _fact_row(db, user.id, "personal", "headline")
    provenance = json.loads(row.provenance_json)
    assert provenance["conflicts"][0]["conflicting_value"] == "BI Manager"
    assert provenance["conflicts"][0]["approved_value"] == "Senior Power BI Developer / BI Team Lead"

    # Re-approving resolves the conflict.
    resolved = knowledge.set_fact_status(db, user.id, conflicting.id, FACT_USER_APPROVED)
    assert resolved.status == FACT_USER_APPROVED


def test_approved_fact_map_only_contains_usable_non_empty_facts(db):
    user, _ = _baseline_user(db)
    knowledge.seed_from_profile_and_resume(db, user.id)
    facts = knowledge.approved_fact_map(db, user.id)
    assert "employment.total_experience" in facts
    assert facts["employment.total_experience"] == "10.5 years"
    assert "preferences.expected_salary" not in facts  # NEEDS_USER_INPUT placeholder
    assert "certifications.pl_300_status" in facts
    assert all(value.strip() for value in facts.values())


# ---------------------------------------------------------------------------
# Expiry
# ---------------------------------------------------------------------------


def test_expired_fact_reads_as_expired_without_mutating_row(db):
    user, _ = _baseline_user(db)
    knowledge.seed_from_profile_and_resume(db, user.id)
    view = knowledge.get_fact(db, user.id, "employment", "total_experience")
    row = _fact_row(db, user.id, "employment", "total_experience")
    row.expires_at = datetime.now(timezone.utc) - timedelta(days=1)
    db.commit()

    assert knowledge.effective_status(row) == FACT_EXPIRED
    expired = knowledge.get_fact(db, user.id, "employment", "total_experience")
    assert expired.status == FACT_EXPIRED
    expired_ids = {item.id for item in knowledge.list_facts(db, user.id, statuses=[FACT_EXPIRED])}
    assert view.id in expired_ids
    assert "employment.total_experience" not in knowledge.approved_fact_map(db, user.id)
    # The row itself is not mutated by reading through the helper.
    assert _fact_row(db, user.id, "employment", "total_experience").status == FACT_VERIFIED


# ---------------------------------------------------------------------------
# Baseline placeholders
# ---------------------------------------------------------------------------


def test_ensure_baseline_facts_creates_placeholders(db):
    user = _user(db, "baseline@example.com")
    created = knowledge.ensure_baseline_facts(db, user.id)
    assert created == len(BASELINE_KEYS)
    for category, key in BASELINE_KEYS:
        view = knowledge.get_fact(db, user.id, category, key)
        assert view is not None, (category, key)
        assert view.status == FACT_NEEDS_USER_INPUT
        assert view.display_value == ""
    assert knowledge.ensure_baseline_facts(db, user.id) == 0


def test_baseline_does_not_overwrite_approved_value(db):
    user = _user(db, "baseline-approved@example.com")
    view = knowledge.upsert_fact(
        db,
        user.id,
        FactDraft(
            category="preferences",
            key="expected_salary",
            value="18-24 LPA",
            display_value="18-24 LPA",
            status=FACT_VERIFIED,
        ),
    )
    knowledge.set_fact_status(db, user.id, view.id, FACT_VERIFIED, user_approval=True)
    knowledge.ensure_baseline_facts(db, user.id)
    approved = knowledge.get_fact(db, user.id, "preferences", "expected_salary")
    assert approved.status == FACT_USER_APPROVED
    assert approved.display_value == "18-24 LPA"


# ---------------------------------------------------------------------------
# Per-user isolation
# ---------------------------------------------------------------------------


def test_facts_are_isolated_per_user(db):
    first, _ = _baseline_user(db, "first@example.com")
    second = _user(db, "second@example.com")
    knowledge.seed_from_profile_and_resume(db, first.id)

    assert knowledge.get_fact(db, second.id, "employment", "total_experience") is None
    assert knowledge.list_facts(db, second.id) == []
    assert knowledge.approved_fact_map(db, second.id) == {}
    assert knowledge.facts_for_prompt(db, second.id) == ""
    # The owner still sees their own facts.
    assert knowledge.get_fact(db, first.id, "employment", "total_experience") is not None


# ---------------------------------------------------------------------------
# upsert / status / delete / prompt rendering
# ---------------------------------------------------------------------------


def test_upsert_fact_validation_and_delete(db):
    user = _user(db, "upsert@example.com")
    with pytest.raises(ValueError):
        knowledge.upsert_fact(
            db, user.id, FactDraft(category="nonsense", key="x", value="y")
        )
    with pytest.raises(ValueError):
        knowledge.upsert_fact(db, user.id, FactDraft(category="skills", key="", value="y"))

    view = knowledge.upsert_fact(
        db,
        user.id,
        FactDraft(
            category="skills",
            key="dax_proficiency",
            value=4.5,
            display_value="4.5 / 5",
            status=FACT_VERIFIED,
            source_document="profile",
            provenance={"origin": "test"},
        ),
    )
    assert view.value == 4.5
    assert view.status == FACT_VERIFIED
    assert view.source_document == "profile"
    assert view.verified_at is not None

    updated = knowledge.upsert_fact(
        db,
        user.id,
        FactDraft(
            category="skills",
            key="dax_proficiency",
            value=5,
            display_value="5 / 5",
            status=FACT_VERIFIED,
        ),
    )
    assert updated.id == view.id
    assert updated.value == 5

    approved = knowledge.set_fact_status(
        db, user.id, view.id, FACT_VERIFIED, user_approval=True
    )
    assert approved.status == FACT_USER_APPROVED and approved.approved_at is not None

    assert knowledge.delete_fact(db, user.id, view.id) is True
    assert knowledge.get_fact(db, user.id, "skills", "dax_proficiency") is None
    assert knowledge.delete_fact(db, user.id, view.id) is False
    with pytest.raises(ValueError):
        knowledge.set_fact_status(db, user.id, view.id, FACT_VERIFIED)


def test_facts_for_prompt_is_compact_and_hides_secrets(db):
    user = _user(db, "prompt@example.com")
    knowledge.upsert_fact(
        db,
        user.id,
        FactDraft(category="employment", key="total_experience", value=10.5,
                  display_value="10.5 years", status=FACT_VERIFIED),
    )
    knowledge.upsert_fact(
        db,
        user.id,
        FactDraft(category="skills", key="list", value=["Power BI", "DAX"],
                  display_value="Power BI, DAX", status=FACT_VERIFIED),
    )
    knowledge.upsert_fact(
        db,
        user.id,
        FactDraft(category="preferences", key="api_key", value="sk-super-secret-value",
                  display_value="sk-super-secret-value", status=FACT_VERIFIED),
    )
    knowledge.upsert_fact(
        db,
        user.id,
        FactDraft(category="preferences", key="expected_salary", value=None,
                  display_value="", status=FACT_NEEDS_USER_INPUT),
    )
    text = knowledge.facts_for_prompt(db, user.id)
    assert len(text) <= 4000
    assert "employment.total_experience" in text
    assert "10.5 years" in text
    assert "api_key" not in text
    assert "sk-super" not in text
    assert "expected_salary" not in text
    assert "None" not in text


def test_seed_with_empty_profile_creates_placeholders_only(db):
    user = _user(db, "empty@example.com")
    knowledge.seed_from_profile_and_resume(db, user.id)
    total = knowledge.get_fact(db, user.id, "employment", "total_experience")
    assert total.status == FACT_NEEDS_USER_INPUT
    assert knowledge.get_fact(db, user.id, "personal", "full_name").status == FACT_NEEDS_USER_INPUT
    assert knowledge.get_fact(db, user.id, "skills", "list").status == FACT_NEEDS_USER_INPUT
    # Account email is structured account data, so it is available (not invented).
    assert knowledge.get_fact(db, user.id, "contact", "email").value == "empty@example.com"


def test_seed_uses_resume_sections_when_profile_is_thin(db):
    user = _user(db, "resume-only@example.com")
    _profile(db, user, full_name="Resume Only", headline="", bio_summary="")
    _resume(
        db,
        user,
        {
            "summary": "BI consultant with 7+ years of Power BI delivery.",
            "skills": "Power BI, DAX, SQL, Fabric",
            "education": "B.Sc in Statistics - Delhi University (2016)",
        },
    )
    knowledge.seed_from_profile_and_resume(db, user.id)
    summary = knowledge.get_fact(db, user.id, "personal", "summary")
    assert summary.status == FACT_VERIFIED
    assert "7+" in summary.value or "Power BI" in summary.value
    skills = knowledge.get_fact(db, user.id, "skills", "list")
    assert "Fabric" in skills.value
    degree = knowledge.get_fact(db, user.id, "education", "highest_degree")
    assert "B.Sc" in degree.display_value
