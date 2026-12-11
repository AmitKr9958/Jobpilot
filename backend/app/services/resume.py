"""Resume + cover-letter + company services."""

from __future__ import annotations

import io
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import desc
from sqlalchemy.orm import Session

from .. import models, schemas
from ..config import settings


def resume_list_by_user(db: Session, user_id: int, is_master: Optional[bool] = None) -> List[models.Resume]:
    q = db.query(models.Resume).filter(models.Resume.user_id == user_id, models.Resume.is_deleted != True)  # noqa: E712
    if is_master is not None:
        q = q.filter(models.Resume.is_master == is_master)
    return q.order_by(models.Resume.is_master.desc(), models.Resume.created_at.desc()).all()


def resume_create(db: Session, user_id: int, obj_in: schemas.ResumeCreate) -> models.Resume:
    r = models.Resume(user_id=user_id, **obj_in.model_dump())
    db.add(r)
    db.flush()
    return r


def resume_generate_version(db: Session, **kwargs) -> models.ResumeVersion:
    obj = models.ResumeVersion(resume_id=kwargs.pop("resume_id"), **kwargs)
    db.add(obj)
    return obj


def cover_letter_get_by_user_and_job(db: Session, user_id: int, job_id: int) -> Optional[models.CoverLetter]:
    return (
        db.query(models.CoverLetter)
        .filter(
            models.CoverLetter.user_id == user_id,
            models.CoverLetter.job_id == job_id,
            models.CoverLetter.is_deleted != True,  # noqa: E712
        )
        .first()
    )


def cover_letter_upsert(db: Session, user_id: int, job_id: int, obj_in: schemas.CoverLetterCreate) -> models.CoverLetter:
    cl = cover_letter_get_by_user_and_job(db, user_id, job_id)
    if cl is None:
        cl = models.CoverLetter(user_id=user_id, job_id=job_id)
        db.add(cl)
    for field, value in obj_in.model_dump(exclude_none=True).items():
        setattr(cl, field, value)
    return cl


def company_list(db: Session, page: int = 1, page_size: int = 50) -> Tuple[List[models.Company], int]:
    q = db.query(models.Company).filter(models.Company.is_deleted != True)  # noqa: E712
    total = q.count()
    return q.offset((page - 1) * page_size).limit(page_size).all(), total


def company_get_by_name(db: Session, name: str) -> Optional[models.Company]:
    return db.query(models.Company).filter(models.Company.name == name, models.Company.is_deleted != True).first()  # noqa: E712


def company_upsert(db: Session, name: str, obj_in: schemas.CompanyUpdate) -> models.Company:
    c = company_get_by_name(db, name)
    if c is None:
        c = models.Company(name=name)
        db.add(c)
    for field, value in obj_in.model_dump(exclude_none=True).items():
        setattr(c, field, value)
    return c


# ---------------------------------------------------------------------------
# Resume parsing (PDF / DOCX / TXT) — purely in-memory
# ---------------------------------------------------------------------------
def parse_resume_bytes(data: bytes, file_type: str) -> dict:
    """Parse raw resume bytes in memory (no plaintext temp files written)."""
    ext = (file_type or "").lower().lstrip(".")
    text = ""
    if ext == "pdf":
        try:
            import pdfplumber

            with pdfplumber.open(io.BytesIO(data)) as pdf:
                text = "\n".join((page.extract_text() or "") for page in pdf.pages)
        except Exception:
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(data))
            text = "\n".join(page.extract_text() or "" for page in reader.pages)
    elif ext == "docx":
        import docx

        doc = docx.Document(io.BytesIO(data))
        parts = [p.text for p in doc.paragraphs if p.text]
        for table in doc.tables:
            for row in table.rows:
                row_txt = " | ".join(c.text.strip() for c in row.cells if c.text.strip())
                if row_txt:
                    parts.append(row_txt)
        text = "\n".join(parts)
    elif ext == "txt":
        text = data.decode("utf-8-sig", errors="replace")
    else:
        raise ValueError(f"Unsupported resume file type: {ext}")

    try:
        from .resume_parser_v2 import parse_resume_text

        parsed = parse_resume_text(text)
        parsed["extraction_method"] = "heuristic_v2"
    except Exception:
        # Do not silently degrade to the legacy string-list shape: it crashes
        # GET /sections. Let the caller surface the parse failure (the upload
        # route maps it to a 422) instead of persisting unusable sections.
        raise
    parsed["raw_word_count"] = len(re.findall(r"\S+", text))
    return parsed


