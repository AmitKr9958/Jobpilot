"""Jobs discovery + matching service (the heart of the agent)."""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import and_, desc, func, or_
from sqlalchemy.orm import Session, joinedload

from .. import models, schemas
from ..config import settings
from ..services.match import compute_match, upsert_match

logger = logging.getLogger("jobpilot.pro")


def list_all(db: Session, page: int = 1, page_size: int = 50) -> Tuple[List[models.Job], int]:
    q = (
        db.query(models.Job)
        .options(joinedload(models.Job.company))
        .filter(models.Job.is_deleted != True)  # noqa: E712
        .order_by(desc(models.Job.posted_date))
    )
    total = db.query(models.Job).filter(models.Job.is_deleted != True).count()  # noqa: E712
    return q.offset((page - 1) * page_size).limit(page_size).all(), total


def get_by_id(db: Session, job_id: int) -> Optional[models.Job]:
    return db.query(models.Job).filter(models.Job.id == job_id, models.Job.is_deleted != True).first()  # noqa: E712


def get_by_url(db: Session, url: str) -> Optional[models.Job]:
    return db.query(models.Job).filter(models.Job.url == url, models.Job.is_deleted != True).first()  # noqa: E712


def get_by_source_extern(db: Session, source: str, extern_id: str) -> Optional[models.Job]:
    return (
        db.query(models.Job)
        .filter(models.Job.source == source, models.Job.extern_id == extern_id)
        .first()
    )


def get_active(db: Session) -> List[models.Job]:
    return db.query(models.Job).filter(models.Job.is_deleted != True, models.Job.job_status == "active").all()  # noqa: E712


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


_SEARCH_TEXT_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _search_tokens(value: Any) -> set[str]:
    """Lowercase whole tokens, with the common PowerBI spelling normalised."""
    text = str(value or "").lower()
    text = re.sub(r"\bpowerbi\b", "power bi", text)
    return set(_SEARCH_TEXT_TOKEN_RE.findall(text))


def _job_matches_terms(job: models.Job, terms: list[str]) -> bool:
    tokens = (
        _search_tokens(job.title)
        | _search_tokens(job.job_description)
        | _search_tokens(job.company.name if job.company is not None else None)
    )
    return all(term in tokens for term in terms)


def _resolve_company(db: Session, company_id: Optional[int], company_name: Optional[str]) -> Optional[int]:
    if company_id is not None:
        c = db.query(models.Company).filter(models.Company.id == company_id, models.Company.is_deleted != True).first()  # noqa: E712
        if c:
            return c.id
        return None
    if company_name:
        normalized = company_name.strip().lower()
        c = db.query(models.Company).filter(func.lower(models.Company.name) == normalized).first()
        if c:
            if getattr(c, "is_deleted", False):
                c.is_deleted = False
                c.deleted_at = None
            return c.id
    return None


def create(db: Session, payload: schemas.JobCreate) -> models.Job:
    company_id = _resolve_company(db, payload.company_id, payload.company_name)
    job = models.Job(
        extern_id=payload.extern_id,
        company_id=company_id,
        source=payload.source,
        title=payload.title,
        location=payload.location,
        remote_allowed=payload.remote_allowed,
        employment_type=payload.employment_type,
        salary_range=payload.salary_range,
        experience_min=payload.experience_min,
        experience_max=payload.experience_max,
        seniority=payload.seniority,
        job_description=payload.job_description,
        url=payload.url,
        career_url=payload.career_url,
        posted_date=_to_date(payload.posted_date),
        expires_date=_to_date(payload.expires_date),
        job_status=payload.job_status,
    )
    db.add(job)
    db.flush()  # ensure the autoincrement id is populated for the response model
    return job


def _to_date(s: Optional[str]):
    """Convert an ISO date string from the API into a real ``date`` object.

    SQLAlchemy's Date type rejects strings on SQLite (and drivers differ on
    PostgreSQL), which previously made discovered jobs impossible to persist.
    """
    if s is None or s == "":
        return None
    if hasattr(s, "year") and not isinstance(s, str):
        return s
    from datetime import date

    try:
        return date.fromisoformat(str(s)[:10])
    except ValueError:
        return None


def create_bulk(
    db: Session, payload: schemas.JobBulkCreate
) -> Tuple[List[models.Job], List[Dict[str, Any]]]:
    created: List[models.Job] = []
    failed: List[Dict[str, Any]] = []
    for idx, p in enumerate(payload.jobs):
        try:
            with db.begin_nested():
                created.append(create(db, p))
        except Exception as exc:
            failed.append(
                {
                    "index": idx,
                    "url": p.url,
                    "title": p.title,
                    "reason": str(exc)[:300] or type(exc).__name__,
                }
            )
    return created, failed


