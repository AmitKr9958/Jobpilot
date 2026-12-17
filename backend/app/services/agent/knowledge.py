"""Professional knowledge engine — provenance-tracked facts (spec section 5).

The engine stores every professional fact in ``AgentKnowledgeFact`` with an
explicit status and provenance. Only facts whose *effective* status is
``VERIFIED`` or ``USER_APPROVED`` may be used for consequential application
answers; AI confidence never establishes factual correctness.

Design rules implemented here
-----------------------------
* Facts are unique per ``(user_id, category, key)``.
* A re-seed never silently replaces a user-approved value. A different value
  found in the source data marks the existing fact
  ``CONFLICTING_INFORMATION`` and records both values in provenance.
* Facts with ``expires_at`` in the past *read* as ``EXPIRED`` everywhere
  (``effective_status``) without mutating the stored row.
* No personal claim is hard-coded: values are derived from the user's own
  profile, work history, skills, education, certifications, preferences and the
  latest parsed résumé sections. Anything that cannot be derived is stored as a
  ``NEEDS_USER_INPUT`` placeholder rather than guessed.
* Experience in years is computed from employment dates (overlapping roles are
  merged) — never guessed from the number of rows.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from sqlalchemy.orm import Session

from .contracts import (
    FACT_CONFLICTING,
    FACT_EXPIRED,
    FACT_INFERRED,
    FACT_NEEDS_USER_INPUT,
    FACT_USER_APPROVED,
    FACT_VERIFIED,
    FactDraft,
    FactView,
    USABLE_FACT_STATUSES,
)
from ...db.models.agent import AgentKnowledgeFact

__all__ = [
    "USABLE_FACT_STATUSES",
    "FACT_CATEGORIES",
    "seed_from_profile_and_resume",
    "upsert_fact",
    "get_fact",
    "list_facts",
    "approved_fact_map",
    "set_fact_status",
    "delete_fact",
    "ensure_baseline_facts",
    "facts_for_prompt",
    "effective_status",
]

# Categories the professional knowledge base recognises. ``legal`` stores
# explicit, user-approved answers to legal/consent declarations; screening only
# uses them when the user has personally approved them.
FACT_CATEGORIES: Tuple[str, ...] = (
    "personal",
    "contact",
    "employment",
    "skills",
    "certifications",
    "education",
    "languages",
    "preferences",
    "legal",
    # Approved answers to recurring screening questions (spec section 6F).
    "screening_answers",
    # Free-form user facts that do not fit the categories above.
    "custom",
)

_ALL_STATUSES = frozenset(
    {
        FACT_VERIFIED,
        FACT_USER_APPROVED,
        FACT_INFERRED,
        FACT_NEEDS_USER_INPUT,
        FACT_CONFLICTING,
        FACT_EXPIRED,
    }
)

# Higher is more trustworthy. EXPIRED / CONFLICTING are terminal-ish states that
# only an explicit user action (or a fresh verified value) leaves.
_STATUS_RANK = {
    FACT_EXPIRED: 0,
    FACT_CONFLICTING: 0,
    FACT_NEEDS_USER_INPUT: 1,
    FACT_INFERRED: 2,
    FACT_VERIFIED: 3,
    FACT_USER_APPROVED: 4,
}

# Placeholders the agent always wants to ask the user about when the profile has
# no answer. ``(category, key)`` — value stays empty until the user fills it in.
_BASELINE_FACTS: Tuple[Tuple[str, str], ...] = (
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
)

_KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_ .\-/]{0,127}$")
_SECRET_KEY_RE = re.compile(
    r"(password|passwd|secret|token|api[_\-]?key|credential|ssn|social[_\-]?security"
    r"|aadhaar|pan[_\-]?number|bank|otp|passport[_\-]?number)",
    re.IGNORECASE,
)
_SECRET_VALUE_RE = re.compile(r"(sk-[A-Za-z0-9]{8,}|bearer\s+[A-Za-z0-9._\-]{10,})", re.IGNORECASE)

# Personal/contact keys that must never be rendered into an AI prompt.
_PROMPT_EXCLUDED_KEYS = frozenset(
    {
        "contact.email",
        "contact.phone",
        "personal.full_name",
        "personal.first_name",
        "personal.last_name",
        "contact.linkedin_url",
        "contact.portfolio_url",
    }
)

# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _today() -> date:
    """Indirection so tests can freeze "today" without patching datetime."""
    return date.today()


def _iso(value: Optional[datetime]) -> Optional[str]:
    return value.isoformat() if value else None


def _as_date(value: Any) -> Optional[date]:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        for fmt in ("%Y-%m-%d", "%Y-%m", "%Y"):
            try:
                parsed = datetime.strptime(text, fmt)
                return parsed.date()
            except ValueError:
                continue
        match = re.match(r"^(\d{4})-(\d{2})-(\d{2})", text)
        if match:
            try:
                return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
            except ValueError:
                return None
    return None


def _display_value(value: Any) -> str:
    """Human-readable rendering stored in ``display_value``."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, (int,)):
        return str(value)
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        return f"{value:g}"
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (list, tuple, set)):
        parts = [_display_value(item) for item in value]
        return ", ".join(part for part in parts if part)[:1000]
    if isinstance(value, dict):
        parts = []
        for key, item in value.items():
            rendered = _display_value(item)
            if rendered:
                parts.append(f"{key}: {rendered}")
        return "; ".join(parts)[:1000]
    return str(value)[:1000]


def _has_value(value: Any, display: str = "") -> bool:
    if value is None:
        return bool(display.strip())
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, set, dict)):
        return bool(value)
    return True


def _canonical(value: Any) -> str:
    try:
        return json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return str(value)


