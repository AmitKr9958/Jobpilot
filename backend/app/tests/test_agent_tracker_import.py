"""Phase 5 data-intake tests: real job-tracker workbook -> human-assisted queue.

Offline: builds a small tracker workbook in-process (same Excel ``HYPERLINK``
formula shape as the real ``New Job Post (4).xlsx``), then exercises the reader,
the 30/22/61/9/11 plan builder, idempotent import and reconciliation against the
database fixtures.
"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from backend.app import models
from backend.app.services.agent import assisted, tracker_import


def _build_tracker(path: Path, rows: list[dict]) -> Path:
    """Write a minimal xlsx with a Job Tracker sheet and HYPERLINK formulas."""
    headers = [
        "S.No.", "Batch Source", "Company Name", "Job Title", "Location",
        "Job Posting URL", "Date Found", "Match Score", "Key Matching Skills",
        "Job Posting Date", "Status", "",
    ]
    letters = "ABCDEFGHIJKL"

    def esc(text: str) -> str:
        return (
            str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;")
        )

    row_xml = []
    header_cells = "".join(
        f'<c r="{letters[i]}1" t="inlineStr"><is><t>{esc(value)}</t></is></c>'
        for i, value in enumerate(headers)
    )
    row_xml.append(f'<row r="1">{header_cells}</row>')
    for index, row in enumerate(rows, start=2):
        cells = [
            f'<c r="A{index}"><v>{row.get("sno", index)}</v></c>',
            f'<c r="B{index}" t="inlineStr"><is><t>Batch 1</t></is></c>',
            f'<c r="C{index}" t="inlineStr"><is><t>{esc(row["company"])}</t></is></c>',
            f'<c r="D{index}" t="inlineStr"><is><t>{esc(row["title"])}</t></is></c>',
            f'<c r="E{index}" t="inlineStr"><is><t>{esc(row.get("location", "Gurugram"))}</t></is></c>',
            f'<c r="F{index}" t="str"><f>HYPERLINK(&quot;{esc(row["url"])}&quot;, &quot;View Posting&quot;)</f><v>View Posting</v></c>',
            f'<c r="H{index}"><v>{row.get("match_score", 0.9)}</v></c>',
            f'<c r="K{index}" t="inlineStr"><is><t>{esc(row.get("status", "Open"))}</t></is></c>',
        ]
        row_xml.append(f'<row r="{index}">{"".join(cells)}</row>')

    sheet = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(row_xml)}</sheetData></worksheet>'
    )
    workbook = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="Job Tracker" sheetId="1" r:id="rId1"/></sheets></workbook>'
    )
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/workbook.xml", workbook)
        zf.writestr("xl/worksheets/sheet1.xml", sheet)
    return path


def _record(company: str, title: str, url: str, score: float = 0.9, sno: int = 1) -> dict:
    return {"company": company, "title": title, "url": url, "match_score": score, "sno": sno, "location": "Gurugram"}


def _new_user(db) -> int:
    user = models.User(email=f"tracker-{id(db)}@example.com", password_hash="x")
    db.add(user)
    db.flush()
    db.add(models.UserProfile(user_id=user.id, full_name="Tracker User", email="t@example.com"))
    db.commit()
    return user.id


@pytest.fixture(autouse=True)
def _allow_tmp_trackers(tmp_path, monkeypatch):
    """Treat this test's temp dir as the allowed tracker root."""
    monkeypatch.setenv("JOBPILOT_TRACKER_DIRS", str(tmp_path))


@pytest.fixture()
def db(test_db):
    session = test_db()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


