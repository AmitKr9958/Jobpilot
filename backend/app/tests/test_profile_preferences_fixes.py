"""Profile / preferences integrity fixes for 3.5.0.

Confirmed defects this file pins down:

* A brand-new account saw fabricated job preferences ("Delhi, Gurugram, Noida,
  Delhi NCR, Remote", invented skills) persisted and displayed as its own data.
* A brand-new account without a display name got HTTP 404 on
  ``GET /users/me/profile`` → a red "Profile not found" banner on the Profile tab.
* A saved LinkedIn/portfolio URL could never be cleared (empty string was
  coerced to ``None`` and then dropped by ``exclude_none``).
* Impossible employment/education dates (end before start, or a current role
  with an end date) were accepted.
* Nonsense profile data (``"not-an-email"``, ``-5`` years) was accepted.
* Employment corrected in résumé review never reached the Profile tab
  (``resume_sections`` and ``work_experience`` were disconnected stores).
"""

from __future__ import annotations

import io

import pytest


def _auth(client, email: str, full_name: str | None = "Profile User") -> dict:
    payload = {"email": email, "password": "StrongPass123"}
    if full_name is not None:
        payload["full_name"] = full_name
    resp = client.post("/api/v1/auth/register", json=payload)
    if resp.status_code == 409:
        resp = client.post(
            "/api/v1/auth/login",
            data={"username": email, "password": "StrongPass123"},
        )
    assert resp.status_code in {200, 201}, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_new_account_has_no_fabricated_preferences(client):
    headers = _auth(client, "prefs-empty@example.com")
    body = client.get("/api/v1/users/me/preferences", headers=headers).json()
    assert body["preferred_locations"] == ""
    assert body["employment_types"] == ""
    assert body["required_skills"] == ""
    assert body["required_technologies"] == ""
    # Sensible non-personal defaults are still allowed.
    assert body["auto_apply"] is False
    assert body["approval_required"] is True
    assert body["remote_allowed"] is True


