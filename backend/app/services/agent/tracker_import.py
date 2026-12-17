"""Import and reconcile the real job tracker workbook (Phase 5 data intake).

The tracker workbook (``New Job Post (4).xlsx``) has one sheet, ``Job Tracker``,
with 1,306 rows whose ``Job Posting URL`` is an Excel ``HYPERLINK(...)`` formula.
This module reads that workbook **without openpyxl** (stdlib zipfile + ElementTree)
so it works in the project venv, extracts company/title/location/url/match/status,
classifies the portal, and builds the queue the human-assisted workflow consumes.

It never modifies the workbook, never contacts an employer, and never invents a
record. Everything is deterministic and idempotent by URL.
"""

from __future__ import annotations

import json
import re
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from . import assisted

_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
_T_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t"
_HYPERLINK_RE = re.compile(r'HYPERLINK\("([^"]+)"', re.I)

# The Phase 5 queue split the operator asked for.
QUEUE_TARGETS = {
    "greenhouse_captcha": 30,
    "smartrecruiters_datadome": 22,
    "enterprise_login": 61,
    "prepared": 9,
    "missing_information": 11,
}

_LOGIN_HOSTS = (
    "myworkdayjobs", "workday", "oraclecloud", "oracle.com", "taleo", "icims",
    "successfactors", "sapsf", "jobvite", "workable", "bamboohr", "ashbyhq",
    "lever.co", "jobs.smartrecruiters.com",
)


def classify_portal(url: str) -> str:
    host = (url or "").lower()
    if "greenhouse.io" in host:
        return "greenhouse"
    if "smartrecruiters.com" in host:
        return "smartrecruiters"
    if any(token in host for token in _LOGIN_HOSTS):
        return "enterprise_login"
    return "direct"


def _shared_strings(zf: zipfile.ZipFile) -> List[str]:
    if "xl/sharedStrings.xml" not in zf.namelist():
        return []
    root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
    return [
        "".join(t.text or "" for t in si.iter(_T_NS))
        for si in root.findall("m:si", _NS)
    ]


def _cell_values(row: ET.Element, shared: List[str]) -> Dict[str, Tuple[str, Optional[str]]]:
    out: Dict[str, Tuple[str, Optional[str]]] = {}
    for cell in row.findall("m:c", _NS):
        ref = cell.get("r") or ""
        match = re.match(r"([A-Z]+)", ref)
        if not match:
            continue
        col = match.group(1)
        formula_el = cell.find("m:f", _NS)
        value_el = cell.find("m:v", _NS)
        value = value_el.text if value_el is not None else ""
        if cell.get("t") == "s" and value is not None:
            try:
                value = shared[int(value)]
            except (ValueError, IndexError):
                pass
        out[col] = (str(value or ""), (formula_el.text if formula_el is not None else None))
    return out


def _allowed_tracker_roots() -> List[Path]:
    """Directories the tracker reader may read from.

    The API accepts a file path, so it must not become an arbitrary local-file
    reader (``.xlsx`` can carry formulas, and path traversal would expose other
    workbooks). Roots come from ``JOBPILOT_TRACKER_DIRS`` (os.pathsep separated)
    plus the operator's Downloads folder and the repo's ``tmp`` directory.
    """
    import os

    roots: List[Path] = []
    configured = (os.environ.get("JOBPILOT_TRACKER_DIRS") or "").strip()
    for part in configured.split(os.pathsep):
        if part.strip():
            roots.append(Path(part.strip()).expanduser())
    downloads = Path.home() / "Downloads"
    if downloads.is_dir():
        roots.append(downloads)
    repo_tmp = Path(__file__).resolve().parents[4] / "tmp"
    roots.append(repo_tmp)
    return [root.resolve() for root in roots if root.exists()]


def resolve_tracker_path(raw: str) -> Path:
    """Resolve a user-supplied tracker path and refuse anything outside the roots."""
    candidate = Path(str(raw or "").strip()).expanduser()
    if not candidate.is_absolute():
        candidate = (Path.cwd() / candidate)
    resolved = candidate.resolve()
    roots = _allowed_tracker_roots()
    if not any(resolved == root or root in resolved.parents for root in roots):
        raise PermissionError(
            "Tracker path is outside the allowed directories. Put the workbook in Downloads "
            "(or set JOBPILOT_TRACKER_DIRS) and try again."
        )
    if resolved.suffix.lower() not in {".xlsx", ".xlsm"}:
        raise ValueError("Tracker must be an .xlsx/.xlsm workbook")
    return resolved


