"""``POST /resumes/{id}/reparse`` must not leave stale sections behind.

Confirmed defect (audit finding I2): re-parsing only upserted sections that the
new extraction produced, so a section that disappeared from the document (an old
``awards`` list, for example) stayed in the database and kept rendering in the
review UI as if it were still in the résumé.
"""

from __future__ import annotations

import json


def _auth(client, email: str = "reparse350@example.com"):
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPass123", "full_name": "Reparse User"},
    )
    if resp.status_code == 409:
        resp = client.post(
            "/api/v1/auth/login",
            data={"username": email, "password": "StrongPass123"},
        )
    assert resp.status_code in {200, 201}, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


RESUME_TEXT = b"""Priya Nair
Senior Power BI Developer | Noida, India
priya.nair@example.com

SUMMARY
BI engineer with 7 years of experience.

WORK EXPERIENCE
Contoso Analytics Pvt Ltd
Senior Power BI Developer | Mar 2022 - Present
- Built Power BI semantic models using DAX.

EDUCATION
Delhi Technological University - B.Tech in Computer Science - 2012 to 2016

SKILLS
Power BI, DAX, SQL
"""


def test_reparse_retires_a_stale_section(client, test_db):
    headers = _auth(client, "reparse-stale@example.com")
    upload = client.post(
        "/api/v1/resumes/upload",
        headers=headers,
        files={"file": ("resume.txt", RESUME_TEXT, "text/plain")},
        data={"title": "Reparse resume"},
    )
    assert upload.status_code == 201, upload.text
    resume_id = upload.json()["id"]

    # Simulate a section that exists in the database but not in the document
    # (exactly what an older parse can leave behind).
    from backend.app import models

    session = test_db()
    try:
        session.add(
            models.ResumeSection(
                resume_id=resume_id,
                section_type="awards",
                title="Awards",
                content=json.dumps(["Employee of the Year 2019"]),
                order_index=9,
                is_active=True,
            )
        )
        session.commit()
    finally:
        session.close()

    before = {
        row["section_type"]
        for row in client.get(f"/api/v1/resumes/{resume_id}/sections", headers=headers).json()["sections"]
    }
    assert "awards" in before

    reparse = client.post(f"/api/v1/resumes/{resume_id}/reparse", headers=headers)
    assert reparse.status_code == 200, reparse.text
    assert reparse.json()["experience_count"] >= 1

    after_rows = client.get(f"/api/v1/resumes/{resume_id}/sections", headers=headers).json()["sections"]
    after = {row["section_type"] for row in after_rows}
    assert "awards" not in after, "a stale section must not survive a re-parse"
    # Sections the document really has are still there.
    assert {"experience", "education", "skills"} <= after
    experience = next(row for row in after_rows if row["section_type"] == "experience")
    assert any(
        str(entry.get("company", "")).startswith("Contoso")
        for entry in experience["content"]
    )


def test_reparse_keeps_the_uploaded_original(client):
    headers = _auth(client, "reparse-original@example.com")
    upload = client.post(
        "/api/v1/resumes/upload",
        headers=headers,
        files={"file": ("resume.txt", RESUME_TEXT, "text/plain")},
        data={"title": "Original resume"},
    )
    assert upload.status_code == 201, upload.text
    resume_id = upload.json()["id"]

    first = client.get(f"/api/v1/resumes/{resume_id}/download", headers=headers)
    assert first.status_code == 200
    assert client.post(f"/api/v1/resumes/{resume_id}/reparse", headers=headers).status_code == 200
    second = client.get(f"/api/v1/resumes/{resume_id}/download", headers=headers)
    assert second.status_code == 200
    assert first.content == second.content, "re-parsing must never modify the stored original"
