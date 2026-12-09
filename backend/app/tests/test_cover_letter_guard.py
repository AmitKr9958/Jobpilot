"""Regression tests for cover-letter factual accuracy."""

from __future__ import annotations

from backend.app.services.ai import (
    _format_cover_letter_prompt,
    _template_cover_letter,
    cover_letter_factual_violations,
)

SENIOR_PROFILE = {
    "full_name": "Aarav Sharma",
    "headline": "Senior Power BI Developer",
    "location": "Noida, India",
    "relevant_experience_years": 7,
    "skills": [{"name": "Power BI"}, {"name": "DAX"}, {"name": "SQL"}],
    "work_experience": [
        {"designation": "Senior Power BI Developer", "company": "Contoso Analytics Pvt Ltd"}
    ],
    "education": [{"degree": "B.Tech in Computer Science", "school": "Delhi Technological University"}],
    "certifications": [{"name": "Microsoft Certified: Power BI Data Analyst Associate"}],
}


def test_prompt_contains_verified_facts_and_anti_fabrication_rules():
    prompt = _format_cover_letter_prompt(
        "Graduate Recruitment Analyst",
        "Graduate programme for recent graduates.",
        "Canonical",
        SENIOR_PROFILE,
    )
    assert "Senior Power BI Developer" in prompt
    assert "Contoso Analytics Pvt Ltd" in prompt
    assert "B.Tech in Computer Science" in prompt
    assert "NEVER describe the candidate as a recent graduate" in prompt
    assert "actual seniority" in prompt


def test_guard_blocks_first_person_graduate_claims():
    letter = (
        "Dear Hiring Team,\n\nAs a recent graduate with a Bachelor's degree, I am excited to apply "
        "for the Graduate Recruitment Analyst role.\n\nSincerely,\nAarav"
    )
    violations = cover_letter_factual_violations(letter, SENIOR_PROFILE)
    assert violations, "expected fabricated seniority to be flagged"


def test_guard_allows_job_titles_containing_graduate():
    letter = (
        "Dear Hiring Team,\n\nI am writing to apply for the Graduate Recruitment Analyst position at "
        "Canonical. As a Senior Power BI Developer with 7 years of experience, I bring verified "
        "Power BI, DAX and SQL expertise.\n\nSincerely,\nAarav Sharma"
    )
    assert cover_letter_factual_violations(letter, SENIOR_PROFILE) == []


def test_template_fallback_is_factual():
    letter = _template_cover_letter("Graduate Recruitment Analyst", "Desc", SENIOR_PROFILE)
    assert "Senior Power BI Developer" in letter
    assert "7 years of experience" in letter
    assert "recent graduate" not in letter.lower()