def test_profile_is_provisioned_instead_of_404(client):
    # Registered without a display name: previously GET /me/profile returned 404.
    headers = _auth(client, "no-name@example.com", full_name=None)
    resp = client.get("/api/v1/users/me/profile", headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["full_name"] == ""
    assert body["headline"] is None
    # Provisioning is idempotent.
    again = client.get("/api/v1/users/me/profile", headers=headers)
    assert again.status_code == 200
    assert again.json()["id"] == body["id"]


def test_clearing_a_saved_url_works(client):
    headers = _auth(client, "clear-url@example.com")
    created = client.put(
        "/api/v1/users/me/profile",
        headers=headers,
        json={
            "full_name": "Clear URL",
            "linkedin_url": "https://www.linkedin.com/in/example",
            "portfolio_url": "https://example.com/portfolio",
        },
    )
    assert created.status_code == 200, created.text

    cleared = client.put(
        "/api/v1/users/me/profile",
        headers=headers,
        json={
            "full_name": "Clear URL",
            "linkedin_url": "",
            "portfolio_url": "",
        },
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["linkedin_url"] in {None, ""}
    assert cleared.json()["portfolio_url"] in {None, ""}
    fetched = client.get("/api/v1/users/me/profile", headers=headers).json()
    assert fetched["linkedin_url"] in {None, ""}
    assert fetched["portfolio_url"] in {None, ""}


def test_profile_rejects_invalid_email_and_experience(client):
    headers = _auth(client, "invalid-profile@example.com")
    bad_email = client.put(
        "/api/v1/users/me/profile",
        headers=headers,
        json={"full_name": "Bad Email", "email": "not-an-email"},
    )
    assert bad_email.status_code == 422, bad_email.text
    bad_years = client.put(
        "/api/v1/users/me/profile",
        headers=headers,
        json={"full_name": "Bad Years", "total_experience_years": -5},
    )
    assert bad_years.status_code == 422, bad_years.text
    too_many = client.put(
        "/api/v1/users/me/profile",
        headers=headers,
        json={"full_name": "Too Many", "total_experience_years": 200},
    )
    assert too_many.status_code == 422, too_many.text


@pytest.mark.parametrize(
    "payload",
    [
        {"company": "Acme", "designation": "Analyst", "start_date": "2024-01-01", "end_date": "2023-01-01"},
        {"company": "Acme", "designation": "Analyst", "current": True, "end_date": "2020-01-01"},
    ],
)
def test_impossible_employment_dates_are_rejected(client, payload):
    headers = _auth(client, "bad-dates@example.com")
    resp = client.post("/api/v1/users/me/work-experience", headers=headers, json=payload)
    assert resp.status_code == 422, resp.text


def test_impossible_education_dates_are_rejected(client):
    headers = _auth(client, "bad-edu-dates@example.com")
    resp = client.post(
        "/api/v1/users/me/education",
        headers=headers,
        json={
            "school": "Example University",
            "degree": "B.Tech",
            "start_date": "2016-01-01",
            "end_date": "2012-01-01",
        },
    )
    assert resp.status_code == 422, resp.text


def _docx_bytes(lines) -> bytes:
    import docx

    doc = docx.Document()
    for line in lines:
        doc.add_paragraph(line)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


RESUME_LINES = [
    "Priya Nair",
    "Senior Power BI Developer | Noida, India",
    "priya.nair@example.com | +91 90000 11111",
    "SUMMARY",
    "BI engineer with 7 years of experience delivering Power BI platforms.",
    "WORK EXPERIENCE",
    "Contoso Analytics Pvt Ltd",
    "Senior Power BI Developer | Mar 2022 - Present",
    "- Built Power BI semantic models using DAX.",
    "Northwind Data Solutions",
    "BI Developer | Jan 2019 to Feb 2022",
    "- Developed SQL pipelines.",
    "EDUCATION",
    "Delhi Technological University - B.Tech in Computer Science - 2012 to 2016",
]


def test_resume_employment_corrections_reach_the_profile(client):
    """Corrected résumé employment must appear in the Profile's work history."""
    headers = _auth(client, "sync-employment@example.com")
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
        data={"title": "Sync resume"},
    )
    assert upload.status_code == 201, upload.text
    resume_id = upload.json()["id"]

    entries = [
        {
            "company": "Contoso Analytics Pvt Ltd",
            "designation": "Lead Power BI Developer",
            "start_date": "2022-03",
            "end_date": None,
            "is_current": True,
            "location": "Noida, India",
            "responsibilities": ["Built semantic models"],
            "achievements": ["Reduced load time 35%"],
            "technologies": ["Power BI"],
        },
        {
            "company": "Northwind Data Solutions",
            "designation": "BI Developer",
            "start_date": "2019-01",
            "end_date": "2022-02",
            "is_current": False,
            "responsibilities": [],
            "achievements": [],
            "technologies": [],
        },
    ]
    saved = client.put(
        f"/api/v1/resumes/{resume_id}/sections/experience",
        headers=headers,
        json={"entries": entries},
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["profile_roles_synced"] == 2

    work = client.get("/api/v1/users/me/work-experience", headers=headers).json()["items"]
    companies = {row["company"] for row in work}
    assert {"Contoso Analytics Pvt Ltd", "Northwind Data Solutions"} <= companies
    contoso = next(row for row in work if row["company"] == "Contoso Analytics Pvt Ltd")
    # The user's correction (designation) is what the profile shows.
    assert contoso["designation"] == "Lead Power BI Developer"
    assert contoso["current"] is True

    # Saving the same corrections twice must not duplicate profile rows.
    again = client.put(
        f"/api/v1/resumes/{resume_id}/sections/experience",
        headers=headers,
        json={"entries": entries},
    )
    assert again.status_code == 200, again.text
    work_again = client.get("/api/v1/users/me/work-experience", headers=headers).json()["items"]
    assert len(work_again) == len(work)


def test_incomplete_resume_entry_is_not_invented_into_the_profile(client):
    """A résumé entry missing a company/title must not be mirrored as 'Unknown'."""
    headers = _auth(client, "no-invent@example.com")
    upload = client.post(
        "/api/v1/resumes/upload",
        headers=headers,
        files={"file": ("cv.txt", b"Taylor\nSUMMARY\nAnalyst\n", "text/plain")},
        data={"title": "Sparse"},
    )
    assert upload.status_code == 201, upload.text
    resume_id = upload.json()["id"]
    saved = client.put(
        f"/api/v1/resumes/{resume_id}/sections/experience",
        headers=headers,
        json={
            "entries": [
                {
                    "company": "",
                    "designation": "Analyst",
                    "start_date": "2020-01",
                    "is_current": True,
                }
            ]
        },
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["profile_roles_synced"] == 0
    assert client.get("/api/v1/users/me/work-experience", headers=headers).json()["total"] == 0