def test_reads_hyperlink_formulas_and_classifies_portals(tmp_path):
    rows = [
        _record("Acme", "Senior Power BI Developer", "https://job-boards.greenhouse.io/acme/jobs/123", 0.95, 1),
        _record("Beta", "BI Lead", "https://jobs.smartrecruiters.com/Beta/7440001-bi-lead", 0.93, 2),
        _record("Gamma", "Fabric Analytics Engineer", "https://gamma.wd3.myworkdayjobs.com/en-US/careers/job/123", 0.91, 3),
        _record("Delta", "Data Analyst", "https://careers.delta.com/jobs/999", 0.88, 4),
    ]
    path = _build_tracker(tmp_path / "tracker.xlsx", rows)
    records = tracker_import.read_tracker_workbook(path)
    assert len(records) == 4
    assert records[0]["url"] == "https://job-boards.greenhouse.io/acme/jobs/123"
    assert records[0]["portal_type"] == "greenhouse"
    assert records[1]["portal_type"] == "smartrecruiters"
    assert records[2]["portal_type"] == "enterprise_login"
    assert records[3]["portal_type"] == "direct"
    assert records[0]["match_score"] == "0.95"


def test_missing_file_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        tracker_import.read_tracker_workbook(tmp_path / "nope.xlsx")


def test_plan_selects_exact_split_and_never_duplicates(tmp_path):
    rows = []
    sno = 0
    for index in range(40):
        sno += 1
        rows.append(_record("GH Co", "Power BI Dev", f"https://job-boards.greenhouse.io/gh/jobs/{index}", 0.9, sno))
    for index in range(30):
        sno += 1
        rows.append(_record("SR Co", "BI Lead", f"https://jobs.smartrecruiters.com/SR/{index}", 0.9, sno))
    for index in range(80):
        sno += 1
        rows.append(_record("Ent Co", "BI Manager", f"https://ent.wd3.myworkdayjobs.com/job/{index}", 0.9, sno))
    for index in range(40):
        sno += 1
        rows.append(_record("Direct Co", "Analyst", f"https://careers.direct.com/jobs/{index}", 0.9, sno))
    path = _build_tracker(tmp_path / "tracker.xlsx", rows)
    records = tracker_import.read_tracker_workbook(path)
    plan = tracker_import.build_queue_plan(records)
    assert {bucket: len(items) for bucket, items in plan.items()} == tracker_import.QUEUE_TARGETS
    selected_urls = [row["url"] for items in plan.values() for row in items]
    assert len(selected_urls) == len(set(selected_urls)) == 133
    # portals respected
    assert all(row["portal_type"] == "greenhouse" for row in plan["greenhouse_captcha"])
    assert all(row["portal_type"] == "smartrecruiters" for row in plan["smartrecruiters_datadome"])
    assert all(row["portal_type"] == "enterprise_login" for row in plan["enterprise_login"])


def test_plan_reports_shortfalls_instead_of_padding(tmp_path):
    rows = [_record("GH Co", "Dev", "https://job-boards.greenhouse.io/gh/jobs/1", 0.9, 1)]
    path = _build_tracker(tmp_path / "tracker.xlsx", rows)
    records = tracker_import.read_tracker_workbook(path)
    plan = tracker_import.build_queue_plan(records)
    rec = tracker_import.reconcile_plan(plan)
    assert len(plan["greenhouse_captcha"]) == 1
    assert rec["shortfalls"]["greenhouse_captcha"] == 29
    assert sum(len(v) for v in plan.values()) == 1


def test_import_is_idempotent_and_maps_statuses(tmp_path, db):
    user_id = _new_user(db)
    rows = [
        _record("GH Co", "Senior Power BI Developer", "https://job-boards.greenhouse.io/gh/jobs/1", 0.95, 1),
        _record("SR Co", "BI Lead", "https://jobs.smartrecruiters.com/SR/2", 0.94, 2),
        _record("Ent Co", "BI Manager", "https://ent.wd3.myworkdayjobs.com/job/3", 0.93, 3),
        _record("Direct Co", "Analyst", "https://careers.direct.com/jobs/4", 0.92, 4),
        _record("Missing Co", "Data Analyst", "https://careers.direct.com/jobs/5", 0.91, 5),
    ]
    path = _build_tracker(tmp_path / "tracker.xlsx", rows)
    records = tracker_import.read_tracker_workbook(path)
    plan = tracker_import.build_queue_plan(records)
    # Only 2 direct rows exist: both go to "prepared"; "missing_information" gets 0
    # (shortfall reported, never padded with invented rows).
    assert len(plan["prepared"]) == 2
    assert len(plan["missing_information"]) == 0
    first = tracker_import.import_plan(db, user_id, plan)
    assert first["created"] == 5  # 1 GH + 1 SR + 1 Ent + 2 prepared
    second = tracker_import.import_plan(db, user_id, plan)
    assert second["created"] == 0 and second["updated"] == 5
    items = assisted.list_items(db, user_id, limit=100)
    assert len(items) == 5
    by_portal = {item.portal_type: item for item in items}
    assert by_portal["greenhouse"].status == assisted.PAUSED_HUMAN
    assert by_portal["smartrecruiters"].status == assisted.PAUSED_HUMAN
    assert by_portal["enterprise_login"].status == assisted.PAUSED_HUMAN
    assert by_portal["direct"].status == assisted.READY
    # no submissions are ever created by import
    counts = assisted.counts(db, user_id)
    assert counts["attempted"] == 0 and counts["verified"] == 0


