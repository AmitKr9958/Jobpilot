"""Shared contracts for the JobPilot 4.0 autonomous application agent.

This module is the integration boundary between four independently developed
parts of the system. **Do not change these dataclasses or function signatures
without coordinating**, because other modules and tests depend on them.

Parts and their modules:
    browser service (Node)   <-> backend/app/services/agent/browser_client.py
    knowledge engine             backend/app/services/agent/knowledge.py
    screening engine             backend/app/services/agent/screening.py
    Google Sheets queue          backend/app/services/agent/sheets.py
    orchestrator / worker        backend/app/services/agent/{queue,eligibility,submission,worker}.py
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

# ---------------------------------------------------------------------------
# Fact statuses (spec section 5)
# ---------------------------------------------------------------------------
FACT_VERIFIED = "VERIFIED"
FACT_USER_APPROVED = "USER_APPROVED"
FACT_INFERRED = "INFERRED"
FACT_NEEDS_USER_INPUT = "NEEDS_USER_INPUT"
FACT_CONFLICTING = "CONFLICTING_INFORMATION"
FACT_EXPIRED = "EXPIRED"

USABLE_FACT_STATUSES = frozenset({FACT_VERIFIED, FACT_USER_APPROVED})

# ---------------------------------------------------------------------------
# Job / application statuses
# ---------------------------------------------------------------------------
JOB_PENDING = "pending"
JOB_PROCESSING = "processing"
JOB_AWAITING_INPUT = "awaiting_input"
JOB_READY = "ready_to_submit"
JOB_SUBMITTED = "submitted"
JOB_UNCONFIRMED = "unconfirmed"
JOB_FAILED = "failed"
JOB_SKIPPED = "skipped"
JOB_DUPLICATE = "duplicate"
JOB_BLOCKED = "blocked"

ANSWER_APPROVED = "approved"
ANSWER_NEEDS_INPUT = "needs_user_input"
ANSWER_REJECTED = "rejected"
ANSWER_CONFLICTING = "conflicting"

# ---------------------------------------------------------------------------
# Browser / form representation
# ---------------------------------------------------------------------------
@dataclass
class BrowserField:
    """One fillable control discovered on an application page."""

    selector: str
    label: str = ""
    field_type: str = "text"  # text|textarea|select|radio|checkbox|file|date|number|email|tel|url
    required: bool = False
    options: List[str] = field(default_factory=list)
    max_length: Optional[int] = None
    name: Optional[str] = None
    current_value: Optional[str] = None
    visible: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return {
            "selector": self.selector,
            "label": self.label,
            "field_type": self.field_type,
            "required": self.required,
            "options": list(self.options),
            "max_length": self.max_length,
            "name": self.name,
            "current_value": self.current_value,
            "visible": self.visible,
        }


@dataclass
class PageAnalysis:
    """What the browser service saw on the current page."""

    url: str
    title: str = ""
    ats_platform: str = "generic"
    ats_confidence: float = 0.0
    fields: List[BrowserField] = field(default_factory=list)
    submit_selectors: List[str] = field(default_factory=list)
    upload_selectors: List[str] = field(default_factory=list)
    login_required: bool = False
    captcha_detected: bool = False
    multi_step: bool = False
    step_label: Optional[str] = None
    body_text: str = ""
    screenshot_path: Optional[str] = None
    raw: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "url": self.url,
            "title": self.title,
            "ats_platform": self.ats_platform,
            "ats_confidence": self.ats_confidence,
            "fields": [f.to_dict() for f in self.fields],
            "submit_selectors": list(self.submit_selectors),
            "upload_selectors": list(self.upload_selectors),
            "login_required": self.login_required,
            "captcha_detected": self.captcha_detected,
            "multi_step": self.multi_step,
            "step_label": self.step_label,
            "body_text": self.body_text[:8000],
            "screenshot_path": self.screenshot_path,
            "raw": self.raw,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PageAnalysis":
        fields = []
        for item in data.get("fields") or []:
            fields.append(
                BrowserField(
                    selector=str(item.get("selector") or ""),
                    label=str(item.get("label") or ""),
                    field_type=str(item.get("field_type") or "text"),
                    required=bool(item.get("required")),
                    options=[str(o) for o in (item.get("options") or [])],
                    max_length=item.get("max_length"),
                    name=item.get("name"),
                    current_value=item.get("current_value"),
                    visible=bool(item.get("visible", True)),
                )
            )
        return cls(
            url=str(data.get("url") or ""),
            title=str(data.get("title") or ""),
            ats_platform=str(data.get("ats_platform") or "generic"),
            ats_confidence=float(data.get("ats_confidence") or 0.0),
            fields=fields,
            submit_selectors=[str(s) for s in (data.get("submit_selectors") or [])],
            upload_selectors=[str(s) for s in (data.get("upload_selectors") or [])],
            login_required=bool(data.get("login_required")),
            captcha_detected=bool(data.get("captcha_detected")),
            multi_step=bool(data.get("multi_step")),
            step_label=data.get("step_label"),
            body_text=str(data.get("body_text") or ""),
            screenshot_path=data.get("screenshot_path"),
            raw=data.get("raw") or {},
        )


@dataclass
class FillResult:
    ok: bool
    filled: int = 0
    failed: List[Dict[str, str]] = field(default_factory=list)
    page: Optional[PageAnalysis] = None
    message: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ok": self.ok,
            "filled": self.filled,
            "failed": self.failed,
            "page": self.page.to_dict() if self.page else None,
            "message": self.message,
        }


@dataclass
class SubmissionResult:
    submitted: bool
    confirmation_detected: bool = False
    confirmation_text: str = ""
    reference: Optional[str] = None
    final_url: Optional[str] = None
    evidence_path: Optional[str] = None
    blocked_reason: Optional[str] = None
    raw: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "submitted": self.submitted,
            "confirmation_detected": self.confirmation_detected,
            "confirmation_text": self.confirmation_text,
            "reference": self.reference,
            "final_url": self.final_url,
            "evidence_path": self.evidence_path,
            "blocked_reason": self.blocked_reason,
            "raw": self.raw,
        }


# ---------------------------------------------------------------------------
# Knowledge engine contract
# ---------------------------------------------------------------------------
@dataclass
class FactDraft:
    category: str
    key: str
    value: Any
    display_value: str = ""
    status: str = FACT_NEEDS_USER_INPUT
    confidence: Optional[float] = None
    source_document: Optional[str] = None
    source_excerpt: Optional[str] = None
    provenance: Dict[str, Any] = field(default_factory=dict)


@dataclass
class FactView:
    id: int
    category: str
    key: str
    value: Any
    display_value: str
    status: str
    confidence: Optional[float] = None
    source_document: Optional[str] = None
    verified_at: Any = None
    approved_at: Any = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "category": self.category,
            "key": self.key,
            "value": self.value,
            "display_value": self.display_value,
            "status": self.status,
            "confidence": self.confidence,
            "source_document": self.source_document,
            "verified_at": self.verified_at.isoformat() if self.verified_at else None,
            "approved_at": self.approved_at.isoformat() if self.approved_at else None,
        }


# ---------------------------------------------------------------------------
# Screening engine contract
# ---------------------------------------------------------------------------
@dataclass
class ScreenedAnswer:
    question_text: str
    category: str
    answer_text: Optional[str]
    status: str  # ANSWER_APPROVED | ANSWER_NEEDS_INPUT | ANSWER_CONFLICTING | ANSWER_REJECTED
    source_fact_keys: List[str] = field(default_factory=list)
    generated_by: str = "deterministic"
    model: Optional[str] = None
    reasoning: str = ""
    blocked_reason: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "question_text": self.question_text,
            "category": self.category,
            "answer_text": self.answer_text,
            "status": self.status,
            "source_fact_keys": list(self.source_fact_keys),
            "generated_by": self.generated_by,
            "model": self.model,
            "reasoning": self.reasoning,
            "blocked_reason": self.blocked_reason,
        }


# ---------------------------------------------------------------------------
# Google Sheets contract
# ---------------------------------------------------------------------------
SHEET_COLUMNS = [
    "Job_ID",
    "Company",
    "Job_Title",
    "Job_URL",
    "Location",
    "Job_Description",
    "Employment_Type",
    "Salary_Range",
    "Match_Score",
    "Application_Priority",
    "Application_Status",
    "Resume_Version",
    "Screening_Answers",
    "Missing_Information",
    "Application_Reference",
    "Submission_Date",
    "Last_Processed",
    "Error_Details",
]


@dataclass
class SheetRow:
    row_key: str  # stable identity: Job_ID when present, else 1-based row number
    values: Dict[str, str] = field(default_factory=dict)
    row_number: Optional[int] = None

    def get(self, column: str, default: str = "") -> str:
        return (self.values.get(column) or default).strip()


@dataclass
class SheetsStatus:
    configured: bool
    connected: bool
    spreadsheet_id: Optional[str] = None
    tab: Optional[str] = None
    last_sync_at: Any = None
    last_error: Optional[str] = None
    mode: str = "unconfigured"  # unconfigured | mock | google

    def to_dict(self) -> Dict[str, Any]:
        return {
            "configured": self.configured,
            "connected": self.connected,
            "spreadsheet_id": self.spreadsheet_id,
            "tab": self.tab,
            "last_sync_at": self.last_sync_at.isoformat() if self.last_sync_at else None,
            "last_error": self.last_error,
            "mode": self.mode,
        }


# ---------------------------------------------------------------------------
# Worker contract
# ---------------------------------------------------------------------------
@dataclass
class WorkerStatus:
    running: bool = False
    worker_id: Optional[str] = None
    pid: Optional[int] = None
    paused: bool = False
    emergency_stop: bool = False
    heartbeat_age_seconds: Optional[float] = None
    last_job_id: Optional[int] = None
    started_at: Any = None
    stats: Dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "running": self.running,
            "worker_id": self.worker_id,
            "pid": self.pid,
            "paused": self.paused,
            "emergency_stop": self.emergency_stop,
            "heartbeat_age_seconds": self.heartbeat_age_seconds,
            "last_job_id": self.last_job_id,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "stats": dict(self.stats),
        }