def _encode(value: Any) -> Optional[str]:
    if value is None:
        return None
    try:
        return json.dumps(value, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return json.dumps(str(value), ensure_ascii=False)


def _decode(raw: Optional[str]) -> Any:
    if raw is None or raw == "":
        return None
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return raw


def _encode_provenance(data: Dict[str, Any]) -> str:
    try:
        return json.dumps(data, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return json.dumps({"unserializable": True})


def _decode_provenance(raw: Optional[str]) -> Dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _normalize_category(category: str) -> str:
    text = (category or "").strip().lower()
    if text not in FACT_CATEGORIES:
        raise ValueError(
            f"Unknown fact category {category!r}; expected one of {sorted(FACT_CATEGORIES)}"
        )
    return text


def _normalize_key(key: str) -> str:
    text = (key or "").strip()
    if not text or not _KEY_RE.match(text):
        raise ValueError(
            f"Invalid fact key {key!r}; use 1-128 characters of letters, digits, "
            "underscore, space, dot, dash or slash"
        )
    return text


def effective_status(fact: Any) -> str:
    """Status a fact should be read as, honouring ``expires_at``.

    The stored row is never mutated by this helper: an expired fact is simply
    *reported* as ``EXPIRED``.
    """
    status = str(getattr(fact, "status", "") or "")
    expires_at = getattr(fact, "expires_at", None)
    if expires_at is not None:
        moment = expires_at
        if isinstance(moment, datetime):
            if moment.tzinfo is None:
                moment = moment.replace(tzinfo=timezone.utc)
            try:
                if moment <= _now():
                    return FACT_EXPIRED
            except TypeError:  # pragma: no cover - defensive
                pass
    return status


def _to_view(row: AgentKnowledgeFact) -> FactView:
    return FactView(
        id=int(row.id),
        category=str(row.category or ""),
        key=str(row.key or ""),
        value=_decode(row.value_json),
        display_value=str(row.display_value or ""),
        status=effective_status(row),
        confidence=row.confidence,
        source_document=row.source_document,
        verified_at=row.verified_at,
        approved_at=row.approved_at,
    )


def _row(
    db: Session, user_id: int, category: str, key: str
) -> Optional[AgentKnowledgeFact]:
    return (
        db.query(AgentKnowledgeFact)
        .filter(
            AgentKnowledgeFact.user_id == user_id,
            AgentKnowledgeFact.category == category,
            AgentKnowledgeFact.key == key,
        )
        .first()
    )


# ---------------------------------------------------------------------------
# Core write path
# ---------------------------------------------------------------------------


def _apply_draft(db: Session, user_id: int, draft: FactDraft) -> Tuple[FactView, bool, bool]:
    """Insert/refresh one fact. Returns ``(view, changed, created)``."""
    if not isinstance(draft, FactDraft):
        raise TypeError("draft must be a FactDraft")
    category = _normalize_category(draft.category)
    key = _normalize_key(draft.key)
    status = (draft.status or FACT_NEEDS_USER_INPUT).strip().upper()
    if status not in _ALL_STATUSES:
        raise ValueError(f"Unknown fact status {draft.status!r}")

    display = (draft.display_value or _display_value(draft.value)).strip()
    value_json = _encode(draft.value)
    has_value = _has_value(draft.value, display)
    now = _now()

    provenance: Dict[str, Any] = dict(draft.provenance or {})
    if draft.source_document and "source_document" not in provenance:
        provenance["source_document"] = draft.source_document
    if draft.source_excerpt and "source_excerpt" not in provenance:
        provenance["source_excerpt"] = draft.source_excerpt[:1000]
    provenance.setdefault("extracted_at", _iso(now))

    existing = _row(db, user_id, category, key)
    if existing is None:
        row = AgentKnowledgeFact(
            user_id=user_id,
            category=category,
            key=key,
            value_json=value_json,
            display_value=display,
            status=status,
            confidence=draft.confidence,
            source_document=draft.source_document,
            source_excerpt=(draft.source_excerpt or "")[:4000] or None,
            provenance_json=_encode_provenance(provenance),
            verified_at=now if status == FACT_VERIFIED else None,
            approved_at=now if status == FACT_USER_APPROVED else None,
        )
        db.add(row)
        db.flush()
        return _to_view(row), True, True

    existing_value = _decode(existing.value_json)
    existing_display = str(existing.display_value or "").strip()
    existing_has_value = _has_value(existing_value, existing_display)
    same = _canonical(existing_value) == _canonical(draft.value) and (
        not display or display == existing_display
    )
    current_status = str(existing.status or FACT_NEEDS_USER_INPUT)

    if current_status == FACT_USER_APPROVED:
        if not has_value or same:
            return _to_view(existing), False, False
        # A different value must never silently replace the user's approval.
        merged = _decode_provenance(existing.provenance_json)
        conflicts = list(merged.get("conflicts") or [])
        conflicts.append(
            {
                "conflicting_value": draft.value,
                "conflicting_display": display,
                "approved_value": existing_value,
                "approved_display": existing_display,
                "source_document": draft.source_document,
                "source_excerpt": (draft.source_excerpt or "")[:500] or None,
                "detected_at": _iso(now),
            }
        )
        merged["conflicts"] = conflicts[-10:]
        merged["conflict_detected_at"] = _iso(now)
        existing.status = FACT_CONFLICTING
        existing.provenance_json = _encode_provenance(merged)
        db.flush()
        return _to_view(existing), True, False

    if current_status == FACT_CONFLICTING:
        if status != FACT_USER_APPROVED:
            return _to_view(existing), False, False
        # Explicit re-approval resolves the conflict.
        existing.status = FACT_USER_APPROVED
        existing.value_json = value_json
        existing.display_value = display
        existing.source_document = draft.source_document or existing.source_document
        existing.source_excerpt = (draft.source_excerpt or "")[:4000] or existing.source_excerpt
        existing.provenance_json = _encode_provenance(provenance)
        existing.approved_at = now
        existing.verified_at = existing.verified_at or now
        db.flush()
        return _to_view(existing), True, False

    # Placeholders must never wipe a real value.
    if not has_value and existing_has_value:
        return _to_view(existing), False, False

    new_rank = _STATUS_RANK.get(status, 0)
    existing_rank = _STATUS_RANK.get(current_status, 0)
    can_update = (
        new_rank > existing_rank
        or (new_rank == existing_rank and has_value)
        or (not existing_has_value and has_value)
    )
    if not can_update:
        return _to_view(existing), False, False
    if same and status == current_status:
        return _to_view(existing), False, False

    existing.status = status
    existing.value_json = value_json
    existing.display_value = display
    existing.confidence = draft.confidence
    existing.source_document = draft.source_document or existing.source_document
    existing.source_excerpt = (draft.source_excerpt or "")[:4000] or None
    existing.provenance_json = _encode_provenance(provenance)
    if status == FACT_VERIFIED and existing.verified_at is None:
        existing.verified_at = now
    if status == FACT_USER_APPROVED:
        existing.approved_at = now
        existing.verified_at = existing.verified_at or now
    db.flush()
    return _to_view(existing), True, False


def upsert_fact(db: Session, user_id: int, draft: FactDraft) -> FactView:
    """Insert or update one fact (unique on ``user_id + category + key``)."""
    view, _changed, _created = _apply_draft(db, user_id, draft)
    db.commit()
    return view


def set_fact_status(
    db: Session,
    user_id: int,
    fact_id: int,
    status: str,
    *,
    user_approval: bool = False,
) -> FactView:
    """Change a fact's status; ``user_approval=True`` records USER_APPROVED."""
    requested = (status or "").strip().upper()
    if user_approval:
        requested = FACT_USER_APPROVED
    if requested not in _ALL_STATUSES:
        raise ValueError(f"Unknown fact status {status!r}")
    row = (
        db.query(AgentKnowledgeFact)
        .filter(
            AgentKnowledgeFact.id == fact_id,
            AgentKnowledgeFact.user_id == user_id,
        )
        .first()
    )
    if row is None:
        raise ValueError(f"Fact {fact_id} was not found for this user")
    now = _now()
    previous = str(row.status or "")
    row.status = requested
    if requested == FACT_VERIFIED:
        row.verified_at = row.verified_at or now
    elif requested == FACT_USER_APPROVED:
        row.approved_at = now
        row.verified_at = row.verified_at or now
    elif requested in {FACT_NEEDS_USER_INPUT, FACT_INFERRED} and previous == FACT_USER_APPROVED:
        # Explicitly downgrading an approval: clear the approval timestamp.
        row.approved_at = None
    db.flush()
    db.commit()
    return _to_view(row)


def delete_fact(db: Session, user_id: int, fact_id: int) -> bool:
    """Hard-delete one fact owned by the user. Returns True when removed."""
    row = (
        db.query(AgentKnowledgeFact)
        .filter(
            AgentKnowledgeFact.id == fact_id,
            AgentKnowledgeFact.user_id == user_id,
        )
        .first()
    )
    if row is None:
        return False
    db.delete(row)
    db.flush()
    db.commit()
    return True


# ---------------------------------------------------------------------------
# Read path
# ---------------------------------------------------------------------------


def get_fact(db: Session, user_id: int, category: str, key: str) -> Optional[FactView]:
    category_norm = (category or "").strip().lower()
    key_norm = (key or "").strip()
    if not category_norm or not key_norm:
        return None
    row = _row(db, user_id, category_norm, key_norm)
    return _to_view(row) if row is not None else None


def list_facts(
    db: Session,
    user_id: int,
    *,
    category: Optional[str] = None,
    statuses: Optional[Iterable[str]] = None,
) -> List[FactView]:
    query = db.query(AgentKnowledgeFact).filter(AgentKnowledgeFact.user_id == user_id)
    if category:
        query = query.filter(AgentKnowledgeFact.category == (category or "").strip().lower())
    rows = query.order_by(AgentKnowledgeFact.category, AgentKnowledgeFact.key).all()
    wanted: Optional[set[str]] = None
    if statuses is not None:
        wanted = {str(item).strip().upper() for item in statuses}
    views: List[FactView] = []
    for row in rows:
        view = _to_view(row)
        if wanted is not None and view.status not in wanted:
            continue
        views.append(view)
    return views


def approved_fact_map(db: Session, user_id: int) -> Dict[str, str]:
    """Return ``{'category.key': display_value}`` for usable facts only."""
    result: Dict[str, str] = {}
    for view in list_facts(db, user_id, statuses=USABLE_FACT_STATUSES):
        display = (view.display_value or "").strip()
        if not display:
            continue
        result[f"{view.category}.{view.key}"] = display
    return result


def facts_for_prompt(
    db: Session, user_id: int, *, categories: Optional[Iterable[str]] = None
) -> str:
    """Compact, prompt-safe rendering of usable facts (no secrets, no raw JSON)."""
    allowed = {str(item).strip().lower() for item in categories} if categories else None
    lines: List[str] = []
    for view in list_facts(db, user_id, statuses=USABLE_FACT_STATUSES):
        if allowed is not None and view.category not in allowed:
            continue
        key = f"{view.category}.{view.key}"
        if _SECRET_KEY_RE.search(view.key) or key in _PROMPT_EXCLUDED_KEYS:
            continue
        display = (view.display_value or "").strip()
        if not display or _SECRET_VALUE_RE.search(display):
            continue
        lines.append(f"- {key}: {display}")
    text = "\n".join(lines)
    if len(text) <= 4000:
        return text
    # Truncate on a line boundary so a value is never cut in half.
    kept: List[str] = []
    total = 0
    for line in lines:
        if total + len(line) + 1 > 4000:
            break
        kept.append(line)
        total += len(line) + 1
    return "\n".join(kept)


# ---------------------------------------------------------------------------
# Baseline placeholders
# ---------------------------------------------------------------------------


def ensure_baseline_facts(db: Session, user_id: int) -> int:
    """Create the empty NEEDS_USER_INPUT placeholders the agent always asks about."""
    created = 0
    for category, key in _BASELINE_FACTS:
        view = get_fact(db, user_id, category, key)
        if view is not None:
            continue
        draft = FactDraft(
            category=category,
            key=key,
            value=None,
            display_value="",
            status=FACT_NEEDS_USER_INPUT,
            provenance={"origin": "baseline_placeholder"},
        )
        _view, _changed, was_created = _apply_draft(db, user_id, draft)
        if was_created:
            created += 1
    db.commit()
    return created


# ---------------------------------------------------------------------------
# Seeding from the user's own profile / résumé data
# ---------------------------------------------------------------------------

# Technology vocabulary used only for *detecting* mentions in the user's own
# documents. It never asserts a skill the user did not write about.
_TECH_VOCAB: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("Power BI", ("power bi", "powerbi", "pbi")),
    ("DAX", ("dax", "data analysis expressions")),
    ("SQL", ("sql", "t-sql", "tsql")),
    ("Microsoft Fabric", ("microsoft fabric", "fabric", "lakehouse")),
    ("Azure", ("azure",)),
    ("Semantic models", ("semantic model", "semantic models", "tabular model")),
    ("RLS", ("row-level security", "row level security", "rls")),
    ("Incremental refresh", ("incremental refresh",)),
    ("On-premises data gateway", ("on-prem", "on prem", "data gateway", "gateway")),
    ("Power Query", ("power query", "m code")),
    ("Python", ("python",)),
    ("Tableau", ("tableau",)),
    ("Excel", ("excel",)),
    ("ETL", ("etl", "data pipeline")),
    ("Data modelling", ("data model", "data modeling", "data modelling", "star schema")),
    ("Git", ("git", "version control")),
    ("Agile", ("agile", "scrum")),
)

_DEGREE_SCORE = (
    ("phd", 6),
    ("doctor", 6),
    ("master", 5),
    ("mba", 5),
    ("m.tech", 5),
    ("msc", 4),
    ("bachelor", 4),
    ("b.tech", 4),
    ("b.e", 3),
    ("bsc", 3),
    ("b.sc", 3),
    ("diploma", 2),
    ("12th", 1),
    ("high school", 1),
)

_CERT_CODES: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("pl_300", ("pl-300", "pl 300", "pl300")),
    ("dp_700", ("dp-700", "dp 700", "dp700")),
)