def parse_resume(file_path: str, file_type: str) -> dict:
    """Parse a resume file from disk and return structured dict."""
    path = Path(file_path)
    if not path.exists():
        raise ValueError(f"Resume file not found: {path}")
    ext = file_type if file_type else path.suffix.lower().lstrip(".")
    return parse_resume_bytes(path.read_bytes(), ext)


_HEADING_ALIASES = {
    "summary": {"summary", "professional summary", "executive summary", "about", "about me", "profile", "career summary", "objective"},
    "skills": {"skills", "technical skills", "core skills", "key skills", "core competencies", "competencies", "technologies", "tech stack", "proficient in", "tools"},
    "experience": {"experience", "work experience", "professional experience", "employment", "employment history", "career history", "jobs", "work history", "professional background", "relevant experience"},
    "education": {"education", "education and qualifications", "academic", "academic background", "qualifications", "degree", "academic credentials", "educational background"},
    "certifications": {"certifications", "certificates", "licenses", "licenses and certifications", "credentials", "certification", "professional certifications"},
    "projects": {"projects", "key projects", "selected projects", "personal projects", "academic projects"},
    "awards": {"awards", "honors", "honours", "achievements", "awards and honors", "awards and honours", "recognitions", "accomplishments"},
    "languages": {"languages", "language", "languages known", "language proficiency"},
    "publications": {"publications", "papers", "research", "research publications", "articles", "presentations"},
}


def _normalize_heading(text: str) -> str:
    """Lowercase, drop parentheticals and punctuation, keep word structure."""
    norm = (text or "").strip().lower()
    norm = re.sub(r"\([^)]*\)", " ", norm)
    norm = re.sub(r"[^a-z0-9&/,+| ]+", " ", norm)
    return re.sub(r"\s+", " ", norm).strip()


def _match_heading(raw_line: str) -> Tuple[Optional[str], str]:
    """Return (section_name, inline_remainder) when raw_line is a known heading.

    Headings that carry a parenthetical or additional sections are tolerated
    (``EXPERIENCE & PROJECTS``, ``WORK EXPERIENCE (DETAILS)``,
    ``EMPLOYMENT / PROJECTS``) without merging unrelated sections: each
    ``&`` / ``/`` / ``and`` separated segment must itself be a known alias, and
    the first recognised segment wins.
    """
    cleaned = re.sub(r"^[#*\-\s]+", "", raw_line).strip()
    inline = ""
    if ":" in cleaned:
        left, right = cleaned.split(":", 1)
        heading, inline = left.strip(), right.strip()
    else:
        heading = cleaned
    norm = _normalize_heading(heading)
    if not norm:
        return None, ""
    for sec, aliases in _HEADING_ALIASES.items():
        if norm in aliases:
            return sec, inline
    segments = [
        seg.strip()
        for seg in re.split(r"\s*(?:[&/,+|]|\band\b|\bor\b)\s*", norm)
        if seg.strip()
    ]
    if len(segments) > 1:
        for segment in segments:
            for sec, aliases in _HEADING_ALIASES.items():
                if segment in aliases:
                    return sec, inline
    # Trailing qualifier words: "WORK EXPERIENCE DETAILS".
    words = norm.split()
    for drop in ("details", "detail", "overview", "section", "information", "info"):
        trimmed = " ".join(word for word in words if word != drop)
        if trimmed and trimmed != norm:
            for sec, aliases in _HEADING_ALIASES.items():
                if trimmed in aliases:
                    return sec, inline
    return None, ""


def _split_skills(text: str) -> List[str]:
    items = re.split(r"[,;|\n•·▪◦]+", text)
    cleaned: List[str] = []
    seen: set[str] = set()
    for raw in items:
        item = re.sub(r"^[\-\*\s]+", "", raw).strip()
        if not item or len(item) > 80:
            continue
        low = item.lower()
        if low not in seen:
            seen.add(low)
            cleaned.append(item)
    return cleaned[:50]


