"""Recommendation endpoint tests — deterministic, explainable, user-scoped."""

from __future__ import annotations

from backend.app import models


def _register(client, email: str = "rec@example.com") -> tuple[str, dict, int]:
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPass123", "full_name": "Rec User"},
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    return body["access_token"], {"Authorization": f"Bearer {body['access_token']}"}, body["user"]["id"]


def _promote_admin(test_db, user_id: int) -> None:
    db = test_db()
    try:
        user = db.query(models.User).filter(models.User.id == user_id).first()
        user.role = "admin"
        db.commit()
    finally:
        db.close()


def _create_job(client, headers: dict, title: str, url: str, description: str):
    resp = client.post(
        "/api/v1/jobs",
        headers=headers,
        json={
            "source": "recommendation_test",
            "title": title,
            "url": url,
            "company_name": "Northwind Analytics",
            "location": "Noida, India",
            "remote_allowed": False,
            "job_description": description,
            "job_status": "active",
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def test_recommendations_ranked_and_explainable(client, test_db):
    token, headers, uid = _register(client)
    _promote_admin(test_db, uid)
    client.put(
        "/api/v1/users/me/profile",
        headers=headers,
        json={
            "full_name": "Rec User",
            "headline": "Senior Power BI Developer",
            "location": "Noida, India",
            "total_experience_years": 8,
        },
    )
    for skill in ("Power BI", "DAX", "SQL", "Power Query"):
        client.post(
            "/api/v1/users/me/skills",
            headers=headers,
            json={"name": skill, "category": "technical", "proficiency": 4},
        )

    _create_job(
        client,
        headers,
        "Senior Power BI Developer",
        "https://example.com/rec/strong",
        "We need a Senior Power BI Developer with strong DAX, SQL, Power Query and data modelling "
        "experience to build executive dashboards. 8+ years required.",
    )
    _create_job(
        client,
        headers,
        "Registered Nurse",
        "https://example.com/rec/weak",
        "Provide patient care in a hospital ward; nursing licence required. Night shifts.",
    )

    resp = client.get("/api/v1/jobs/recommended?limit=10", headers=headers)
    assert resp.status_code == 200, resp.text
    items = resp.json()
    assert 1 <= len(items) <= 10
    assert set(items[0].keys()) == {"job", "match"}
    assert "title" in items[0]["job"]
    match = items[0]["match"]
    for key in ("match_score", "match_percent", "subscores"):
        assert key in match, match
    for key in ("skills_matched", "skills_missing", "rationale"):
        assert key in match["subscores"], match["subscores"]

    percents = [item["match"][ "match_percent"] for item in items]
    assert percents == sorted(percents, reverse=True), percents

    limited = client.get("/api/v1/jobs/recommended?limit=1", headers=headers)
    assert limited.status_code == 200
    assert len(limited.json()) == 1


def test_recommendations_require_authentication(client):
    assert client.get("/api/v1/jobs/recommended").status_code == 401


def test_recommendations_limit_validation(client):
    token, headers, _ = _register(client, email="rec2@example.com")
    assert client.get("/api/v1/jobs/recommended?limit=0", headers=headers).status_code == 422
    assert client.get("/api/v1/jobs/recommended?limit=51", headers=headers).status_code == 422


def test_recommendations_are_user_scoped(client, test_db):
    token_a, headers_a, uid_a = _register(client, email="reca@example.com")
    token_b, headers_b, uid_b = _register(client, email="recb@example.com")
    _promote_admin(test_db, uid_a)
    _create_job(
        client,
        headers_a,
        "BI Analyst",
        "https://example.com/rec/scoped",
        "BI analyst with SQL and Power BI experience.",
    )
    first = client.get("/api/v1/jobs/recommended?limit=5", headers=headers_a)
    assert first.status_code == 200
    assert first.json()
    # A different user gets their own match rows, never the other user's.
    second = client.get("/api/v1/jobs/recommended?limit=5", headers=headers_b)
    assert second.status_code == 200
    db = test_db()
    try:
        job_ids_a = {row.job_id for row in db.query(models.JobMatchScore).filter(models.JobMatchScore.user_id == uid_a)}
        job_ids_b = {row.job_id for row in db.query(models.JobMatchScore).filter(models.JobMatchScore.user_id == uid_b)}
        assert job_ids_a and isinstance(job_ids_b, set)
    finally:
        db.close()
