"""Structured résumé comparison + factual consistency warnings.

Compares the *extracted sections* of two résumés owned by the same user and
flags potentially fabricated changes (new employer, title, degree,
certification, skill/technology, invented numbers, changed dates).

This is a text/section comparison, not a claim of pixel-accurate document diff.
Warnings are advisory: nothing is auto-accepted.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any

from sqlalchemy.orm import Session

from .. import models

YEARS_RE = re.compile(r"\b(19|20)\d{2}\b")
NUMBERS_RE = re.compile(r"\b\d+(?:\.\d+)?%?\b")

FACT_SECTIONS = {
    "experience": "employer/title",
    "education": "degree",
    "certifications": "certification",
    "skills": "skill",
}


@dataclass
class SectionDiff:
    section: str
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    modified: list[str] = field(default_factory=list)


def _owned_sections(db: Session, user_id: int, resume_id: int) -> dict[str, list[str]]:
    resume = (
        db.query(models.Resume)
        .filter(
            models.Resume.id == resume_id,
            models.Resume.user_id == user_id,
            models.Resume.is_deleted != True,  # noqa: E712
        )
        .first()
    )
    if resume is None:
        raise LookupError("Resume not found")
    rows = (
        db.query(models.ResumeSection)
        .filter(
            models.ResumeSection.resume_id == resume_id,
            models.ResumeSection.is_deleted != True,  # noqa: E712
        )
        .order_by(models.ResumeSection.order_index)
        .all()
    )
    sections: dict[str, list[str]] = {}
    for row in rows:
        try:
            parsed = json.loads(row.content)
        except (TypeError, ValueError):
            parsed = row.content
        sections[row.section_type] = _flatten(parsed)
    return sections


def _flatten(value: Any) -> list[str]:
    out: list[str] = []

    def walk(node: Any) -> None:
        if node is None:
            return
        if isinstance(node, str):
            text = node.strip()
            if text:
                out.extend(line.strip() for line in text.splitlines() if line.strip())
            return
        if isinstance(node, (int, float)):
            out.append(str(node))
            return
        if isinstance(node, dict):
            for item in node.values():
                walk(item)
            return
        if isinstance(node, (list, tuple)):
            for item in node:
                walk(item)

    walk(value)
    return out


def _diff_lines(left: list[str], right: list[str]) -> SectionDiff:
    diff = SectionDiff(section="")
    matcher = SequenceMatcher(a=left, b=right, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        if tag == "insert":
            diff.added.extend(right[j1:j2])
        elif tag == "delete":
            diff.removed.extend(left[i1:i2])
        elif tag == "replace":
            diff.removed.extend(left[i1:i2])
            diff.added.extend(right[j1:j2])
            if i2 - i1 == 1 and j2 - j1 == 1:
                diff.modified.append(f"{left[i1]} -> {right[j1]}")
    return diff


def _facts(section: str, lines: list[str]) -> set[str]:
    tokens: set[str] = set()
    for line in lines:
        if section == "skills":
            tokens.update(part.strip().lower() for part in re.split(r"[,;]", line) if part.strip())
        elif section in {"experience", "education", "certifications"}:
            tokens.update(part.strip().lower() for part in re.split(r"[,|;]", line) if len(part.strip()) > 2)
    return tokens


def compare_resumes(db: Session, user_id: int, resume_a: int, resume_b: int) -> dict[str, Any]:
    left = _owned_sections(db, user_id, resume_a)
    right = _owned_sections(db, user_id, resume_b)
    return compare_section_maps(left, right, resume_a=resume_a, resume_b=resume_b)


_SECTION_ALIASES = {
    "technical_skills": "skills",
    "tech_skills": "skills",
    "core_skills": "skills",
    "work_experience": "experience",
    "employment": "experience",
    "employment_history": "experience",
}


def version_sections(version: Any) -> dict[str, list[str]]:
    """Flatten a stored tailored ``ResumeVersion`` into comparable sections.

    A version stores the AI/deterministic output as JSON (``content_json``) or
    plain text (``content``). Section keys are normalised onto the same names the
    master résumé uses so the diff is apples-to-apples.
    """
    raw = getattr(version, "content_json", None) or getattr(version, "content", None)
    parsed: Any = raw
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except (TypeError, ValueError):
            parsed = raw
    sections: dict[str, list[str]] = {}
    if isinstance(parsed, dict):
        for key, value in parsed.items():
            name = _SECTION_ALIASES.get(str(key).strip().lower(), str(key).strip().lower())
            lines = _flatten(value)
            if lines:
                sections[name] = sections.get(name, []) + lines
    else:
        lines = _flatten(parsed)
        if lines:
            sections["summary"] = lines
    return sections


def compare_resume_to_version(
    db: Session, user_id: int, resume_id: int, version: Any
) -> dict[str, Any]:
    """Compare the master résumé against one of its generated tailored versions."""
    left = _owned_sections(db, user_id, resume_id)
    right = version_sections(version)
    result = compare_section_maps(left, right, resume_a=resume_id, resume_b=resume_id)
    result["version_id"] = getattr(version, "id", None)
    result["version_name"] = getattr(version, "version_name", None)
    result["compared_to"] = "tailored_version"
    result["generated_from_job_id"] = getattr(version, "generated_from_job_id", None)
    return result


def compare_section_maps(
    left: dict[str, list[str]],
    right: dict[str, list[str]],
    *,
    resume_a: int,
    resume_b: int,
) -> dict[str, Any]:
    diffs: list[SectionDiff] = []
    for section in sorted(set(left) | set(right)):
        diff = _diff_lines(left.get(section, []), right.get(section, []))
        diff.section = section
        if diff.added or diff.removed or diff.modified:
            diffs.append(diff)

    warnings: list[dict[str, str]] = []
    all_added = " ".join(text for diff in diffs for text in diff.added)
    all_removed = " ".join(text for diff in diffs for text in diff.removed)

    for section, label in FACT_SECTIONS.items():
        source_facts = _facts(section, left.get(section, []))
        target_facts = _facts(section, right.get(section, []))
        for fact in sorted(target_facts - source_facts):
            warnings.append({
                "type": f"added_{label.replace('/', '_')}",
                "severity": "high",
                "detail": f"New {label} not present in the original {section} section: {fact[:160]}",
            })

    new_numbers = set(NUMBERS_RE.findall(all_added)) - set(NUMBERS_RE.findall(all_removed))
    for number in sorted(new_numbers):
        warnings.append({
            "type": "new_numeric_claim",
            "severity": "high",
            "detail": f"Numeric claim {number!r} appears only in the modified résumé; verify it is factual.",
        })

    dates_added = set(YEARS_RE.findall(all_added)) - set(YEARS_RE.findall(all_removed))
    for year in sorted(dates_added):
        warnings.append({
            "type": "new_date",
            "severity": "medium",
            "detail": f"Year {year} appears only in the modified résumé; verify employment/education dates.",
        })

    summary = {
        "sections_changed": len(diffs),
        "added": sum(len(d.added) for d in diffs),
        "removed": sum(len(d.removed) for d in diffs),
        "modified": sum(len(d.modified) for d in diffs),
        "warnings": len(warnings),
    }
    return {
        "resume_a_id": resume_a,
        "resume_b_id": resume_b,
        "sections": [
            {"section": d.section, "added": d.added, "removed": d.removed, "modified": d.modified}
            for d in diffs
        ],
        "warnings": warnings,
        "summary": summary,
        "note": (
            "Section-level text comparison. Warnings are advisory and must be reviewed "
            "by the candidate; nothing is auto-accepted and the original résumé is never modified."
        ),
    }