_CERT_PENDING = re.compile(
    r"(not\s+(?:yet\s+)?passed|pursuing|pursue|in[\s\-]?progress|preparing"
    r"|scheduled|yet\s+to|planning\s+to\s+take)",
    re.IGNORECASE,
)
_CERT_PASSED = re.compile(
    r"(?<!not\s)(\bpassed\b|\bcertified\b|\bcompleted\b|\bobtained\b|\bcleared\b)",
    re.IGNORECASE,
)


def _section_lines(content: Optional[str], *, limit: int = 60) -> List[str]:
    lines: List[str] = []
    for raw in str(content or "").splitlines():
        text = re.sub(r"^[\s\-*•·▪◦]+", "", raw).strip()
        text = re.sub(r"\s+", " ", text)
        if text:
            lines.append(text)
        if len(lines) >= limit:
            break
    return lines


def _parse_skills_section(content: Optional[str]) -> List[str]:
    tokens: List[str] = []
    for line in _section_lines(content, limit=40):
        for part in re.split(r"[,;|/•·]|\s{2,}", line):
            item = part.strip(" .-—:")
            if 2 <= len(item) <= 60 and len(item.split()) <= 5:
                tokens.append(item)
    seen = set()
    result: List[str] = []
    for item in tokens:
        lowered = item.lower()
        if lowered in seen:
            continue
        seen.add(lowered)
        result.append(item)
    return result


