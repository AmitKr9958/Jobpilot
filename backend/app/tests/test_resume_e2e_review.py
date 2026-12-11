"""End-to-end résumé upload → extract → review → correct → persist (3.5.0).

Drives the real API with real generated DOCX/PDF bytes, verifying that the
employment history the user sees is the employment history stored, and that
manual corrections survive a re-read.
"""

from __future__ import annotations

import io

import pytest


def _register(client, email: str):
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPass123", "full_name": "Resume User"},
    )
    if resp.status_code == 409:
        # Re-login to get a *fresh* session for the same account.
        resp = client.post(
            "/api/v1/auth/login",
            data={"username": email, "password": "StrongPass123"},
        )
    assert resp.status_code in {200, 201}, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


JOB_LINES = [
    "Priya Nair",
    "Senior Data Engineer | Bengaluru, India",
    "priya.nair@example.com | +91 90000 11111",
    "SUMMARY",
    "Data engineer focused on streaming pipelines and warehouse modelling.",
    "WORK EXPERIENCE",
    "Contoso Analytics Pvt Ltd",
    "Senior Data Engineer | Mar 2022 - Present",
    "Bengaluru, India",
    "- Built Kafka and Spark streaming pipelines handling 2M events per hour.",
    "- Reduced warehouse cost by 28%.",
    "Northwind Data Solutions",
    "Data Engineer | Jan 2019 to Feb 2022",
    "- Developed Airflow DAGs and dbt models in Snowflake.",
    "Adventure Works",
    "Data Analyst | Jun 2016 - Dec 2018",
    "- Automated monthly reporting in SQL and Tableau.",
    "EDUCATION",
    "Delhi Technological University - B.Tech in Computer Science - 2012 to 2016",
    "SKILLS",
    "Python, SQL, Spark, Kafka, Airflow, dbt, Snowflake",
    "CERTIFICATIONS",
    "Google Cloud Professional Data Engineer",
]