def search(db: Session, keywords: str, payload: schemas.JobSearch) -> List[models.Job]:
    """Text + advanced-filter search across jobs.

    Every whitespace-separated keyword must appear somewhere in the title,
    description or company name.  Matching each term across those three fields
    preserves the useful title-only case (for example "Power BI Developer")
    without the old OR blow-up where "Power BI" matched any job containing the
    substring "bi" (including "billing").
    """
    q = (
        db.query(models.Job)
        .options(joinedload(models.Job.company))
        .outerjoin(models.Company, models.Job.company_id == models.Company.id)
        .filter(models.Job.is_deleted != True)  # noqa: E712
    )

    if keywords:
        normalized_keywords = re.sub(
            r"\bpowerbi\b", "power bi", keywords, flags=re.IGNORECASE
        )
        keyword_terms = [
            t.strip().lower() for t in normalized_keywords.split() if t.strip()
        ]
        for term in keyword_terms:
            q = q.filter(
                or_(
                    models.Job.title.ilike("%" + _escape_like(term.lower()) + "%", escape="\\"),
                    models.Job.job_description.ilike("%" + _escape_like(term.lower()) + "%", escape="\\"),
                    models.Company.name.ilike("%" + _escape_like(term.lower()) + "%", escape="\\"),
                )
            )

    # Structured text filters use the same case-insensitive matching.
    if payload.title:
        title_terms = [
            t.strip().lower() for t in payload.title.split() if t.strip()
        ]
        if title_terms:
            q = q.filter(
                or_(
                    *[
                        models.Job.title.ilike(
                            "%" + _escape_like(term) + "%", escape="\\"
                        )
                        for term in title_terms
                    ]
                )
            )
    if payload.company:
        q = q.filter(models.Company.name.ilike("%" + _escape_like(payload.company.strip()) + "%", escape="\\"))
    if payload.location:
        q = q.filter(models.Job.location.ilike("%" + _escape_like(payload.location.lower()) + "%", escape="\\"))
    if payload.remote is True:
        q = q.filter(models.Job.remote_allowed == True)  # noqa: E712
    if payload.remote is False:
        q = q.filter(models.Job.remote_allowed == False)  # noqa: E712
    if payload.on_site is True:
        q = q.filter(models.Job.remote_allowed == False)  # noqa: E712
    if payload.hybrid is True:
        q = q.filter(
            or_(
                models.Job.location.ilike("%hybrid%", escape="\\"),
                models.Job.job_description.ilike("%hybrid%", escape="\\"),
            )
        )
    if payload.employment_type:
        q = q.filter(models.Job.employment_type.ilike("%" + _escape_like(payload.employment_type.lower()) + "%", escape="\\"))
    if payload.seniority:
        q = q.filter(
            or_(
                models.Job.seniority.ilike("%" + _escape_like(payload.seniority.lower()) + "%", escape="\\"),
                models.Job.title.ilike("%" + _escape_like(payload.seniority.lower()) + "%", escape="\\"),
            )
        )
    if payload.skills:
        skill_terms = [t.strip() for t in payload.skills.split(",") if t.strip()]
        if skill_terms:
            q = q.filter(
                or_(
                    *[
                        models.Job.job_description.ilike("%" + _escape_like(t.lower()) + "%", escape="\\")
                        for t in skill_terms
                    ]
                )
            )
    if payload.description_keywords:
        q = q.filter(models.Job.job_description.ilike("%" + _escape_like(payload.description_keywords.lower()) + "%", escape="\\"))
    if payload.min_experience is not None:
        q = q.filter(models.Job.experience_min >= payload.min_experience)
    if payload.max_experience is not None:
        q = q.filter(models.Job.experience_max <= payload.max_experience)
    if payload.min_salary is not None:
        q = q.filter(models.Job.salary_range.isnot(None))
    if payload.posted_after:
        q = q.filter(models.Job.posted_date >= _to_date(payload.posted_after))
    rows = q.order_by(desc(models.Job.posted_date)).all()
    if keywords and keyword_terms:
        # SQL LIKE pre-filters efficiently, but LIKE is substring-based.  A
        # single-letter/short query such as "BI" must never match "Billing".
        # The final whole-token filter is dialect-neutral (SQLite and
        # PostgreSQL) and operates on at most the already-narrowed rows.
        rows = [row for row in rows if _job_matches_terms(row, keyword_terms)]
    if payload.title and title_terms:
        # ``title`` is an OR filter (legacy contract): a saved search may pass
        # "Python SQL" meaning either title token.  The Python check still
        # prevents a short token such as BI from matching "Billing".
        rows = [
            row
            for row in rows
            if any(term in _search_tokens(row.title) for term in title_terms)
        ]
    return rows[:200]


def link_to_company(job: models.Job) -> None:
    if job.company_id is None and job.company_name:
        pass  # company resolution deferred to create() in this implementation
