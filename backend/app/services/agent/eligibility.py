"""Explainable eligibility and match scoring for the autonomous agent.

The score is deterministic and every point is attributable, matching the spec's
requirement for an explainable job-match score. Eligibility (a hard gate) is
separate from the score: a role can score 55 and still be ineligible because it
is outside the approved locations.
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from ... import models

TARGET_TITLE_KEYWORDS = [
    "power bi",
    "business intelligence",
    "bi lead",
    "bi manager",
    "bi developer",
    "analytics manager",
    "data and reporting",
    "reporting manager",
    "fabric analytics",
    "analytics engineer",
    "bi analyst",
    "data analyst",
    "reporting analyst",
    "assistant manager",
]

DEFAULT_LOCATIONS = [
    "delhi",
    "ncr",
    "gurgaon",
    "gurugram",
    "noida",
    "faridabad",
    "ghaziabad",
    "greater noida",
    "remote",
]

_REMOTE_WORDS = {"remote", "work from home", "wfh", "anywhere", "hybrid"}
_STOPWORDS = {
    "and", "or", "the", "a", "an", "with", "for", "to", "of", "in", "on", "at",
    "experience", "years", "year", "strong", "good", "excellent", "required",
    "requirements", "responsibilities", "candidate", "role", "job", "work",
}


def _text(value: Optional[str]) -> str:
    return (value or "").strip()


def _tokens(value: str) -> set[str]:
    return {
        token
        for token in re.split(r"[^a-z0-9+#]+", value.lower())
        if token and len(token) > 1 and token not in _STOPWORDS
    }


def _split_csv(value: Optional[str]) -> List[str]:
    return [part.strip() for part in re.split(r"[,;\n]", value or "") if part.strip()]


def target_titles(prefs: Optional[models.CandidatePreferences]) -> List[str]:
    configured = _split_csv(getattr(prefs, "target_designations", "") or "")
    return configured or TARGET_TITLE_KEYWORDS


def preferred_locations(prefs: Optional[models.CandidatePreferences]) -> List[str]:
    configured = _split_csv(getattr(prefs, "preferred_locations", "") or "")
    return [loc.lower() for loc in configured] if configured else DEFAULT_LOCATIONS


def candidate_skills(db: Session, user_id: int) -> List[str]:
    rows = (
        db.query(models.Skill)
        .filter(models.Skill.user_id == user_id, models.Skill.is_deleted != True)  # noqa: E712
        .all()
    )
    return [row.name for row in rows if getattr(row, "name", None)]


def _title_match(title: str, targets: List[str]) -> Tuple[float, str]:
    title_lower = title.lower()
    if not title_lower:
        return 0.0, "no job title"
    for target in targets:
        target_lower = target.lower().strip()
        if target_lower and (target_lower in title_lower or title_lower in target_lower):
            return 1.0, f"title matches target role '{target}'"
    for keyword in TARGET_TITLE_KEYWORDS:
        if keyword in title_lower:
            return 0.85, f"title contains relevant keyword '{keyword}'"
    title_tokens = _tokens(title)
    overlap = title_tokens & _tokens(" ".join(targets))
    if overlap:
        return 0.5, f"partial title overlap: {', '.join(sorted(overlap)[:4])}"
    return 0.0, "title is outside the approved target roles"


def _location_match(job_location: str, prefs) -> Tuple[float, str]:
    location = _text(job_location).lower()
    prefs_obj = prefs
    remote_ok = bool(getattr(prefs_obj, "remote_allowed", True))
    if not location:
        return 0.6, "job location not listed"
    if any(word in location for word in _REMOTE_WORDS):
        if remote_ok:
            return 1.0, "remote/hybrid role and remote work is allowed"
        return 0.0, "remote role but remote work is disabled in preferences"
    for preferred in preferred_locations(prefs):
        if preferred and preferred in location:
            return 1.0, f"location matches preference '{preferred}'"
    return 0.2, f"location '{job_location}' is outside the preferred locations"


def _salary_signal(job: models.AgentJob, prefs) -> Tuple[float, str]:
    raw = _text(job.salary_range)
    expected_min = getattr(prefs, "min_salary", None)
    if not raw:
        return 0.5, "salary not stated"
    numbers = [int(n) for n in re.findall(r"\d{4,9}", raw.replace(",", ""))]
    if not numbers or not expected_min:
        return 0.5, f"salary range listed: {raw}"
    best = max(numbers)
    if best < expected_min:
        return 0.0, f"top of stated range ({best}) is below expected minimum ({expected_min})"
    return 1.0, f"salary range overlaps expectations ({raw})"


def _skills_overlap(description: str, skills: List[str]) -> Tuple[float, List[str], List[str]]:
    desc_tokens = _tokens(description)
    skill_map = {skill: _tokens(skill) for skill in skills}
    matched: List[str] = []
    for skill, tokens in skill_map.items():
        if tokens and tokens <= desc_tokens:
            matched.append(skill)
    missing_keywords = [
        kw
        for kw in ("fabric", "azure", "sql", "dax", "power query", "snowflake", "databricks")
        if kw in desc_tokens and not any(kw in skill.lower() for skill in skills)
    ]
    if not desc_tokens:
        return 0.5, matched, missing_keywords
    ratio = len(matched) / max(len(skill_map), 1)
    return min(1.0, ratio * 2.5), matched, missing_keywords


def evaluate(
    db: Session,
    user_id: int,
    job: models.AgentJob,
    *,
    prefs: Optional[models.CandidatePreferences] = None,
    profile: Optional[models.UserProfile] = None,
) -> Dict[str, Any]:
    """Return {score, eligible, blockers, reasons, missing_skills, title, location}."""
    if prefs is None:
        prefs = (
            db.query(models.CandidatePreferences)
            .filter(
                models.CandidatePreferences.user_id == user_id,
                models.CandidatePreferences.is_deleted != True,  # noqa: E712
            )
            .first()
        )
    if profile is None:
        profile = (
            db.query(models.UserProfile)
            .filter(
                models.UserProfile.user_id == user_id,
                models.UserProfile.is_deleted != True,  # noqa: E712
            )
            .first()
        )
    skills = candidate_skills(db, user_id)

    title = _text(job.title)
    title_score, title_reason = _title_match(title, target_titles(prefs))
    location_score, location_reason = _location_match(job.location or "", prefs)
    salary_score, salary_reason = _salary_signal(job, prefs)
    skills_score, matched_skills, missing_skills = _skills_overlap(
        f"{job.description or ''} {job.title or ''}", skills
    )

    years = getattr(profile, "total_experience_years", None)
    experience_score = 0.6
    experience_reason = "experience requirement not stated"
    desc = _text(job.description)
    req_years = re.findall(r"(\d{1,2})\s*\+?\s*(?:to|-|–)?\s*(\d{1,2})?\s*\+?\s*years?", desc.lower())
    if req_years and years:
        low = int(req_years[0][0])
        high = int(req_years[0][1]) if req_years[0][1] else low + 2
        if years >= low:
            experience_score = 1.0
            experience_reason = f"{years} years experience meets the stated {low}-{high} year requirement"
        elif years + 1 >= low:
            experience_score = 0.6
            experience_reason = f"{years} years is slightly below the stated {low}-{high} years (allowed)"
        else:
            experience_score = 0.15
            experience_reason = f"{years} years is well below the stated {low}-{high} years"

    score = round(
        40 * title_score
        + 20 * location_score
        + 20 * skills_score
        + 15 * experience_score
        + 5 * salary_score
    )
    score = max(0, min(100, score))

    blockers: List[str] = []
    if title_score == 0:
        blockers.append("Job title is outside the approved target roles")
    if location_score == 0 and "remote" in (job.location or "").lower():
        blockers.append("Remote role but remote work is disabled in preferences")
    elif location_score < 0.2:
        blockers.append("Job location is outside the preferred locations")

    reasons = [title_reason, location_reason, experience_reason, salary_reason]
    if matched_skills:
        reasons.append("Matched skills: " + ", ".join(matched_skills[:8]))
    if missing_skills:
        reasons.append("Job asks for: " + ", ".join(missing_skills[:6]))
    if job.priority and job.priority <= 2:
        reasons.append("High application priority")

    return {
        "score": score,
        "eligible": not blockers,
        "blockers": blockers,
        "reasons": reasons,
        "missing_skills": missing_skills,
        "matched_skills": matched_skills,
        "years_experience": years,
        "title": title,
        "location": job.location,
    }


def apply_evaluation(db: Session, job: models.AgentJob, result: Dict[str, Any]) -> None:
    job.match_score = float(result["score"])
    job.match_reason = json.dumps(
        {
            "score": result["score"],
            "eligible": result["eligible"],
            "reasons": result["reasons"],
            "blockers": result["blockers"],
            "missing_skills": result["missing_skills"],
        },
        ensure_ascii=False,
    )[:8000]
    db.flush()