def _docx_bytes(lines):
    import docx

    doc = docx.Document()
    for line in lines:
        doc.add_paragraph(line)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _upload(client, headers, data, filename="resume.docx", mime=None):
    return client.post(
        "/api/v1/resumes/upload",
        headers=headers,
        files={
            "file": (
                filename,
                data,
                mime or "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
        data={"title": "Priya Nair Master Resume"},
    )


def test_docx_upload_extracts_employment_history(client):
    headers = _register(client, "e2e-resume@example.com")
    resp = _upload(client, headers, _docx_bytes(JOB_LINES))
    assert resp.status_code == 201, resp.text
    resume_id = resp.json()["id"]

    sections = client.get(f"/api/v1/resumes/{resume_id}/sections", headers=headers)
    assert sections.status_code == 200, sections.text
    by_type = {row["section_type"]: row["content"] for row in sections.json()["sections"]}

    experience = by_type.get("experience") or []
    assert isinstance(experience, list)
    assert len(experience) >= 2, experience

    companies = " ".join(str(e.get("company", "")) for e in experience)
    assert "Contoso" in companies
    assert "Northwind" in companies

    first = next(e for e in experience if "Contoso" in str(e.get("company", "")))
    assert first.get("designation")
    assert first.get("start_date")
    assert first.get("is_current") is True

    assert by_type.get("skills")
    assert by_type.get("education")


def test_reparse_replaces_sections_and_keeps_original(client):
    headers = _register(client, "e2e-reparse@example.com")
    data = _docx_bytes(JOB_LINES)
    resp = _upload(client, headers, data)
    assert resp.status_code == 201, resp.text
    resume_id = resp.json()["id"]

    reparsed = client.post(f"/api/v1/resumes/{resume_id}/reparse", headers=headers)
    assert reparsed.status_code == 200, reparsed.text
    body = reparsed.json()
    assert body["resume_id"] == resume_id
    assert body["experience_count"] >= 2
    assert body["sections"]["experience"]

    # The original document must still be downloadable byte-for-byte.
    download = client.get(f"/api/v1/resumes/{resume_id}/download", headers=headers)
    assert download.status_code == 200
    assert download.content == data, "the original upload was modified by parsing"


def test_manual_employment_correction_persists(client):
    headers = _register(client, "e2e-correct@example.com")
    resp = _upload(client, headers, _docx_bytes(JOB_LINES))
    resume_id = resp.json()["id"]

    corrected = [
        {
            "company": "Contoso Analytics Pvt Ltd",
            "designation": "Lead Data Engineer",
            "start_date": "2022-03",
            "end_date": None,
            "is_current": True,
            "location": "Bengaluru, India",
            "responsibilities": ["Owned the streaming platform."],
            "achievements": ["Cut warehouse cost by 28%."],
            "technologies": ["Kafka", "Spark"],
            "metrics": ["28%"],
        },
        {
            "company": "Northwind Data Solutions",
            "designation": "Data Engineer",
            "start_date": "2019-01",
            "end_date": "2022-02",
            "is_current": False,
            "location": "",
            "responsibilities": ["Built Airflow DAGs."],
            "achievements": [],
            "technologies": ["Airflow", "dbt", "Snowflake"],
            "metrics": [],
        },
    ]
    put = client.put(
        f"/api/v1/resumes/{resume_id}/sections/experience",
        headers=headers,
        json={"entries": corrected},
    )
    assert put.status_code == 200, put.text
    assert put.json()["experience_count"] == 2

    # Re-read through a *new* session (same user) to prove persistence.
    fresh = _register(client, "e2e-correct@example.com")
    sections = client.get(f"/api/v1/resumes/{resume_id}/sections", headers=fresh)
    by_type = {row["section_type"]: row["content"] for row in sections.json()["sections"]}
    stored = by_type["experience"]
    assert len(stored) == 2
    assert stored[0]["designation"] == "Lead Data Engineer"
    assert stored[0]["is_current"] is True
    assert stored[1]["company"] == "Northwind Data Solutions"
    assert "Airflow" in stored[1]["technologies"]


def test_experience_correction_is_ownership_scoped(client):
    owner = _register(client, "e2e-owner@example.com")
    other = _register(client, "e2e-other@example.com")
    resp = _upload(client, owner, _docx_bytes(JOB_LINES))
    resume_id = resp.json()["id"]

    assert client.post(f"/api/v1/resumes/{resume_id}/reparse", headers=other).status_code == 404
    assert (
        client.put(
            f"/api/v1/resumes/{resume_id}/sections/experience",
            headers=other,
            json={"entries": [{"company": "Hijack Inc", "designation": "X"}]},
        ).status_code
        == 404
    )


def test_experience_validation_rejects_bad_dates(client):
    headers = _register(client, "e2e-validate@example.com")
    resume_id = _upload(client, headers, _docx_bytes(JOB_LINES)).json()["id"]
    bad = client.put(
        f"/api/v1/resumes/{resume_id}/sections/experience",
        headers=headers,
        json={"entries": [{"company": "X", "designation": "Y", "start_date": "March 2022"}]},
    )
    assert bad.status_code == 422
    empty = client.put(
        f"/api/v1/resumes/{resume_id}/sections/experience",
        headers=headers,
        json={"entries": [{"company": "", "designation": ""}]},
    )
    assert empty.status_code == 422


def test_pdf_upload_extracts_multiple_employers(client):
    """A real PDF must produce per-employer records through the HTTP API."""
    from backend.app.tests.test_resume_parsing_fixtures import _pdf_bytes

    headers = _register(client, "e2e-pdf@example.com")
    data = _pdf_bytes([JOB_LINES[:16], JOB_LINES[16:]])
    resp = _upload(client, headers, data, filename="resume.pdf", mime="application/pdf")
    assert resp.status_code == 201, resp.text
    resume_id = resp.json()["id"]
    sections = client.get(f"/api/v1/resumes/{resume_id}/sections", headers=headers)
    by_type = {row["section_type"]: row["content"] for row in sections.json()["sections"]}
    experience = by_type.get("experience") or []
    companies = " ".join(str(e.get("company", "")) for e in experience)
    assert "Contoso" in companies
    assert "Northwind" in companies
    assert len(experience) >= 2