def _resume_and_sections(
    db: Session, user_id: int, resume_id: Optional[int]
) -> Tuple[Any, Dict[str, str]]:
    """Latest parsed résumé (or the requested one) and its active sections."""
    from ...db.models.resume_sections import ResumeSection
    from ...db.models.resumes import Resume

    query = db.query(Resume).filter(
        Resume.user_id == user_id,
        Resume.is_deleted != True,  # noqa: E712
    )
    if resume_id is not None:
        resume = query.filter(Resume.id == resume_id).first()
    else:
        resume = query.order_by(Resume.id.desc()).first()
    if resume is None:
        return None, {}
    sections: Dict[str, str] = {}
    rows = (
        db.query(ResumeSection)
        .filter(
            ResumeSection.resume_id == resume.id,
            ResumeSection.is_active == True,  # noqa: E712
        )
        .order_by(ResumeSection.order_index, ResumeSection.id)
        .all()
    )
    for row in rows:
        section_type = str(row.section_type or "").strip().lower()
        if section_type and (row.content or "").strip():
            sections[section_type] = str(row.content).strip()
    return resume, sections


def _profile_row(db: Session, user_id: int) -> Any:
    from ...db.models.user_profiles import UserProfile

    return (
        db.query(UserProfile)
        .filter(
            UserProfile.user_id == user_id,
            UserProfile.is_deleted != True,  # noqa: E712
        )
        .first()
    )


def _work_rows(db: Session, user_id: int) -> List[Any]:
    from ...db.models.work_experience import WorkExperience

    return (
        db.query(WorkExperience)
        .filter(
            WorkExperience.user_id == user_id,
            WorkExperience.is_deleted != True,  # noqa: E712
        )
        .order_by(WorkExperience.start_date.desc(), WorkExperience.id.desc())
        .all()
    )


def _skill_rows(db: Session, user_id: int) -> List[Any]:
    from ...db.models.skills import Skill

    return (
        db.query(Skill)
        .filter(Skill.user_id == user_id, Skill.is_deleted != True)  # noqa: E712
        .order_by(Skill.name)
        .all()
    )


def _education_rows(db: Session, user_id: int) -> List[Any]:
    from ...db.models.education import Education

    return (
        db.query(Education)
        .filter(Education.user_id == user_id, Education.is_deleted != True)  # noqa: E712
        .order_by(Education.end_date.desc(), Education.id.desc())
        .all()
    )


def _certification_rows(db: Session, user_id: int) -> List[Any]:
    from ...db.models.certifications import Certification

    return (
        db.query(Certification)
        .filter(Certification.user_id == user_id, Certification.is_deleted != True)  # noqa: E712
        .order_by(Certification.name)
        .all()
    )


def _preferences_row(db: Session, user_id: int) -> Any:
    from ...db.models.candidate_preferences import CandidatePreferences

    return (
        db.query(CandidatePreferences)
        .filter(
            CandidatePreferences.user_id == user_id,
            CandidatePreferences.is_deleted != True,  # noqa: E712
        )
        .first()
    )


def _months_between(start: date, end: date) -> int:
    """Whole months between two date buckets (end month counted once)."""
    if end < start:
        return 0
    months = (end.year - start.year) * 12 + (end.month - start.month)
    return max(1, months)


def _merge_intervals(intervals: Sequence[Tuple[date, date]]) -> List[Tuple[date, date]]:
    ordered = sorted(intervals)
    merged: List[Tuple[date, date]] = []
    for start, end in ordered:
        if merged and start <= merged[-1][1]:
            if end > merged[-1][1]:
                merged[-1] = (merged[-1][0], end)
        else:
            merged.append((start, end))
    return merged


def _role_interval(role: Any) -> Tuple[Optional[date], Optional[date], bool]:
    start = _as_date(getattr(role, "start_date", None))
    end = _as_date(getattr(role, "end_date", None))
    if end is None:
        end = _today()
    if start is None:
        return None, end, False
    if end < start:
        return None, end, False
    return start, end, True


