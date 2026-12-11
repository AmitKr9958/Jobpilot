"""Regression tests for two 3.5.0 defects found during live E2E verification.

1. ``POST /api/v1/search-history`` returned HTTP 500 because the router called
   ``services.search_history_add`` while the services package never re-exported
   it (``AttributeError`` at request time).  The companion
   ``test_service_reexports`` module guards the whole defect class; this test
   proves the endpoint itself works for a real authenticated user.
2. The product advertised "compare the original résumé with the tailored
   version", but the tailored output lives in ``resume_versions`` and no API
   could reach it, so only two *résumés* could be compared.  The
   ``/compare-version/{v_id}`` endpoint closes that gap.
"""

from __future__ import annotations

import io
import json

import pytest


def _auth(client, email: str = "compare350@example.com"):
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPass123", "full_name": "Compare User"},
    )
    if resp.status_code == 409:
        resp = client.post(
            "/api/v1/auth/login",
            data={"username": email, "password": "StrongPass123"},
        )
    assert resp.status_code in {200, 201}, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


RESUME_LINES = [
    "Priya Nair",
    "Senior Power BI Developer | Noida, India",
    "priya.nair@example.com | +91 90000 11111",
    "SUMMARY",
    "BI engineer with 7 years of experience delivering Power BI platforms.",
    "WORK EXPERIENCE",
    "Contoso Analytics Pvt Ltd",
    "Senior Power BI Developer | Mar 2022 - Present",
    "- Built Power BI semantic models using DAX and Power Query.",
    "- Reduced dashboard load time by 35%.",
    "Northwind Data Solutions",
    "BI Developer | Jan 2019 to Feb 2022",
    "- Developed SQL pipelines and Python ETL jobs.",
    "EDUCATION",
    "Delhi Technological University - B.Tech in Computer Science - 2012 to 2016",
    "SKILLS",
    "Power BI, DAX, Power Query, SQL, Python",
]


def _docx_bytes(lines) -> bytes:
    import docx

    doc = docx.Document()
    for line in lines:
        doc.add_paragraph(line)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def test_search_history_roundtrip(client):
    headers = _auth(client, "searchhistory350@example.com")

    created = client.post(
        "/api/v1/search-history",
        headers=headers,
        json={
            "query": "Power BI Developer",
            "filters_json": json.dumps({"remote": True, "posted_after": "2026-11-01"}),
            "result_count": 7,
        },
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["query"] == "Power BI Developer"
    assert body["result_count"] == 7
    assert body["created_at"], "created_at must be populated for the UI timeline"

    listed = client.get("/api/v1/search-history", headers=headers)
    assert listed.status_code == 200, listed.text
    rows = listed.json()
    assert any(row["query"] == "Power BI Developer" for row in rows)

    stats = client.get("/api/v1/search-history/stats", headers=headers)
    assert stats.status_code == 200, stats.text
    assert stats.json()["searches_this_month"] >= 1


def test_search_history_is_per_user(client):
    alice = _auth(client, "alice-search350@example.com")
    bob = _auth(client, "bob-search350@example.com")

    assert (
        client.post(
            "/api/v1/search-history",
            headers=alice,
            json={"query": "alice-only-query", "result_count": 1},
        ).status_code
        == 201
    )

    bob_rows = client.get("/api/v1/search-history", headers=bob).json()
    assert all(row["query"] != "alice-only-query" for row in bob_rows)


def test_compare_master_with_tailored_version(client):
    headers = _auth(client, "compareversion350@example.com")

    upload = client.post(
        "/api/v1/resumes/upload",
        headers=headers,
        files={
            "file": (
                "resume.docx",
                _docx_bytes(RESUME_LINES),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
        data={"title": "Master resume"},
    )
    assert upload.status_code == 201, upload.text
    resume_id = upload.json()["id"]

    tailored = {
        "summary": "BI engineer with 7 years of Power BI delivery experience.",
        "experience": [
            {
                "company": "Contoso Analytics Pvt Ltd",
                "designation": "Senior Power BI Developer",
                "responsibilities": ["Built Power BI semantic models using DAX"],
                "achievements": ["Reduced dashboard load time by 35%"],
            }
        ],
        "technical_skills": ["Power BI", "DAX", "SQL"],
    }
    version = client.post(
        f"/api/v1/resumes/{resume_id}/generate-version",
        headers=headers,
        json={
            "version_name": "Tailored for Senior Power BI Developer",
            "content": json.dumps(tailored),
            "content_json": json.dumps(tailored),
            "keyword_coverage": 0.8,
        },
    )
    assert version.status_code in {200, 201}, version.text
    version_id = version.json()["id"]

    comparison = client.get(
        f"/api/v1/resumes/{resume_id}/compare-version/{version_id}", headers=headers
    )
    assert comparison.status_code == 200, comparison.text
    body = comparison.json()
    assert body["compared_to"] == "tailored_version"
    assert body["version_id"] == version_id
    assert isinstance(body["sections"], list)
    assert isinstance(body["warnings"], list)
    assert body["summary"]["sections_changed"] >= 1
    # The tailored output drops sections (a subset), so removals must be visible.
    assert body["summary"]["removed"] >= 1

    # Advisory only: the master résumé must be untouched by a comparison.
    master_sections = client.get(
        f"/api/v1/resumes/{resume_id}/sections", headers=headers
    ).json()["sections"]
    by_type = {row["section_type"]: row["content"] for row in master_sections}
    assert "Contoso Analytics Pvt Ltd" in json.dumps(by_type.get("experience"))


def test_compare_version_rejects_foreign_version(client):
    owner = _auth(client, "owner-compare350@example.com")
    other = _auth(client, "other-compare350@example.com")

    upload = client.post(
        "/api/v1/resumes/upload",
        headers=owner,
        files={
            "file": (
                "resume.docx",
                _docx_bytes(RESUME_LINES),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
        data={"title": "Owner master"},
    )
    assert upload.status_code == 201, upload.text
    resume_id = upload.json()["id"]

    assert (
        client.get(
            f"/api/v1/resumes/{resume_id}/compare-version/1", headers=other
        ).status_code
        == 404
    ), "a résumé owned by another user must not be comparable"


def test_decoded_version_sections_map_ai_keys():
    """``technical_skills`` (AI output) must diff against ``skills`` (master)."""
    from backend.app.services.resume_compare import version_sections

    class _Version:
        content_json = json.dumps(
            {"technical_skills": ["Power BI", "DAX"], "experience": [{"company": "Contoso"}]}
        )
        content = ""

    sections = version_sections(_Version())
    assert sections["skills"] == ["Power BI", "DAX"]
    assert "Contoso" in sections["experience"]