def test_reconcile_tracker_against_local_queue(tmp_path, db):
    user_id = _new_user(db)
    rows = [
        _record("GH Co", "Senior Power BI Developer", "https://job-boards.greenhouse.io/gh/jobs/1", 0.95, 1),
        _record("Direct Co", "Analyst", "https://careers.direct.com/jobs/4", 0.92, 2),
    ]
    path = _build_tracker(tmp_path / "tracker.xlsx", rows)
    records = tracker_import.read_tracker_workbook(path)
    plan = tracker_import.build_queue_plan(records)
    tracker_import.import_plan(db, user_id, plan)
    report = tracker_import.reconcile_tracker(db, user_id, records, plan)
    assert report["tracker"]["total"] == 2
    assert report["local_queue"]["total"] == 2
    assert report["local_queue"]["in_tracker"] == 2
    assert report["local_queue"]["not_in_tracker"] == 0
    assert report["registry"]["total"] == 0
    assert report["consistency"]["tracker_rows"] == 2


def test_duplicate_tracker_urls_are_reported(tmp_path, db):
    user_id = _new_user(db)
    rows = [
        _record("GH Co", "Senior Power BI Developer", "https://job-boards.greenhouse.io/gh/jobs/1", 0.95, 1),
        _record("GH Co", "Senior Power BI Developer", "https://job-boards.greenhouse.io/gh/jobs/1", 0.95, 2),
    ]
    path = _build_tracker(tmp_path / "tracker.xlsx", rows)
    records = tracker_import.read_tracker_workbook(path)
    summary = tracker_import.summarize(records)
    assert summary["total"] == 2
    assert summary["unique_urls"] == 1
    assert summary["duplicate_urls"] == 1
    plan = tracker_import.build_queue_plan(records)
    assert len(plan["greenhouse_captcha"]) == 1  # the duplicate is not queued twice


def test_tracker_path_outside_allowed_roots_is_refused(tmp_path, monkeypatch):
    """The API path must not become an arbitrary local-file reader."""
    monkeypatch.setenv("JOBPILOT_TRACKER_DIRS", str(tmp_path))
    allowed = _build_tracker(tmp_path / "allowed.xlsx", [_record("A", "Dev", "https://careers.a.com/1")])
    assert tracker_import.resolve_tracker_path(str(allowed)) == allowed.resolve()
    with pytest.raises(PermissionError):
        tracker_import.resolve_tracker_path(r"C:\Windows\System32\drivers\etc\hosts")
    with pytest.raises(ValueError):
        tracker_import.resolve_tracker_path(str(tmp_path / "notes.txt"))


def test_read_tracker_workbook_enforces_roots(tmp_path, monkeypatch):
    monkeypatch.setenv("JOBPILOT_TRACKER_DIRS", str(tmp_path / "allowed-only"))
    (tmp_path / "allowed-only").mkdir()
    outside = _build_tracker(tmp_path / "outside.xlsx", [_record("A", "Dev", "https://careers.a.com/1")])
    with pytest.raises(PermissionError):
        tracker_import.read_tracker_workbook(outside)
    # Explicit opt-out is available for trusted internal callers/tests.
    records = tracker_import.read_tracker_workbook(outside, enforce_roots=False)
    assert len(records) == 1