def _years_value(months: int) -> Any:
    if months <= 0:
        return None
    if months % 12 == 0:
        return int(months // 12)
    return round(months / 12.0, 1)


def _years_display(months: int) -> str:
    if months <= 0:
        return ""
    if months % 12 == 0:
        years = months // 12
        return f"{years} year" if years == 1 else f"{years} years"
    return f"{round(months / 12.0, 1):g} years"


def _experience_from_roles(roles: Sequence[Any]) -> Dict[str, Any]:
    intervals: List[Tuple[date, date]] = []
    uncertain = 0
    for role in roles:
        start, end, ok = _role_interval(role)
        if not ok or start is None:
            uncertain += 1
            continue
        intervals.append((start, end))
    if not intervals:
        return {
            "months": 0,
            "years": None,
            "display": "",
            "roles_counted": 0,
            "uncertain": uncertain,
            "intervals": 0,
        }
    merged = _merge_intervals(intervals)
    months = sum(_months_between(start, end) for start, end in merged)
    return {
        "months": months,
        "years": _years_value(months),
        "display": _years_display(months),
        "roles_counted": len(intervals),
        "uncertain": uncertain,
        "intervals": len(merged),
    }


def _role_text(role: Any) -> str:
    parts = [
        str(getattr(role, "company", "") or ""),
        str(getattr(role, "designation", "") or ""),
        str(getattr(role, "responsibilities", "") or ""),
        str(getattr(role, "achievements", "") or ""),
        str(getattr(role, "description", "") or ""),
    ]
    return "\n".join(part for part in parts if part)


def _tech_mentions(text_blob: str) -> List[str]:
    lowered = text_blob.lower()
    found: List[str] = []
    for label, aliases in _TECH_VOCAB:
        if any(alias in lowered for alias in aliases):
            found.append(label)
    return found


def _tech_years(roles: Sequence[Any], text_blob: str) -> Dict[str, Dict[str, Any]]:
    """Derive per-technology years only from the user's own dated roles/text.

    Result is INFERRED (association of a technology keyword with a dated role),
    never VERIFIED, so it can never back a consequential answer on its own.
    """
    results: Dict[str, Dict[str, Any]] = {}
    lowered = text_blob.lower()
    for key, aliases in (
        ("power_bi_years", ("power bi", "powerbi", "pbi")),
        ("dax_years", ("dax", "data analysis expressions")),
        ("sql_years", ("sql", "t-sql", "tsql")),
        ("fabric_years", ("microsoft fabric", "fabric", "lakehouse")),
    ):
        intervals: List[Tuple[date, date]] = []
        matched_roles: List[str] = []
        for role in roles:
            role_blob = _role_text(role).lower()
            if not any(alias in role_blob for alias in aliases):
                continue
            start, end, ok = _role_interval(role)
            if ok and start is not None:
                intervals.append((start, end))
                matched_roles.append(
                    f"{getattr(role, 'designation', '') or 'role'} @ "
                    f"{getattr(role, 'company', '') or 'company'}"
                )
        if intervals:
            merged = _merge_intervals(intervals)
            months = sum(_months_between(start, end) for start, end in merged)
            if months > 0:
                results[key] = {
                    "months": months,
                    "years": _years_value(months),
                    "display": _years_display(months),
                    "method": "keyword_dated_roles",
                    "roles": matched_roles[:6],
                }
                continue
        # Fall back to an explicit claim in the user's own résumé text.
        for alias in aliases:
            match = re.search(
                r"(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)[^.\n]{0,40}"
                + re.escape(alias),
                lowered,
            )
            if match:
                try:
                    claimed = float(match.group(1))
                except (TypeError, ValueError):
                    continue
                results[key] = {
                    "months": int(round(claimed * 12)),
                    "years": _years_value(int(round(claimed * 12))),
                    "display": _years_display(int(round(claimed * 12))),
                    "method": "resume_text_claim",
                    "excerpt": match.group(0)[:200],
                }
                break
    return results


def _cert_status_from_text(text_blob: str, code: str, aliases: Sequence[str]) -> Optional[Dict[str, Any]]:
    lowered = text_blob.lower()
    index = -1
    matched_alias = ""
    for alias in aliases:
        position = lowered.find(alias)
        if position >= 0 and (index < 0 or position < index):
            index = position
            matched_alias = alias
    if index < 0:
        return None
    window = text_blob[max(0, index - 120): index + len(matched_alias) + 180]
    pending = _CERT_PENDING.search(window)
    if pending:
        phrase = pending.group(0).lower()
        if "progress" in phrase:
            state = "in_progress"
        elif "prepar" in phrase:
            state = "preparing"
        else:
            state = "pursuing"
        return {
            "status": state,
            "passed": False,
            "display": f"{code.upper().replace('_', '-')}: {state.replace('_', ' ')}, not passed",
            "excerpt": window.strip()[:300],
        }
    passed = _CERT_PASSED.search(window)
    if passed:
        return {
            "status": "certified",
            "passed": True,
            "display": f"{code.upper().replace('_', '-')}: certified",
            "excerpt": window.strip()[:300],
        }
    return {
        "status": "mentioned",
        "passed": None,
        "display": f"{code.upper().replace('_', '-')}: mentioned (status unclear)",
        "excerpt": window.strip()[:300],
    }


def _cert_drafts(
    certs: Sequence[Any], text_blob: str, resume: Any
) -> List[FactDraft]:
    drafts: List[FactDraft] = []
    names: List[str] = []
    for cert in certs:
        name = str(getattr(cert, "name", "") or "").strip()
        issuer = str(getattr(cert, "issuer", "") or "").strip()
        if not name:
            continue
        names.append(f"{name} ({issuer})" if issuer else name)
    if names:
        drafts.append(
            FactDraft(
                category="certifications",
                key="list",
                value=names,
                display_value="; ".join(names)[:1000],
                status=FACT_VERIFIED,
                provenance={"origin": "certifications_table"},
            )
        )

    # Structured certification rows take precedence over résumé text.
    structured: Dict[str, Dict[str, Any]] = {}
    for cert in certs:
        name = str(getattr(cert, "name", "") or "").strip()
        lowered = name.lower()
        for code, aliases in _CERT_CODES:
            if not any(alias in lowered for alias in aliases):
                continue
            issue_date = _as_date(getattr(cert, "issue_date", None))
            description = str(getattr(cert, "description", "") or "")
            if issue_date is not None:
                structured[code] = {
                    "status": "certified",
                    "passed": True,
                    "display": f"{code.upper().replace('_', '-')}: certified",
                    "excerpt": name,
                    "method": "certifications_table",
                }
                continue
            pending = _CERT_PENDING.search(description)
            state = "pursuing" if not pending else (
                "in_progress" if "progress" in pending.group(0).lower() else "pursuing"
            )
            structured[code] = {
                "status": state,
                "passed": False,
                "display": f"{code.upper().replace('_', '-')}: {state.replace('_', ' ')}, not passed",
                "excerpt": (name + (" — " + description if description else ""))[:300],
                "method": "certifications_table",
            }

    source_document = f"resume:{getattr(resume, 'id', '')}" if resume is not None else None
    for code, aliases in _CERT_CODES:
        info = structured.get(code)
        if info is None:
            parsed = _cert_status_from_text(text_blob, code, aliases)
            if parsed is None:
                continue
            info = dict(parsed)
            info["method"] = "resume_text"
        # An explicit user document/row claim is VERIFIED; an ambiguous mention
        # (no pass/pending signal) is only INFERRED.
        status = FACT_INFERRED if info.get("passed") is None else FACT_VERIFIED
        drafts.append(
            FactDraft(
                category="certifications",
                key=f"{code}_status",
                value={
                    "code": code.upper().replace("_", "-"),
                    "status": info.get("status"),
                    "passed": info.get("passed"),
                },
                display_value=str(info.get("display") or ""),
                status=status,
                confidence=0.9 if info.get("method") == "certifications_table" else 0.6,
                source_document=source_document,
                source_excerpt=str(info.get("excerpt") or "")[:1000] or None,
                provenance={
                    "method": info.get("method"),
                    "extractor": "cert_status_v1",
                },
            )
        )
    return drafts


def _education_drafts(edu_rows: Sequence[Any], sections: Dict[str, str]) -> List[FactDraft]:
    drafts: List[FactDraft] = []
    entries: List[str] = []
    best_degree: Optional[str] = None
    best_score = -1
    for row in edu_rows:
        degree = str(getattr(row, "degree", "") or "").strip()
        field = str(getattr(row, "field_of_study", "") or "").strip()
        school = str(getattr(row, "school", "") or "").strip()
        end_year = _as_date(getattr(row, "end_date", None))
        line = ""
        if degree:
            line = degree + (f" in {field}" if field else "")
        if school:
            line = (line + " — " if line else "") + school
        if end_year:
            line += f" ({end_year.year})"
        if line:
            entries.append(line)
        score = 0
        lowered = degree.lower()
        for token, weight in _DEGREE_SCORE:
            if token in lowered:
                score = max(score, weight)
        if score > best_score and degree:
            best_score = score
            best_degree = degree + (f" in {field}" if field else "")
    if not entries and sections.get("education"):
        entries = _section_lines(sections.get("education"), limit=10)
        if entries and best_degree is None:
            for line in entries:
                lowered = line.lower()
                for token, weight in _DEGREE_SCORE:
                    if token in lowered and weight > best_score:
                        best_score = weight
                        best_degree = line
    if entries:
        drafts.append(
            FactDraft(
                category="education",
                key="list",
                value=entries,
                display_value="; ".join(entries)[:1000],
                status=FACT_VERIFIED,
                provenance={"origin": "education_table" if edu_rows else "resume_section"},
            )
        )
        drafts.append(
            FactDraft(
                category="education",
                key="summary",
                value="; ".join(entries)[:1500],
                display_value="; ".join(entries)[:1000],
                status=FACT_VERIFIED,
                provenance={"origin": "education_table" if edu_rows else "resume_section"},
            )
        )
        if best_degree:
            drafts.append(
                FactDraft(
                    category="education",
                    key="highest_degree",
                    value=best_degree,
                    display_value=best_degree[:500],
                    status=FACT_VERIFIED,
                    provenance={"origin": "education_table" if edu_rows else "resume_section"},
                )
            )
    else:
        drafts.append(
            FactDraft(
                category="education",
                key="summary",
                value=None,
                display_value="",
                status=FACT_NEEDS_USER_INPUT,
                provenance={"origin": "seed_placeholder"},
            )
        )
    return drafts


def _language_drafts(sections: Dict[str, str]) -> List[FactDraft]:
    content = sections.get("languages") or ""
    items = _section_lines(content, limit=12)
    if items:
        parsed: List[str] = []
        for line in items:
            for part in re.split(r"[,;|/]", line):
                item = part.strip(" .-—:")
                if item:
                    parsed.append(item)
        deduped: List[str] = []
        seen = set()
        for item in parsed:
            if item.lower() in seen:
                continue
            seen.add(item.lower())
            deduped.append(item)
        if deduped:
            return [
                FactDraft(
                    category="languages",
                    key="list",
                    value=deduped,
                    display_value=", ".join(deduped)[:500],
                    status=FACT_VERIFIED,
                    provenance={"origin": "resume_section", "section": "languages"},
                )
            ]
    return [
        FactDraft(
            category="languages",
            key="list",
            value=None,
            display_value="",
            status=FACT_NEEDS_USER_INPUT,
            provenance={"origin": "seed_placeholder"},
        )
    ]


def _team_size_draft(text_blob: str) -> Optional[FactDraft]:
    match = re.search(
        r"\b(?:team\s+of|team\s+size\s*(?:of|:)?|managed|led|leading|supervised|supervising)\b"
        r"\s*(?:a\s+)?(?:team\s+of\s+)?(\d{1,3})\s*"
        r"(?:analysts|developers|engineers|members|people|reports|resources)?",
        text_blob,
        re.IGNORECASE,
    )
    value: Optional[int] = None
    if match:
        value = int(match.group(1))
    if value is None:
        fallback = re.search(
            r"(\d{1,3})\s+(?:analysts|developers|engineers|members)\b",
            text_blob,
            re.IGNORECASE,
        )
        if fallback:
            value = int(fallback.group(1))
    if value is None or value <= 0 or value > 500:
        return None
    return FactDraft(
        category="employment",
        key="team_size",
        value=value,
        display_value=str(value),
        status=FACT_INFERRED,
        confidence=0.6,
        source_excerpt=match.group(0)[:300] if match else None,
        provenance={"method": "resume_text_regex", "extractor": "team_size_v1"},
    )


def _dashboards_draft(text_blob: str) -> Optional[FactDraft]:
    match = re.search(r"(\d{1,4})\s*\+?\s*(?:power\s*bi\s+)?dashboards?", text_blob, re.IGNORECASE)
    if not match:
        return None
    number = int(match.group(1))
    if number <= 0 or number > 10000:
        return None
    plus = "+" in match.group(0)
    display = f"{number}+ dashboards" if plus else f"{number} dashboards"
    return FactDraft(
        category="employment",
        key="dashboards_delivered",
        value=f"{number}+" if plus else number,
        display_value=display,
        status=FACT_INFERRED,
        confidence=0.6,
        source_excerpt=match.group(0)[:300],
        provenance={"method": "resume_text_regex", "extractor": "dashboards_v1"},
    )


def seed_from_profile_and_resume(
    db: Session, user_id: int, *, resume_id: Optional[int] = None
) -> int:
    """Build/refresh facts from the user's profile, work history, skills, education,
    certifications, preferences and the latest parsed résumé sections.

    Existing USER_APPROVED facts are never overwritten by a re-seed (the user's
    approval wins). A different value found in the source data marks the fact
    ``CONFLICTING_INFORMATION`` instead of silently replacing it.

    Returns the number of facts created or updated.
    """
    profile = _profile_row(db, user_id)
    roles = _work_rows(db, user_id)
    skills = _skill_rows(db, user_id)
    education = _education_rows(db, user_id)
    certifications = _certification_rows(db, user_id)
    preferences = _preferences_row(db, user_id)
    resume, sections = _resume_and_sections(db, user_id, resume_id)

    user_email = ""
    try:
        from ...db.models.users import User

        user = db.query(User).filter(User.id == user_id).first()
        if user is not None:
            user_email = str(user.email or "").strip()
    except Exception:  # pragma: no cover - defensive, never blocks seeding
        user_email = ""

    resume_doc = f"resume:{getattr(resume, 'id', '')}" if resume is not None else None
    profile_doc = "profile"
    text_blob_parts = [
        str(getattr(profile, "bio_summary", "") or "") if profile is not None else "",
        sections.get("summary", ""),
        sections.get("experience", ""),
        sections.get("certifications", ""),
    ]
    for role in roles:
        text_blob_parts.append(_role_text(role))
    text_blob = "\n".join(part for part in text_blob_parts if part)

    drafts: List[FactDraft] = []

    # -- personal -----------------------------------------------------------
    full_name = str(getattr(profile, "full_name", "") or "").strip() if profile is not None else ""
    headline = str(getattr(profile, "headline", "") or "").strip() if profile is not None else ""
    drafts.append(
        FactDraft(
            category="personal",
            key="full_name",
            value=full_name or None,
            display_value=full_name,
            status=FACT_VERIFIED if full_name else FACT_NEEDS_USER_INPUT,
            provenance={"origin": "profile", "field": "full_name"},
        )
    )
    if headline:
        drafts.append(
            FactDraft(
                category="personal",
                key="headline",
                value=headline,
                display_value=headline,
                status=FACT_VERIFIED,
                provenance={"origin": "profile", "field": "headline"},
            )
        )
    summary_text = ""
    if profile is not None:
        summary_text = str(getattr(profile, "bio_summary", "") or "").strip()
    if not summary_text:
        summary_text = sections.get("summary", "").strip()
    if summary_text:
        drafts.append(
            FactDraft(
                category="personal",
                key="summary",
                value=summary_text[:2000],
                display_value=summary_text[:1000],
                status=FACT_VERIFIED,
                source_document=profile_doc if getattr(profile, "bio_summary", None) else resume_doc,
                provenance={
                    "origin": "profile" if getattr(profile, "bio_summary", None) else "resume_section",
                    "section": "summary",
                },
            )
        )

    # -- contact ------------------------------------------------------------
    contact_values = {
        "email": (
            str(getattr(profile, "email", "") or "").strip() if profile is not None else ""
        ) or user_email,
        "phone": str(getattr(profile, "phone", "") or "").strip() if profile is not None else "",
        "location": str(getattr(profile, "location", "") or "").strip() if profile is not None else "",
        "linkedin_url": str(getattr(profile, "linkedin_url", "") or "").strip() if profile is not None else "",
        "portfolio_url": str(getattr(profile, "portfolio_url", "") or "").strip() if profile is not None else "",
    }
    for key, value in contact_values.items():
        if key in {"linkedin_url", "portfolio_url"} and not value:
            continue
        drafts.append(
            FactDraft(
                category="contact",
                key=key,
                value=value or None,
                display_value=value,
                status=FACT_VERIFIED if value else FACT_NEEDS_USER_INPUT,
                provenance={"origin": "profile", "field": key},
            )
        )
    timezone_value = str(getattr(profile, "timezone", "") or "").strip() if profile is not None else ""
    if timezone_value:
        drafts.append(
            FactDraft(
                category="contact",
                key="timezone",
                value=timezone_value,
                display_value=timezone_value,
                status=FACT_VERIFIED,
                provenance={"origin": "profile", "field": "timezone"},
            )
        )

    # -- employment ---------------------------------------------------------
    experience = _experience_from_roles(roles)
    if experience["months"] > 0:
        provenance: Dict[str, Any] = {
            "method": "computed_from_dates",
            "months": experience["months"],
            "intervals": experience["intervals"],
            "roles_counted": experience["roles_counted"],
            "uncertain_roles": experience["uncertain"],
            "extractor": "experience_dates_v1",
        }
        declared = getattr(profile, "total_experience_years", None) if profile is not None else None
        if declared is not None:
            provenance["profile_declared_years"] = declared
        drafts.append(
            FactDraft(
                category="employment",
                key="total_experience",
                value=experience["years"],
                display_value=experience["display"],
                status=FACT_VERIFIED,
                confidence=0.95 if experience["uncertain"] == 0 else 0.8,
                provenance=provenance,
            )
        )
    elif profile is not None and getattr(profile, "total_experience_years", None) is not None:
        declared_int = int(profile.total_experience_years)
        months = declared_int * 12
        drafts.append(
            FactDraft(
                category="employment",
                key="total_experience",
                value=declared_int,
                display_value=_years_display(months),
                status=FACT_VERIFIED,
                provenance={"method": "profile_field", "field": "total_experience_years"},
            )
        )
    else:
        drafts.append(
            FactDraft(
                category="employment",
                key="total_experience",
                value=None,
                display_value="",
                status=FACT_NEEDS_USER_INPUT,
                provenance={"origin": "seed_placeholder", "reason": "no dated roles"},
            )
        )

    roles_summary_parts: List[str] = []
    for index, role in enumerate(roles, start=1):
        company = str(getattr(role, "company", "") or "").strip()
        designation = str(getattr(role, "designation", "") or "").strip()
        start_date = _as_date(getattr(role, "start_date", None))
        end_date = _as_date(getattr(role, "end_date", None))
        is_current = bool(getattr(role, "current", False)) or end_date is None
        for key, value, display in (
            ("company", company, company),
            ("designation", designation, designation),
            (
                "start_date",
                start_date.isoformat() if start_date else None,
                start_date.isoformat() if start_date else "",
            ),
            (
                "end_date",
                (end_date.isoformat() if end_date else "present") if is_current or end_date else None,
                (end_date.isoformat() if end_date else "Present") if is_current or end_date else "",
            ),
        ):
            if not display:
                continue
            drafts.append(
                FactDraft(
                    category="employment",
                    key=f"role_{index}_{key}",
                    value=value,
                    display_value=display,
                    status=FACT_VERIFIED,
                    provenance={"origin": "work_experience_table", "role_index": index},
                )
            )
        period = ""
        if start_date:
            period = start_date.strftime("%b %Y") + " – " + (
                end_date.strftime("%b %Y") if end_date else "Present"
            )
        if company or designation:
            roles_summary_parts.append(
                " ".join(part for part in (designation, f"at {company}" if company else "", period) if part)
            )
    if roles_summary_parts:
        drafts.append(
            FactDraft(
                category="employment",
                key="roles_summary",
                value=roles_summary_parts,
                display_value="; ".join(roles_summary_parts)[:1000],
                status=FACT_VERIFIED,
                provenance={"origin": "work_experience_table"},
            )
        )
        drafts.append(
            FactDraft(
                category="employment",
                key="roles_count",
                value=len(roles),
                display_value=str(len(roles)),
                status=FACT_VERIFIED,
                provenance={"origin": "work_experience_table"},
            )
        )

    current_role = None
    for role in roles:
        if bool(getattr(role, "current", False)) or _as_date(getattr(role, "end_date", None)) is None:
            if _as_date(getattr(role, "start_date", None)) is not None:
                current_role = role
                break
    if current_role is not None:
        current_company = str(getattr(current_role, "company", "") or "").strip()
        current_designation = str(getattr(current_role, "designation", "") or "").strip()
    else:
        current_company = ""
        current_designation = headline
    if current_company:
        drafts.append(
            FactDraft(
                category="employment",
                key="current_company",
                value=current_company,
                display_value=current_company,
                status=FACT_VERIFIED,
                provenance={"origin": "work_experience_table", "field": "current_role"},
            )
        )
    if current_designation:
        drafts.append(
            FactDraft(
                category="employment",
                key="current_designation",
                value=current_designation,
                display_value=current_designation,
                status=FACT_VERIFIED,
                provenance={"origin": "profile" if current_role is None else "work_experience_table"},
            )
        )

    experience_text = sections.get("experience", "").strip()
    if experience_text:
        drafts.append(
            FactDraft(
                category="employment",
                key="experience_summary",
                value=experience_text[:2000],
                display_value=experience_text[:1000],
                status=FACT_VERIFIED,
                source_document=resume_doc,
                provenance={"origin": "resume_section", "section": "experience"},
            )
        )
    elif roles_summary_parts:
        drafts.append(
            FactDraft(
                category="employment",
                key="experience_summary",
                value="; ".join(roles_summary_parts)[:2000],
                display_value="; ".join(roles_summary_parts)[:1000],
                status=FACT_VERIFIED,
                provenance={"origin": "work_experience_table"},
            )
        )

    team_size = _team_size_draft(text_blob)
    if team_size is not None:
        drafts.append(team_size)
    dashboards = _dashboards_draft(text_blob)
    if dashboards is not None:
        drafts.append(dashboards)

    # -- skills -------------------------------------------------------------
    skill_names: List[str] = []
    seen_skills = set()
    for row in skills:
        name = str(getattr(row, "name", "") or "").strip()
        if name and name.lower() not in seen_skills:
            seen_skills.add(name.lower())
            skill_names.append(name)
    resume_skills = _parse_skills_section(sections.get("skills"))
    for name in resume_skills:
        if name.lower() not in seen_skills:
            seen_skills.add(name.lower())
            skill_names.append(name)
    if skill_names:
        drafts.append(
            FactDraft(
                category="skills",
                key="list",
                value=skill_names,
                display_value=", ".join(skill_names)[:2000],
                status=FACT_VERIFIED,
                provenance={
                    "origin": "skills_table" if skills else "resume_section",
                    "resume_skills": resume_skills[:50],
                },
            )
        )
    else:
        drafts.append(
            FactDraft(
                category="skills",
                key="list",
                value=None,
                display_value="",
                status=FACT_NEEDS_USER_INPUT,
                provenance={"origin": "seed_placeholder"},
            )
        )

    mentioned = _tech_mentions(text_blob)
    if mentioned:
        drafts.append(
            FactDraft(
                category="skills",
                key="mentioned_in_resume",
                value=mentioned,
                display_value=", ".join(mentioned)[:1000],
                status=FACT_INFERRED,
                confidence=0.6,
                provenance={"method": "keyword_scan", "extractor": "tech_vocab_v1"},
            )
        )

    derived_years = _tech_years(roles, text_blob)
    for tech_key, info in derived_years.items():
        drafts.append(
            FactDraft(
                category="skills",
                key=tech_key,
                value=info.get("years"),
                display_value=str(info.get("display") or ""),
                status=FACT_INFERRED,
                confidence=0.55,
                source_excerpt=str(info.get("excerpt") or "")[:1000] or None,
                provenance={
                    "method": info.get("method"),
                    "months": info.get("months"),
                    "roles": info.get("roles"),
                    "extractor": "tech_years_v1",
                },
            )
        )
    for tech_key in ("power_bi_years", "dax_years", "sql_years", "fabric_years"):
        if tech_key in derived_years:
            continue
        drafts.append(
            FactDraft(
                category="skills",
                key=tech_key,
                value=None,
                display_value="",
                status=FACT_NEEDS_USER_INPUT,
                provenance={"origin": "seed_placeholder"},
            )
        )

    # -- certifications -----------------------------------------------------
    drafts.extend(_cert_drafts(certifications, text_blob, resume))

    # -- education / languages ---------------------------------------------
    drafts.extend(_education_drafts(education, sections))
    drafts.extend(_language_drafts(sections))

    # -- preferences (structured job preferences only) ----------------------
    if preferences is not None:
        pref_fields = (
            ("preferred_locations", "preferred_locations", str),
            ("employment_types", "employment_types", str),
            ("seniority", "seniority", str),
            ("required_skills", "required_skills", str),
        )
        for source_field, key, caster in pref_fields:
            raw = getattr(preferences, source_field, None)
            text_value = caster(raw).strip() if raw is not None else ""
            if text_value:
                drafts.append(
                    FactDraft(
                        category="preferences",
                        key=key,
                        value=text_value,
                        display_value=text_value[:1000],
                        status=FACT_VERIFIED,
                        provenance={"origin": "candidate_preferences", "field": source_field},
                    )
                )
        for source_field, key in (
            ("min_salary", "expected_salary_min"),
            ("max_salary", "expected_salary_max"),
        ):
            raw = getattr(preferences, source_field, None)
            if raw is None:
                continue
            drafts.append(
                FactDraft(
                    category="preferences",
                    key=key,
                    value=int(raw),
                    display_value=str(int(raw)),
                    status=FACT_VERIFIED,
                    provenance={"origin": "candidate_preferences", "field": source_field},
                )
            )

    changed = 0
    for draft in drafts:
        # Every fact must carry provenance: the source document is what makes a
        # fact auditable later (spec section 5). Drafts only set the structured
        # ``provenance`` dict, so derive the human-readable source here.
        if not getattr(draft, "source_document", None):
            origin = str((draft.provenance or {}).get("origin") or "")
            if origin.startswith("resume") or "resume" in origin:
                draft.source_document = resume_doc or "resume"
            elif origin in {"candidate_preferences", "preferences"}:
                draft.source_document = "preferences"
            else:
                draft.source_document = profile_doc
        _view, was_changed, _created = _apply_draft(db, user_id, draft)
        if was_changed:
            changed += 1
    db.commit()
    changed += ensure_baseline_facts(db, user_id)
    return changed