def read_tracker_workbook(path: Path, *, enforce_roots: bool = True) -> List[Dict[str, Any]]:
    """Read a tracker workbook into plain records. Read-only; never writes."""
    if enforce_roots:
        path = resolve_tracker_path(str(path))
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"Tracker workbook not found: {path}")
    with zipfile.ZipFile(path) as zf:
        shared = _shared_strings(zf)
        sheet_names = re.findall(r'<sheet name="([^"]+)"', zf.read("xl/workbook.xml").decode("utf-8", "replace"))
        sheet_index = 1
        for index, name in enumerate(sheet_names, start=1):
            if "job tracker" in name.lower() or name.lower().strip() in {"jobs", "applications", "sheet1"}:
                sheet_index = index
                break
        root = ET.fromstring(zf.read(f"xl/worksheets/sheet{sheet_index}.xml"))
        rows = root.findall(".//m:sheetData/m:row", _NS)

    records: List[Dict[str, Any]] = []
    headers: Dict[str, str] = {}
    for row in rows:
        cells = _cell_values(row, shared)
        if not headers:
            for col, (value, _formula) in cells.items():
                headers[col] = value.strip()
            continue
        title = next((value for key, value in headers.items() if key.lower().startswith("job title")), "")
        if not title:
            title = cells.get("D", ("", None))[0]
        company = next((value for key, value in headers.items() if "company" in key.lower()), "")
        if not company:
            company = cells.get("C", ("", None))[0]
        url = ""
        for col, (_value, formula) in cells.items():
            if formula:
                match = _HYPERLINK_RE.search(formula)
                if match:
                    url = match.group(1)
                    break
        if not url:
            for col, (value, _formula) in cells.items():
                if str(value).lower().startswith(("http://", "https://")):
                    url = str(value)
                    break
        if not url:
            continue
        records.append(
            {
                "company": company.strip(),
                "title": title.strip(),
                "location": cells.get("E", ("", None))[0].strip(),
                "url": url.strip(),
                "match_score": cells.get("H", ("", None))[0].strip(),
                "status": cells.get("K", ("", None))[0].strip(),
                "batch": cells.get("B", ("", None))[0].strip(),
                "sno": cells.get("A", ("", None))[0].strip(),
                "portal_type": classify_portal(url),
            }
        )
    return records