def _extract_sections(text: str) -> dict:
    """Heuristic extraction of resume sections from raw text."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    sections: Dict[str, Any] = {
        "full_name": "",
        "email": "",
        "phone": "",
        "headline": "",
        "summary": "",
        "skills": [],
        "experience": [],
        "education": [],
        "certifications": [],
    }

    current_section: Optional[str] = None
    summary_buf: List[str] = []
    skill_buf: List[str] = []
    exp_buf: List[str] = []
    edu_buf: List[str] = []
    cert_buf: List[str] = []

    for idx, raw_line in enumerate(lines):
        low = raw_line.lower()
        sec, inline = _match_heading(raw_line)
        if sec is not None:
            current_section = sec
            if inline:
                if sec == "summary":
                    summary_buf.append(inline)
                elif sec == "skills":
                    skill_buf.append(inline)
                elif sec == "experience":
                    exp_buf.append(inline)
                elif sec == "education":
                    edu_buf.append(inline)
                elif sec == "certifications":
                    cert_buf.append(inline)
            continue

        if not sections["email"] and "@" in low:
            m = re.search(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", raw_line)
            if m:
                sections["email"] = m.group(0)

        if not sections["phone"] and ("+" in low or re.search(r"\d{3}[\s-]\d{3}[\s-]\d{4}", low)):
            m = re.search(r"[+]?[\d\s\-().]{7,20}", raw_line)
            if m and len(re.sub(r"\D", "", m.group(0))) >= 7:
                sections["phone"] = m.group(0).strip()

        if current_section is None:
            if not sections["full_name"] and "@" not in low and len(raw_line) < 80 and not raw_line.startswith(("#", "-", "*", "|", "http", "www")):
                sections["full_name"] = raw_line
                continue
            if (
                sections["full_name"]
                and idx == 1
                and not sections["headline"]
                and "@" not in low
                and len(raw_line) < 120
                and not re.search(r"\d{3}[\s-]\d{3}[\s-]\d{4}", low)
                and not re.fullmatch(r"[\d\s\-+().]{7,20}", low)
            ):
                sections["headline"] = raw_line
                continue
            # Also handle inline "Headline: ..." in header block
            if not sections["headline"] and low.startswith("headline:"):
                sections["headline"] = raw_line.split(":", 1)[1].strip()
                continue

        if current_section == "summary":
            summary_buf.append(raw_line)
        elif current_section == "skills":
            skill_buf.append(raw_line)
        elif current_section == "experience":
            exp_buf.append(raw_line)
        elif current_section == "education":
            edu_buf.append(raw_line)
        elif current_section == "certifications":
            cert_buf.append(raw_line)

    if summary_buf:
        sections["summary"] = " ".join(summary_buf)
    if skill_buf:
        sections["skills"] = _split_skills("\n".join(skill_buf))
    if exp_buf:
        # Always persist structured dicts; the legacy single joined string
        # shape breaks GET /sections' total-experience calculation.
        try:
            from .resume_parser_v2 import parse_education, parse_employment

            sections["experience"] = parse_employment(exp_buf)["experience"]
            sections["education"] = parse_education(edu_buf) if edu_buf else []
        except Exception:
            sections["experience"] = []
            sections["education"] = []
    elif edu_buf:
        from .resume_parser_v2 import parse_education

        sections["education"] = parse_education(edu_buf)
    if cert_buf:
        sections["certifications"] = [" ".join(cert_buf)]

    return sections


def compose_master_profile(user_id: int) -> dict:
    """Compose the master profile from structured tables."""
    db = Session.object_session()
    if db is None:
        from ..db import session as db_session
        db = next(db_session.get_db())()

    profile = db.query(models.UserProfile).filter(
        models.UserProfile.user_id == user_id,
        models.UserProfile.is_deleted != True,  # noqa: E712
    ).first()

    work = db.query(models.WorkExperience).filter(
        models.WorkExperience.user_id == user_id,
        models.WorkExperience.is_deleted != True,  # noqa: E712
    ).order_by(desc(models.WorkExperience.start_date)).all()

    education = db.query(models.Education).filter(
        models.Education.user_id == user_id,
        models.Education.is_deleted != True,  # noqa: E712
    ).order_by(desc(models.Education.end_date)).all()

    skills = db.query(models.Skill).filter(
        models.Skill.user_id == user_id,
        models.Skill.is_deleted != True,  # noqa: E712
    ).order_by(models.Skill.name).all()

    certifications = db.query(models.Certification).filter(
        models.Certification.user_id == user_id,
        models.Certification.is_deleted != True,  # noqa: E712
    ).order_by(models.Certification.name).all()

    return {
        "full_name": profile.full_name if profile else None,
        "headline": profile.headline if profile else None,
        "location": profile.location if profile else None,
        "skills": [s.name for s in skills],
        "experience": [f"{w.company} - {w.designation} ({w.start_date or ''}~{w.end_date or 'present'})" for w in work],
        "education": [f"{e.school} - {e.degree} ({e.field_of_study or ''})" for e in education],
        "certifications": [f"{c.name} ({c.issuer or ''})" for c in certifications],
    }
