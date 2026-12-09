"""Deduplication endpoint tests (evidence only; never auto-merges)."""

from __future__ import annotations

from backend.app import models


def _register_admin(client, test_db, email="dedupe.api@example.com"):
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPass123", "full_name": "Dedupe User"},
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    db = test_db()
    try:
        user = db.query(models.User).filter(models.User.id == body["user"]["id"]).first()
        user.role = "admin"
        db.commit()
    finally:
        db.close()
    return {"Authorization": f"Bearer {body['access_token']}"}


def _create_job(client, headers, *, title, url, company, location, description):
    resp = client.post(
        "/api/v1/jobs",
        headers=headers,
        json={
            "source": "dedupe_test",
            "title": title,
            "url": url,
            "company_name": company,
            "location": location,
            "remote_allowed": False,
            "job_description": description,
            "job_status": "active",
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def test_duplicate_endpoint_returns_evidence(client, test_db):
    headers = _register_admin(client, test_db)
    description = (
        "Build executive Power BI dashboards with DAX, SQL and Power Query. "
        "Partner with data engineering on semantic models and Microsoft Fabric."
    )
    job_a = _create_job(
        client, headers,
        title="Senior Power BI Developer",
        url="https://jobs.example.com/a",
        company="Northwind Analytics",
        location="Noida, India",
        description=description,
    )
    _create_job(
        client, headers,
        title="Sr Power BI Developer",
        url="https://jobs.example.com/b?utm_source=feed",
        company="Northwind Analytics, Inc.",
        location="Noida",
        description=description,
    )
    _create_job(
        client, headers,
        title="Senior Power BI Developer",
        url="https://jobs.example.com/c",
        company="Northwind Analytics",
        location="Hyderabad, India",
        description=description,
    )

    # The API's JobCreate does not link a Company row; attach one so the dedupe
    # engine sees the same company name the provider reported.
    db = test_db()
    try:
        company = models.Company(name="Northwind Analytics")
        db.add(company)
        db.flush()
        for job in db.query(models.Job).filter(models.Job.source == "dedupe_test").all():
            job.company_id = company.id
        db.commit()
    finally:
        db.close()

    resp = client.get(f"/api/v1/jobs/{job_a}/duplicates", headers=headers)
    assert resp.status_code == 200, resp.text
    rows = resp.json()
    assert rows, "expected at least one duplicate candidate"
    for row in rows:
        assert set(row.keys()) == {"job", "decision", "score", "evidence"}
        assert row["decision"] in {"exact", "high", "review"}
        assert row["evidence"]
        assert "title" in row["job"]
    decisions = {row["job"]["location"]: row["decision"] for row in rows}
    # Same city -> high confidence; different city must never be high.
    assert decisions.get("Noida") in {"exact", "high"}
    assert decisions.get("Hyderabad, India") != "high"


def test_duplicates_require_auth_and_unknown_job(client, test_db):
    assert client.get("/api/v1/jobs/1/duplicates").status_code == 401
    headers = _register_admin(client, test_db, email="dedupe.api2@example.com")
    resp = client.get("/api/v1/jobs/999999/duplicates", headers=headers)
    assert resp.status_code == 404
