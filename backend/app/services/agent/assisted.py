"""Human-assisted application execution (Phase 5).

Portal-blocked applications (CAPTCHA / DataDome / login) cannot be automated.
This module keeps them in a dedicated queue, pauses for the human, re-checks the
page after the human completes the challenge, previews only verified answers and
submits only when every permitted check passes. A separate submission registry
makes the result idempotent and distinguishes *attempted* from *submitted* from
*independently verified*.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple
from urllib.parse import urlsplit

from sqlalchemy.orm import Session

from ... import models
from . import browser_client, knowledge
from .contracts import (
    ANSWER_APPROVED,
    FACT_NEEDS_USER_INPUT,
    FACT_USER_APPROVED,
    BrowserField,
    FactDraft,
    PageAnalysis,
    SubmissionResult,
)

# Statuses
BLOCKED = "blocked"
PAUSED_HUMAN = "paused_human"
READY = "ready"
PREPARED = "prepared"
AWAITING_INPUT = "awaiting_input"
SUBMITTING = "submitting"
SUBMITTED = "submitted"
VERIFIED = "verified"
UNCERTAIN = "uncertain"
MANUAL_FOLLOWUP = "manual_followup"
FAILED = "failed"
SKIPPED = "skipped"

PORTALS = ("greenhouse", "smartrecruiters", "enterprise_login", "direct", "generic")

PORTAL_BLOCK = {
    "greenhouse": ("captcha", "Solve the CAPTCHA in Chrome"),
    "smartrecruiters": ("datadome", "Complete the DataDome check in Chrome"),
    "enterprise_login": ("login", "Sign in to the employer portal in Chrome"),
    "direct": ("none", "Review and submit"),
    "generic": ("none", "Review and submit"),
}

# Candidate rules from the Phase 5 directive. These are explicitly supplied by
# the user, therefore USER_APPROVED (never inferred by the agent).
_CANDIDATE_RULES: List[Tuple[str, str, Any, str, str]] = [
    # category, key, value, display, status
    ("preferences", "last_drawn_salary", 800000, "INR 8 LPA (last drawn)", FACT_USER_APPROVED),
    ("preferences", "employment_status", "Not employed", "Not employed", FACT_USER_APPROVED),
    ("preferences", "current_salary", None, "Not employed - no current salary", FACT_USER_APPROVED),
    ("preferences", "expected_ctc", 1900000, "INR 19 LPA expected", FACT_USER_APPROVED),
    ("preferences", "availability", "Immediate", "Immediately available", FACT_USER_APPROVED),
    ("preferences", "notice_period", "0", "Immediate", FACT_USER_APPROVED),
    ("preferences", "tech_torch_usd_hourly", None, "UNKNOWN - requires user input", FACT_NEEDS_USER_INPUT),
    ("preferences", "weekday_ai_current_salary", None, "Requires user completion", FACT_NEEDS_USER_INPUT),
]

_SALARY_PATTERNS = {
    "expected": re.compile(r"expected|expectation|ctc|desired|target", re.I),
    "last_drawn": re.compile(r"last\s*drawn|previous\s*salary|last\s*salary|drawn", re.I),
    "current": re.compile(r"current\s*(salary|ctc|compensation)|present\s*salary", re.I),
}

_UNKNOWN_COMPANIES = {
    "techtorch": "TechTorch hourly USD rate is UNKNOWN - user must provide it",
}
_USER_COMPLETION_COMPANIES = {
    "weekday ai": "Weekday AI current-salary field must be completed by the user",
    "weekday": "Weekday current-salary field must be completed by the user",
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> Optional[str]:
    try:
        return sha256_bytes(path.read_bytes())
    except OSError:
        return None


def _canonical_url(url: str) -> str:
    from .queue import canonical_url

    return canonical_url(url)


def idempotency_key_for(url: str, external_id: Optional[str] = None) -> str:
    ext = (external_id or "").strip()
    if ext:
        return f"assisted:ext:{ext}"[:250]
    return "assisted:url:" + hashlib.sha256(_canonical_url(url).encode()).hexdigest()[:40]


# ---------------------------------------------------------------------------
# Facts
# ---------------------------------------------------------------------------
def seed_candidate_facts(db: Session, user_id: int) -> int:
    """Store the Phase 5 candidate rules as approved/needs-input facts."""
    facts = 0
    for category, key, value, display, status in _CANDIDATE_RULES:
        try:
            knowledge.upsert_fact(
                db,
                user_id,
                FactDraft(
                    category=category,
                    key=key,
                    value=value,
                    display_value=display,
                    status=status,
                    confidence=1.0 if status == FACT_USER_APPROVED else None,
                    source_document="phase5_user_directive",
                    source_excerpt="User-supplied candidate rules for human-assisted execution",
                    provenance={"origin": "phase5_directive"},
                ),
            )
            facts += 1
        except Exception:  # noqa: BLE001 - one bad fact must not stop seeding
            continue
    db.flush()
    return facts


def _facts_map(db: Session, user_id: int) -> Dict[str, str]:
    try:
        return knowledge.approved_fact_map(db, user_id)
    except Exception:  # noqa: BLE001 - fall back to profile identity only
        return {}


# ---------------------------------------------------------------------------
# Queue
# ---------------------------------------------------------------------------
def derive_portal(portal_type: str, url: str = "") -> str:
    portal = (portal_type or "").strip().lower()
    if portal in PORTALS:
        return portal
    host = (urlsplit(url).hostname or "").lower() if url else ""
    if "greenhouse" in host:
        return "greenhouse"
    if "smartrecruiters" in host:
        return "smartrecruiters"
    if any(part in host for part in ("workday", "taleo", "icims", "successfactors")):
        return "enterprise_login"
    return "direct"


def blocked_code(portal_type: str) -> str:
    return PORTAL_BLOCK.get(portal_type, ("none", "Review and submit"))[0]


def required_action_for(status: str, portal_type: str) -> str:
    if status in {BLOCKED, PAUSED_HUMAN}:
        return PORTAL_BLOCK.get(portal_type, ("none", "Complete the check in Chrome"))[1]
    if status == AWAITING_INPUT:
        return "Answer the missing information in the dashboard"
    if status in {READY, PREPARED}:
        return "Preview answers, then submit"
    if status == SUBMITTED:
        return "Verify the submission"
    if status == UNCERTAIN:
        return "Check the employer site manually; do not retry automatically"
    if status == VERIFIED:
        return "Done - independently verified"
    if status == MANUAL_FOLLOWUP:
        return "Follow up manually"
    return "Review"


def _company_block_reason(company: str, title: str) -> Optional[str]:
    haystack = f"{company} {title}".lower()
    for needle, reason in _UNKNOWN_COMPANIES.items():
        if needle in haystack:
            return reason
    for needle, reason in _USER_COMPLETION_COMPANIES.items():
        if needle in haystack:
            return reason
    return None


def create_item(
    db: Session,
    user_id: int,
    *,
    url: str,
    company: Optional[str] = None,
    title: Optional[str] = None,
    portal_type: str = "generic",
    match_score: Optional[float] = None,
    external_id: Optional[str] = None,
    status: Optional[str] = None,
    missing_information: Optional[List[str]] = None,
) -> Tuple[models.AgentAssistedItem, bool]:
    canonical = _canonical_url(url)
    if not canonical.startswith(("http://", "https://")):
        raise ValueError("url must be an absolute http(s) URL")
    key = idempotency_key_for(url, external_id)
    existing = (
        db.query(models.AgentAssistedItem)
        .filter(
            models.AgentAssistedItem.user_id == user_id,
            models.AgentAssistedItem.idempotency_key == key,
        )
        .first()
    )
    if existing is not None:
        return existing, False

    portal = derive_portal(portal_type, url)
    company_block = _company_block_reason(company or "", title or "")
    if company_block:
        status = AWAITING_INPUT
        code = "unknown_fact"
        missing = [company_block]
    else:
        status = status or (PAUSED_HUMAN if blocked_code(portal) != "none" else READY)
        code = blocked_code(portal) if status in {BLOCKED, PAUSED_HUMAN} else None
        missing = list(missing_information or [])

    item = models.AgentAssistedItem(
        user_id=user_id,
        external_id=(external_id or None),
        company=company,
        title=title,
        url=url,
        portal_type=portal,
        match_score=match_score,
        status=status,
        blocked_reason_code=code,
        required_action=required_action_for(status, portal),
        missing_information_json=json.dumps(missing) if missing else None,
        idempotency_key=key,
        verification_status="unverified",
    )
    db.add(item)
    db.flush()
    return item, True


def import_items(db: Session, user_id: int, rows: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    created = updated = skipped = 0
    errors: List[Dict[str, str]] = []
    for index, row in enumerate(rows):
        try:
            url = str(row.get("url") or row.get("Job_URL") or "").strip()
            if not url:
                skipped += 1
                continue
            item, was_created = create_item(
                db,
                user_id,
                url=url,
                company=row.get("company") or row.get("Company"),
                title=row.get("title") or row.get("Job_Title"),
                portal_type=str(row.get("portal_type") or row.get("Portal") or "generic"),
                match_score=float(row["match_score"]) if row.get("match_score") not in (None, "") else None,
                external_id=row.get("external_id") or row.get("Job_ID"),
            )
            created += 1 if was_created else 0
            updated += 0 if was_created else 1
        except Exception as exc:  # noqa: BLE001
            errors.append({"row": str(index), "error": f"{type(exc).__name__}: {exc}"[:200]})
    db.flush()
    return {"created": created, "updated": updated, "skipped": skipped, "errors": errors}


def seed_fixtures(db: Session, user_id: int, base_url: str = "http://127.0.0.1:8792") -> Dict[str, int]:
    """Create the 133-item disposable fixture queue from the Phase 5 brief.

    30 Greenhouse CAPTCHA + 22 SmartRecruiters/DataDome + 61 enterprise login +
    9 prepared + 11 missing-information items. All point at local mock fixtures;
    no real employer is contacted.
    """
    plan = [
        ("greenhouse", "captcha", "FX-CAPTCHA", 30, f"{base_url}/captcha.html"),
        ("smartrecruiters", "datadome", "FX-DATADOME", 22, f"{base_url}/datadome.html"),
        ("enterprise_login", "login", "FX-LOGIN", 61, f"{base_url}/login_wall.html"),
        ("direct", "prepared", "FX-PREPARED", 9, f"{base_url}/single_page.html"),
        ("direct", "missing_info", "FX-MISSING", 11, f"{base_url}/single_page.html"),
    ]
    created = 0
    for portal, kind, prefix, count, url in plan:
        for index in range(1, count + 1):
            external_id = f"{prefix}-{index:03d}"
            row_url = f"{url}?fixture={external_id}"
            if kind == "missing_info":
                item, was_created = create_item(
                    db,
                    user_id,
                    url=row_url,
                    company="Fixture Employer",
                    title="Senior Power BI Developer",
                    portal_type=portal,
                    external_id=external_id,
                    status=AWAITING_INPUT,
                    missing_information=["Work authorization confirmation required"],
                )
            else:
                item, was_created = create_item(
                    db,
                    user_id,
                    url=row_url,
                    company="Fixture Employer",
                    title="Senior Power BI Developer",
                    portal_type=portal,
                    external_id=external_id,
                    match_score=round(60 + (index % 35), 1),
                )
            if was_created:
                created += 1
    db.flush()
    return {"created": created}


def list_items(
    db: Session,
    user_id: int,
    *,
    status: Optional[str] = None,
    portal: Optional[str] = None,
    limit: int = 500,
) -> List[models.AgentAssistedItem]:
    query = db.query(models.AgentAssistedItem).filter(models.AgentAssistedItem.user_id == user_id)
    if status:
        query = query.filter(models.AgentAssistedItem.status == status)
    if portal:
        query = query.filter(models.AgentAssistedItem.portal_type == portal)
    return query.order_by(models.AgentAssistedItem.id.asc()).limit(min(max(limit, 1), 2000)).all()


def item_to_dict(item: models.AgentAssistedItem, *, include_preview: bool = False) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "id": item.id,
        "external_id": item.external_id,
        "company": item.company,
        "title": item.title,
        "url": item.url,
        "portal_type": item.portal_type,
        "match_score": item.match_score,
        "status": item.status,
        "required_action": item.required_action,
        "blocked_reason_code": item.blocked_reason_code,
        "verification_status": item.verification_status,
        "application_reference": item.application_reference,
        "submitted_at": item.submitted_at.isoformat() if item.submitted_at else None,
        "verified_at": item.verified_at.isoformat() if item.verified_at else None,
        "evidence_path": item.evidence_path,
        "evidence_sha256": item.evidence_sha256,
        "manual_followup": bool(item.manual_followup),
        "missing_information": json.loads(item.missing_information_json) if item.missing_information_json else [],
        "notes": item.notes,
    }
    if include_preview:
        payload["prepared_answers"] = (
            json.loads(item.prepared_answers_json) if item.prepared_answers_json else []
        )
    return payload


def counts(db: Session, user_id: int) -> Dict[str, Any]:
    rows = list_items(db, user_id, limit=2000)
    by_status: Dict[str, int] = {}
    by_portal: Dict[str, int] = {}
    for item in rows:
        by_status[item.status] = by_status.get(item.status, 0) + 1
        by_portal[item.portal_type] = by_portal.get(item.portal_type, 0) + 1
    registry_rows = (
        db.query(models.AgentSubmissionRegistry)
        .filter(models.AgentSubmissionRegistry.user_id == user_id)
        .all()
    )
    by_registry: Dict[str, int] = {}
    for row in registry_rows:
        by_registry[row.status] = by_registry.get(row.status, 0) + 1
    return {
        "total": len(rows),
        "by_status": by_status,
        "by_portal": by_portal,
        "attempted": len(registry_rows),
        "submitted_unverified": by_registry.get("submitted", 0) + by_registry.get("uncertain", 0),
        "verified": by_registry.get("verified", 0),
        "prepared": by_status.get(PREPARED, 0) + by_status.get(READY, 0),
        "blocked_human": by_status.get(BLOCKED, 0) + by_status.get(PAUSED_HUMAN, 0),
        "awaiting_input": by_status.get(AWAITING_INPUT, 0),
        "manual_followup": by_status.get(MANUAL_FOLLOWUP, 0) + by_status.get(UNCERTAIN, 0),
    }


# ---------------------------------------------------------------------------
# Page classification + identity check
# ---------------------------------------------------------------------------
def _challenge_of(page: PageAnalysis) -> Optional[str]:
    raw = page.raw or {}
    challenge = str(raw.get("challenge_type") or "")
    if challenge == "datadome":
        return "datadome"
    if page.captcha_detected:
        return "captcha"
    if page.login_required:
        return "login"
    return None


def _identity_matches(item: models.AgentAssistedItem, page: PageAnalysis) -> Tuple[bool, str]:
    """Confirm we are on the right employer/job and not a generic error page."""
    if not page.url:
        return False, "No page URL to verify"
    host = (urlsplit(page.url).hostname or "").lower()
    if not host:
        return False, "Page URL has no host"
    haystack = f"{page.title} {page.body_text}".lower()
    company = (item.company or "").strip().lower()
    title = (item.title or "").strip().lower()
    if company and company not in {"fixture employer"} and company.split()[0] not in haystack:
        # Fixtures use a generic company label; real items must show the employer.
        if not any(token in haystack for token in company.split() if len(token) > 3):
            return False, f"Page does not mention the expected employer ({item.company})"
    if title and not any(token in haystack for token in title.split() if len(token) > 3):
        return False, "Page does not mention the expected job title"
    return True, "identity confirmed"


def open_in_chrome(
    db: Session, user_id: int, item: models.AgentAssistedItem, browser: Optional[browser_client.BrowserClientProtocol] = None
) -> Dict[str, Any]:
    browser = browser or browser_client.BrowserClient(timeout=120)
    opened = browser.open_session(item.url)
    session_id = opened.get("session_id") or ""
    page: PageAnalysis = opened.get("page") or PageAnalysis(url=item.url)
    item.browser_session_id = session_id or None
    challenge = _challenge_of(page)
    if challenge:
        item.status = PAUSED_HUMAN
        item.blocked_reason_code = challenge
        item.required_action = required_action_for(PAUSED_HUMAN, item.portal_type)
        item.notes = f"Blocked by {challenge}; complete it in Chrome, then Resume."
    else:
        ok, reason = _identity_matches(item, page)
        item.status = READY if ok else AWAITING_INPUT
        item.blocked_reason_code = None if ok else "identity_mismatch"
        item.required_action = required_action_for(item.status, item.portal_type)
        item.notes = reason
    db.flush()
    return {
        "session_id": session_id,
        "status": item.status,
        "required_action": item.required_action,
        "page": page.to_dict(),
        "challenge": challenge,
    }


def pause(item: models.AgentAssistedItem, reason: str = "Paused for human verification") -> Dict[str, Any]:
    if item.status in {SUBMITTED, VERIFIED, UNCERTAIN}:
        return {"paused": False, "detail": f"Cannot pause a {item.status} application"}
    item.status = PAUSED_HUMAN
    item.required_action = required_action_for(PAUSED_HUMAN, item.portal_type)
    item.notes = reason[:1000]
    return {"paused": True, "status": item.status}


def resume(
    db: Session,
    user_id: int,
    item: models.AgentAssistedItem,
    browser: Optional[browser_client.BrowserClientProtocol] = None,
) -> Dict[str, Any]:
    """Re-check the page after the human says they finished the check.

    Resuming never assumes success: it inspects the live page, re-verifies the
    employer/job identity and only moves to ready/prepared when the legitimate
    application form is accessible.
    """
    browser = browser or browser_client.BrowserClient(timeout=120)
    page: Optional[PageAnalysis] = None
    if item.browser_session_id:
        try:
            page = browser.analyze(item.browser_session_id)
        except (browser_client.BrowserError, browser_client.BrowserUnavailable):
            page = None
    if page is None:
        opened = browser.open_session(item.url)
        item.browser_session_id = opened.get("session_id") or None
        page = opened.get("page")

    challenge = _challenge_of(page) if page else "captcha"
    if challenge:
        item.status = PAUSED_HUMAN
        item.blocked_reason_code = challenge
        item.required_action = required_action_for(PAUSED_HUMAN, item.portal_type)
        item.notes = f"Still blocked by {challenge}; complete it in Chrome."
        db.flush()
        return {"resumed": False, "status": item.status, "reason": item.notes}

    ok, reason = _identity_matches(item, page)
    if not ok:
        item.status = AWAITING_INPUT
        item.blocked_reason_code = "identity_mismatch"
        item.notes = reason
        db.flush()
        return {"resumed": False, "status": item.status, "reason": reason}

    if not page.fields and not page.submit_selectors:
        item.status = AWAITING_INPUT
        item.notes = "No application form detected on the current page"
        db.flush()
        return {"resumed": False, "status": item.status, "reason": item.notes}

    item.blocked_reason_code = None
    missing = json.loads(item.missing_information_json) if item.missing_information_json else []
    if missing:
        item.status = AWAITING_INPUT
    else:
        item.status = READY
    item.required_action = required_action_for(item.status, item.portal_type)
    item.notes = "Verification check completed; application form is accessible."
    db.flush()
    return {"resumed": True, "status": item.status, "page": page.to_dict()}


# ---------------------------------------------------------------------------
# Answers preview
# ---------------------------------------------------------------------------
def _salary_answer(question: str, facts: Dict[str, str]) -> Tuple[Optional[str], Optional[str], str]:
    """Classify a compensation question and answer it under the Phase 5 rules.

    Precedence matters: "current salary (CTC)" contains both "current" and "CTC",
    and "last drawn" must never be reported as the current salary.
    """
    q = (question or "").lower()
    expected = facts.get("preferences.expected_ctc") or "INR 19 LPA expected"
    last_drawn = facts.get("preferences.last_drawn_salary") or "INR 8 LPA (last drawn)"
    status = facts.get("preferences.employment_status") or "Not employed"

    if any(phrase in q for phrase in ("last drawn", "last salary", "previous salary", "previous ctc", "drawn salary")):
        return str(last_drawn), "preferences.last_drawn_salary", ""
    if ("current" in q or "present" in q) and any(word in q for word in ("salary", "ctc", "compensation", "pay")):
        return str(status), "preferences.employment_status", ""
    if any(word in q for word in ("expected", "expectation", "desired", "target")) or "ctc" in q:
        return str(expected), "preferences.expected_ctc", ""
    return None, None, "Salary question is ambiguous - user must choose"


def build_prepared_answers(
    db: Session, user_id: int, item: models.AgentAssistedItem, page: Optional[PageAnalysis] = None
) -> List[Dict[str, Any]]:
    """Build an answer preview from approved facts only.

    Only *required* questions that cannot be answered populate
    ``missing_information_json`` (and therefore block submission). Optional cover
    letters/LinkedIn/start-date fields are shown as ``optional_skipped`` so a human
    can fill them in Chrome without blocking an otherwise valid application.
    """
    facts = _facts_map(db, user_id)
    answers: List[Dict[str, Any]] = []
    questions: List[Dict[str, Any]] = []
    if page is not None:
        for field in page.fields:
            if field.field_type == "file":
                continue
            questions.append(
                {
                    "question": field.label or field.name or field.selector,
                    "required": bool(field.required),
                }
            )
    if not questions:
        questions = [
            {"question": "Full name", "required": True},
            {"question": "Email address", "required": True},
            {"question": "Phone", "required": False},
            {"question": "Current location", "required": False},
            {"question": "Expected CTC", "required": False},
            {"question": "Notice period", "required": False},
        ]

    for entry in questions:
        question = str(entry["question"])
        required = bool(entry.get("required"))
        lowered = question.lower()
        value: Optional[str] = None
        source: Optional[str] = None
        blocked: Optional[str] = None
        if "name" in lowered:
            value, source = facts.get("personal.full_name"), "personal.full_name"
        elif "email" in lowered:
            value, source = facts.get("contact.email"), "contact.email"
        elif "phone" in lowered or "mobile" in lowered:
            value, source = facts.get("contact.phone"), "contact.phone"
        elif "location" in lowered and "relocat" not in lowered:
            value, source = facts.get("personal.location"), "personal.location"
        elif "salary" in lowered or "ctc" in lowered or "compensation" in lowered:
            value, source, blocked = _salary_answer(question, facts)
        elif "notice" in lowered:
            value, source = facts.get("preferences.notice_period"), "preferences.notice_period"
        elif "authoriz" in lowered or "visa" in lowered:
            value, source = facts.get("preferences.work_authorization"), "preferences.work_authorization"
        elif "available" in lowered or "start date" in lowered:
            value, source = facts.get("preferences.availability"), "preferences.availability"
        elif "linkedin" in lowered or "portfolio" in lowered or "website" in lowered:
            value, source = facts.get("contact.linkedin_url"), "contact.linkedin_url"
        else:
            blocked = "No approved answer for this question"
        if value and not blocked:
            status = "approved"
        elif required:
            status = "needs_user_input"
        else:
            status = "optional_skipped"
        answers.append(
            {
                "question": question,
                "required": required,
                "answer": value,
                "source_fact": source,
                "status": status,
                "blocked_reason": blocked if status != "approved" else None,
            }
        )

    company_block = _company_block_reason(item.company or "", item.title or "")
    required_missing = [
        answer["blocked_reason"] or f"Required answer missing: {answer['question']}"
        for answer in answers
        if answer["required"] and answer["status"] != "approved"
    ]
    item.prepared_answers_json = json.dumps(
        {"answers": answers, "company_rule": company_block}, ensure_ascii=False
    )[:20000]
    missing = required_missing + ([company_block] if company_block else [])
    item.missing_information_json = json.dumps(missing) if missing else None
    db.flush()
    return answers


def preview(db: Session, user_id: int, item: models.AgentAssistedItem) -> Dict[str, Any]:
    page: Optional[PageAnalysis] = None
    if item.browser_session_id:
        try:
            browser = browser_client.BrowserClient(timeout=60)
            page = browser.analyze(item.browser_session_id)
        except Exception:  # noqa: BLE001 - preview works without a live session
            page = None
    answers = build_prepared_answers(db, user_id, item, page)
    ready = [a for a in answers if a["status"] == "approved"]
    return {
        "item": item_to_dict(item),
        "answers": answers,
        "prepared": len(ready),
        "total": len(answers),
        "missing": [a for a in answers if a["status"] != "approved"],
        "company_rule": _company_block_reason(item.company or "", item.title or ""),
    }


# ---------------------------------------------------------------------------
# Submission + verification
# ---------------------------------------------------------------------------
def _registry_entry(db: Session, user_id: int, item: models.AgentAssistedItem) -> models.AgentSubmissionRegistry:
    row = (
        db.query(models.AgentSubmissionRegistry)
        .filter(
            models.AgentSubmissionRegistry.user_id == user_id,
            models.AgentSubmissionRegistry.idempotency_key == item.idempotency_key,
        )
        .first()
    )
    if row is None:
        row = models.AgentSubmissionRegistry(
            user_id=user_id,
            assisted_item_id=item.id,
            idempotency_key=item.idempotency_key,
            portal_type=item.portal_type,
            company=item.company,
            title=item.title,
            status="attempted",
        )
        db.add(row)
        db.flush()
    return row


def validate_submission(
    db: Session, user_id: int, item: models.AgentAssistedItem
) -> Tuple[bool, List[str]]:
    blockers: List[str] = []
    registry = (
        db.query(models.AgentSubmissionRegistry)
        .filter(
            models.AgentSubmissionRegistry.user_id == user_id,
            models.AgentSubmissionRegistry.idempotency_key == item.idempotency_key,
        )
        .first()
    )
    if registry is not None and registry.status in {"submitted", "verified", "uncertain"}:
        blockers.append(f"A submission is already recorded as '{registry.status}' - refusing to duplicate it")
    if item.status in {SUBMITTED, VERIFIED, UNCERTAIN}:
        blockers.append(f"Item is already '{item.status}'")
    if item.status not in {READY, PREPARED}:
        blockers.append(f"Item must be ready/prepared before submitting (currently '{item.status}')")
    company_block = _company_block_reason(item.company or "", item.title or "")
    if company_block:
        blockers.append(company_block)
    missing = json.loads(item.missing_information_json) if item.missing_information_json else []
    if missing:
        blockers.append("Missing information remains: " + "; ".join(str(m) for m in missing)[:300])
    if item.blocked_reason_code in {"captcha", "datadome", "login"}:
        blockers.append(f"Still blocked by {item.blocked_reason_code}")
    return (not blockers), blockers


def submit(
    db: Session,
    user_id: int,
    item: models.AgentAssistedItem,
    browser: Optional[browser_client.BrowserClientProtocol] = None,
) -> Dict[str, Any]:
    ok, blockers = validate_submission(db, user_id, item)
    if not ok:
        return {"submitted": False, "blocked": True, "blockers": blockers, "status": item.status}

    browser = browser or browser_client.BrowserClient(timeout=180)
    registry = _registry_entry(db, user_id, item)
    # Re-check the live page right before clicking: never submit a page that shows
    # a challenge, login wall or missing form.
    page: Optional[PageAnalysis] = None
    if item.browser_session_id:
        try:
            page = browser.analyze(item.browser_session_id)
        except (browser_client.BrowserError, browser_client.BrowserUnavailable):
            page = None
    if page is None:
        return {
            "submitted": False,
            "blocked": True,
            "blockers": ["The browser session is gone; open the application again and re-verify"],
            "status": item.status,
        }
    challenge = _challenge_of(page)
    if challenge:
        item.status = PAUSED_HUMAN
        item.blocked_reason_code = challenge
        registry.status = "blocked"
        db.flush()
        return {"submitted": False, "blocked": True, "blockers": [f"Page shows {challenge}"], "status": item.status}
    if not page.submit_selectors:
        registry.status = "blocked"
        db.flush()
        return {"submitted": False, "blocked": True, "blockers": ["No submit control on the current page"], "status": item.status}

    # Populate only verified answers before clicking submit. Required fields that
    # remain unanswered (or a required résumé upload with no file) block the submit
    # instead of letting the browser silently reject it.
    preview_answers = build_prepared_answers(db, user_id, item, page)
    values: List[Dict[str, str]] = []
    for answer in preview_answers:
        if answer["status"] != "approved" or not answer.get("answer"):
            continue
        field = next(
            (
                f
                for f in page.fields
                if (f.label or f.name or "") == answer["question"]
            ),
            None,
        )
        if field is None:
            continue
        # Date inputs only accept YYYY-MM-DD; never force "Immediate" into one.
        if (field.field_type or "").lower() == "date" and not re.fullmatch(
            r"\d{4}-\d{2}-\d{2}", str(answer["answer"]).strip()
        ):
            continue
        values.append({"selector": field.selector, "value": str(answer["answer"])})
    uploads: List[Dict[str, str]] = []
    if page.upload_selectors:
        try:
            from . import submission as submission_mod

            resume = submission_mod.pick_resume(db, user_id)
            resume_path = submission_mod.materialize_resume(db, user_id, resume) if resume else None
        except Exception:  # noqa: BLE001 - the human may upload manually
            resume_path = None
        if resume_path is not None:
            uploads.append({"selector": page.upload_selectors[0], "path": str(resume_path)})
        elif any(f.field_type == "file" and f.required for f in page.fields):
            registry.status = "blocked"
            db.flush()
            return {
                "submitted": False,
                "blocked": True,
                "blockers": ["A required résumé upload has no file available; add a résumé or upload it in Chrome"],
                "status": item.status,
            }
    if values or uploads:
        try:
            fill = browser.fill(item.browser_session_id, values=values, uploads=uploads)
            required_selectors = {
                f.selector for f in page.fields if f.required
            }
            required_failures = [
                failure for failure in fill.failed if failure.get("selector") in required_selectors
            ]
            if required_failures or (not fill.ok and required_failures):
                return {
                    "submitted": False,
                    "blocked": True,
                    "blockers": [
                        "Could not fill required answers: "
                        + "; ".join(
                            f"{f.get('selector')}: {f.get('error')}" for f in required_failures
                        )[:300]
                    ],
                    "status": item.status,
                }
            page = fill.page or page
        except (browser_client.BrowserError, browser_client.BrowserUnavailable) as exc:
            return {"submitted": False, "blocked": True, "blockers": [f"Could not fill the form: {exc}"], "status": item.status}
    if page.captcha_detected or page.login_required:
        item.status = PAUSED_HUMAN
        item.blocked_reason_code = _challenge_of(page) or "captcha"
        registry.status = "blocked"
        db.flush()
        return {"submitted": False, "blocked": True, "blockers": ["A challenge reappeared while filling; paused"], "status": item.status}

    item.status = SUBMITTING
    db.flush()
    result: SubmissionResult = browser.submit(item.browser_session_id, authorized=True)
    now = _now()
    if result.submitted and result.confirmation_detected:
        item.status = SUBMITTED
        item.verification_status = "submitted_unverified"
        item.application_reference = (result.reference or "")[:512] or None
        item.submitted_at = now
        item.evidence_path = result.evidence_path
        item.required_action = "Verify the submission"
        registry.status = "submitted"
        registry.submitted_at = now
        registry.application_reference = item.application_reference
        registry.evidence_path = result.evidence_path
        db.flush()
        return {
            "submitted": True,
            "confirmed": True,
            "status": item.status,
            "reference": item.application_reference,
            "evidence_path": item.evidence_path,
            "next": "Call verify to record independent verification + SHA-256",
        }
    if result.submitted:
        # The click happened but there is no authoritative confirmation. Never retry
        # automatically; the operator must check the employer site.
        item.status = UNCERTAIN
        item.verification_status = "uncertain"
        item.notes = result.blocked_reason or "Submit click performed without confirmation evidence"
        item.submitted_at = now
        item.required_action = required_action_for(UNCERTAIN, item.portal_type)
        registry.status = "uncertain"
        registry.submitted_at = now
        registry.notes = item.notes
        db.flush()
        return {
            "submitted": True,
            "confirmed": False,
            "status": item.status,
            "warning": "Uncertain outcome recorded. Do NOT retry automatically.",
        }
    item.status = READY
    registry.status = "blocked"
    registry.notes = result.blocked_reason
    db.flush()
    return {"submitted": False, "confirmed": False, "blocked": True, "blockers": [result.blocked_reason or "Submit was blocked"]}


def verify(
    db: Session,
    user_id: int,
    item: models.AgentAssistedItem,
    browser: Optional[browser_client.BrowserClientProtocol] = None,
) -> Dict[str, Any]:
    """Independently verify a submission and store timestamped evidence + SHA-256.

    A click is never enough: verification requires a confirmation page/text or an
    application reference on the live page after submission.
    """
    if item.status not in {SUBMITTED, UNCERTAIN} and item.verification_status != "submitted_unverified":
        return {"verified": False, "reason": f"Item is '{item.status}', not awaiting verification"}
    browser = browser or browser_client.BrowserClient(timeout=120)
    if not item.browser_session_id:
        return {"verified": False, "reason": "No browser session to verify"}
    try:
        page = browser.analyze(item.browser_session_id)
    except (browser_client.BrowserError, browser_client.BrowserUnavailable) as exc:
        return {"verified": False, "reason": f"Could not read the confirmation page: {exc}"}
    text = (page.body_text or "").lower()
    url_lower = (page.url or "").lower()
    strong_text = any(
        marker in text
        for marker in (
            "thank you for applying",
            "application submitted",
            "application received",
            "we have received your application",
            "successfully applied",
            "your application has been",
        )
    )
    success_url = any(
        marker in url_lower
        for marker in ("thank-you", "thankyou", "success", "confirmation", "applied", "application-submitted")
    )
    # A reference is only evidence together with a success page/message; a fixture
    # or marketing page can mention a reference without being a confirmation.
    confirmed = strong_text or success_url
    reference = item.application_reference
    match = re.search(r"app-\d{4}-\d{4,}", text, re.I)
    if match and not reference and confirmed:
        reference = match.group(0).upper()
    if not confirmed:
        return {"verified": False, "reason": "No authoritative confirmation page or message on the live page"}

    evidence_path = item.evidence_path
    if not evidence_path:
        evidence_path = browser.screenshot(item.browser_session_id)
    digest = None
    if evidence_path:
        path = Path(evidence_path)
        if not path.is_absolute():
            path = Path.cwd() / path
        digest = sha256_file(path)
    if not digest:
        # Bind verification to the confirmation text when no screenshot exists.
        digest = sha256_bytes(f"{item.url}|{reference}|{page.url}|{page.title}".encode())

    now = _now()
    item.status = VERIFIED
    item.verification_status = "verified"
    item.verified_at = now
    item.application_reference = (reference or "")[:512] or None
    item.evidence_path = evidence_path
    item.evidence_sha256 = digest
    item.required_action = required_action_for(VERIFIED, item.portal_type)
    registry = _registry_entry(db, user_id, item)
    registry.status = "verified"
    registry.verified_at = now
    registry.application_reference = item.application_reference
    registry.evidence_path = evidence_path
    registry.evidence_sha256 = digest
    db.flush()
    return {
        "verified": True,
        "status": item.status,
        "reference": item.application_reference,
        "evidence_path": evidence_path,
        "evidence_sha256": digest,
    }


def mark_followup(db: Session, item: models.AgentAssistedItem, note: str = "Manual follow-up required") -> Dict[str, Any]:
    item.status = MANUAL_FOLLOWUP
    item.verification_status = "manual_followup"
    item.manual_followup = True
    item.notes = note[:2000]
    item.required_action = required_action_for(MANUAL_FOLLOWUP, item.portal_type)
    db.flush()
    return {"status": item.status, "manual_followup": True}


def registry_rows(db: Session, user_id: int, limit: int = 500) -> List[Dict[str, Any]]:
    rows = (
        db.query(models.AgentSubmissionRegistry)
        .filter(models.AgentSubmissionRegistry.user_id == user_id)
        .order_by(models.AgentSubmissionRegistry.id.desc())
        .limit(min(max(limit, 1), 2000))
        .all()
    )
    return [
        {
            "id": row.id,
            "assisted_item_id": row.assisted_item_id,
            "idempotency_key": row.idempotency_key,
            "portal_type": row.portal_type,
            "company": row.company,
            "title": row.title,
            "status": row.status,
            "application_reference": row.application_reference,
            "evidence_path": row.evidence_path,
            "evidence_sha256": row.evidence_sha256,
            "attempted_at": row.attempted_at.isoformat() if row.attempted_at else None,
            "submitted_at": row.submitted_at.isoformat() if row.submitted_at else None,
            "verified_at": row.verified_at.isoformat() if row.verified_at else None,
        }
        for row in rows
    ]


def reconcile(db: Session, user_id: int) -> Dict[str, Any]:
    """Reconcile the queue against the submission registry.

    The Phase 5 brief refers to a pre-existing 1,306-record reconciliation. No such
    registry/workbook exists in this repository (verified), so this function
    reports what it can prove from the local registry and explicitly flags the
    missing external source instead of inventing numbers.
    """
    items = list_items(db, user_id, limit=2000)
    registry = (
        db.query(models.AgentSubmissionRegistry)
        .filter(models.AgentSubmissionRegistry.user_id == user_id)
        .all()
    )
    registry_by_key = {row.idempotency_key: row for row in registry}
    mismatches: List[Dict[str, Any]] = []
    for item in items:
        row = registry_by_key.get(item.idempotency_key)
        if row is None and item.status in {SUBMITTED, VERIFIED, UNCERTAIN}:
            mismatches.append({"item_id": item.id, "problem": "terminal item without a registry row"})
        if row is not None and row.status == "verified" and item.status != VERIFIED:
            mismatches.append({"item_id": item.id, "problem": "registry verified but item not verified"})
    duplicate_keys = [
        key for key in {row.idempotency_key for row in registry}
        if sum(1 for row in registry if row.idempotency_key == key) > 1
    ]
    return {
        "queue_total": len(items),
        "registry_total": len(registry),
        "registry_by_status": {status: sum(1 for row in registry if row.status == status) for status in {row.status for row in registry}},
        "mismatches": mismatches,
        "duplicate_registry_keys": duplicate_keys,
        "external_reconciliation": {
            "available": False,
            "expected_records": 1306,
            "reason": "No workbook/submission registry/1,306-record reconciliation exists in this repository. "
                      "The source must be supplied by the operator before it can be reconciled.",
        },
    }