def summarize(records: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    rows = list(records)
    portals = Counter(row.get("portal_type", "direct") for row in rows)
    unique_urls = len({row["url"] for row in rows})
    return {
        "total": len(rows),
        "unique_urls": unique_urls,
        "duplicate_urls": len(rows) - unique_urls,
        "by_portal": dict(portals),
        "by_company": len({row.get("company", "") for row in rows if row.get("company")}),
        "match_gte_070": sum(
            1 for row in rows
            if str(row.get("match_score") or "").replace("%", "").strip()
            and _safe_float(row.get("match_score")) >= 0.70
        ),
    }


def _safe_float(value: Any) -> float:
    try:
        return float(str(value).replace("%", "").strip())
    except (TypeError, ValueError):
        return 0.0


def build_queue_plan(
    records: List[Dict[str, Any]],
    *,
    targets: Optional[Dict[str, int]] = None,
) -> Dict[str, List[Dict[str, Any]]]:
    """Select the Phase 5 queue split from the tracker.

    Deterministic: highest match score first, then tracker order. Each item is
    used once. If the tracker has fewer of a category than the target, the plan
    reports what is available instead of padding with invented rows.
    """
    targets = dict(targets or QUEUE_TARGETS)
    ordered = sorted(
        records,
        key=lambda row: (-_safe_float(row.get("match_score")), str(row.get("sno") or "")),
    )
    buckets: Dict[str, List[Dict[str, Any]]] = {key: [] for key in targets}
    used: set[str] = set()

    def take(bucket: str, predicate, limit: int) -> None:
        for row in ordered:
            if len(buckets[bucket]) >= limit:
                return
            url = row["url"]
            if url in used:
                continue
            if predicate(row):
                buckets[bucket].append(row)
                used.add(url)

    take("greenhouse_captcha", lambda r: r["portal_type"] == "greenhouse", targets["greenhouse_captcha"])
    take("smartrecruiters_datadome", lambda r: r["portal_type"] == "smartrecruiters", targets["smartrecruiters_datadome"])
    take("enterprise_login", lambda r: r["portal_type"] == "enterprise_login", targets["enterprise_login"])
    take("prepared", lambda r: r["portal_type"] == "direct", targets["prepared"])
    # Missing-information: the next direct items after prepared, labelled as such.
    take("missing_information", lambda r: r["portal_type"] == "direct", targets["missing_information"])
    return buckets


def import_plan(
    db,
    user_id: int,
    plan: Dict[str, List[Dict[str, Any]]],
    *,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Create assisted items for a plan. Idempotent by URL/external_id."""
    created = 0
    updated = 0
    errors: List[Dict[str, str]] = []
    per_bucket: Dict[str, int] = {}
    for bucket, rows in plan.items():
        per_bucket[bucket] = len(rows)
        for row in rows:
            if dry_run:
                continue
            try:
                if bucket == "prepared":
                    item, was_created = assisted.create_item(
                        db,
                        user_id,
                        url=row["url"],
                        company=row.get("company") or "Unknown",
                        title=row.get("title") or "Unknown",
                        portal_type="direct",
                        match_score=_safe_float(row.get("match_score")) or None,
                        external_id=f"TRACKER-{row.get('sno') or ''}"[:128] or None,
                        status=assisted.READY,
                    )
                elif bucket == "missing_information":
                    item, was_created = assisted.create_item(
                        db,
                        user_id,
                        url=row["url"],
                        company=row.get("company") or "Unknown",
                        title=row.get("title") or "Unknown",
                        portal_type="direct",
                        match_score=_safe_float(row.get("match_score")) or None,
                        external_id=f"TRACKER-M-{row.get('sno') or ''}"[:128] or None,
                        status=assisted.AWAITING_INPUT,
                        missing_information=["Confirm work authorization and application-specific questions"],
                    )
                else:
                    portal = {
                        "greenhouse_captcha": "greenhouse",
                        "smartrecruiters_datadome": "smartrecruiters",
                        "enterprise_login": "enterprise_login",
                    }.get(bucket, row.get("portal_type") or "direct")
                    item, was_created = assisted.create_item(
                        db,
                        user_id,
                        url=row["url"],
                        company=row.get("company") or "Unknown",
                        title=row.get("title") or "Unknown",
                        portal_type=portal,
                        match_score=_safe_float(row.get("match_score")) or None,
                        external_id=f"TRACKER-{row.get('sno') or ''}"[:128] or None,
                    )
                created += 1 if was_created else 0
                updated += 0 if was_created else 1
            except Exception as exc:  # noqa: BLE001 - one bad row must not abort the import
                errors.append({"bucket": bucket, "url": row.get("url", "")[:200], "error": f"{type(exc).__name__}: {exc}"[:200]})
    if not dry_run:
        db.flush()
    return {
        "created": created,
        "updated": updated,
        "errors": errors,
        "per_bucket": per_bucket,
        "dry_run": dry_run,
    }


def reconcile_plan(plan: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
    """Compare the requested split with what the tracker can actually supply."""
    available = {
        "greenhouse": 0, "smartrecruiters": 0, "enterprise_login": 0, "direct": 0,
    }
    for rows in plan.values():
        for row in rows:
            available[row["portal_type"]] = available.get(row["portal_type"], 0) + 1
    requested = {
        "greenhouse_captcha": QUEUE_TARGETS["greenhouse_captcha"],
        "smartrecruiters_datadome": QUEUE_TARGETS["smartrecruiters_datadome"],
        "enterprise_login": QUEUE_TARGETS["enterprise_login"],
        "prepared": QUEUE_TARGETS["prepared"],
        "missing_information": QUEUE_TARGETS["missing_information"],
    }
    return {
        "requested": requested,
        "selected": {bucket: len(rows) for bucket, rows in plan.items()},
        "available_by_portal": available,
        "shortfalls": {
            bucket: requested[bucket] - len(plan[bucket])
            for bucket in requested
            if len(plan[bucket]) < requested[bucket]
        },
    }


def reconcile_tracker(
    db,
    user_id: int,
    records: List[Dict[str, Any]],
    plan: Optional[Dict[str, List[Dict[str, Any]]]] = None,
) -> Dict[str, Any]:
    """Reconcile the 1,306-row tracker against the local assisted queue/registry.

    Read-only. Reports the tracker inventory, URL duplicates, how many tracker
    rows are present in the local queue (by canonical URL), and the queue's own
    status counts. Never modifies data and never invents a match.
    """
    from ... import models as app_models
    from . import queue as queue_mod

    tracker_summary = summarize(records)
    tracker_urls = {queue_mod.canonical_url(row["url"]) for row in records}
    local_items = assisted.list_items(db, user_id, limit=5000)
    local_by_url = {queue_mod.canonical_url(item.url): item for item in local_items}
    matched = tracker_urls & set(local_by_url)
    from ... import models as app_models

    registry = (
        db.query(app_models.AgentSubmissionRegistry)
        .filter_by(user_id=user_id)
        .all()
    )
    registry_by_status: Dict[str, int] = {}
    for row in registry:
        registry_by_status[row.status] = registry_by_status.get(row.status, 0) + 1
    queue_counts = assisted.counts(db, user_id)
    return {
        "tracker": tracker_summary,
        "local_queue": {
            "total": len(local_items),
            "in_tracker": len(matched),
            "not_in_tracker": len(set(local_by_url) - tracker_urls),
            "by_status": queue_counts["by_status"],
            "by_portal": queue_counts["by_portal"],
            "prepared": queue_counts["prepared"],
            "blocked_human": queue_counts["blocked_human"],
            "awaiting_input": queue_counts["awaiting_input"],
        },
        "registry": {
            "total": len(registry),
            "by_status": registry_by_status,
        },
        "plan": reconcile_plan(plan) if plan is not None else None,
        "consistency": {
            "unique_tracker_urls": len(tracker_urls),
            "duplicate_tracker_urls": tracker_summary["duplicate_urls"],
            "tracker_rows": len(records),
        },
    }
