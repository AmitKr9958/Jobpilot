"""Registry keyword search must not match substrings or ignore required terms."""

from __future__ import annotations

from backend.app import models


def _auth(client, email: str = "search-tokens@example.com") -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPass123", "full_name": "Search Test"},
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _job(db, *, title: str, description: str, company: str, index: int):
    company_row = db.query(models.Company).filter_by(name=company).first()
    if company_row is None:
        company_row = models.Company(name=company)
        db.add(company_row)
        db.flush()
    job = models.Job(
        source="test",
        extern_id=f"search-token-{index}",
        title=title,
        company_id=company_row.id,
        job_description=description,
        url=f"https://jobs.example.test/search-token-{index}",
        location="Noida",
        remote_allowed=False,
        job_status="active",
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return job.id


def test_multi_term_search_requires_every_term_and_whole_tokens(client, test_db):
    headers = _auth(client)
    db = test_db()
    try:
        power_bi = _job(
            db,
            title="Senior Power BI Developer",
            description="Dashboards and DAX measures.",
            company="Acme Analytics",
            index=1,
        )
        power_only = _job(
            db,
            title="Power Platform Engineer",
            description="Azure and Python automation.",
            company="Acme Analytics",
            index=2,
        )
        bi_only = _job(
            db,
            title="BI Analyst",
            description="SQL reporting and dashboards.",
            company="Acme Analytics",
            index=3,
        )
        billing = _job(
            db,
            title="Director, Billing Operations",
            description="Invoices, collections and billing operations.",
            company="Acme Analytics",
            index=4,
        )
    finally:
        db.close()

    response = client.post(
        "/api/v1/jobs/search",
        headers=headers,
        json={"keywords": "Power BI"},
    )
    assert response.status_code == 200, response.text
    found = {row["id"] for row in response.json()}
    assert found == {power_bi}, (
        "Power BI must require both whole tokens; a Power Platform or BI-only "
        "record is not a Textual match"
    )
    assert power_only not in found
    assert bi_only not in found
    assert billing not in found

    bi_response = client.post(
        "/api/v1/jobs/search",
        headers=headers,
        json={"keywords": "BI"},
    )
    assert bi_response.status_code == 200
    found_bi = {row["id"] for row in bi_response.json()}
    assert found_bi == {power_bi, bi_only}, (
        "the short token BI must not match the substring inside 'Billing'"
    )
    assert billing not in found_bi


def test_company_phrase_search_still_matches_when_all_terms_are_in_company(client, test_db):
    headers = _auth(client, "search-company-tokens@example.com")
    db = test_db()
    try:
        nova = _job(
            db,
            title="Data Analyst",
            description="SQL reporting",
            company="Nova Systems",
            index=11,
        )
        other = _job(
            db,
            title="Nova Platform Engineer",
            description="Python services",
            company="Other Corp",
            index=12,
        )
    finally:
        db.close()

    response = client.post(
        "/api/v1/jobs/search",
        headers=headers,
        json={"keywords": "Nova Systems"},
    )
    assert response.status_code == 200, response.text
    found = {row["id"] for row in response.json()}
    assert found == {nova}
    assert other not in found
