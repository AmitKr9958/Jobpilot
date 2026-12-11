"""Profile persistence and employment-related API tests (3.5.0)."""

from __future__ import annotations


def _auth(client, email="profile@example.com"):
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPass123", "full_name": "Profile User"},
    )
    if resp.status_code == 409:
        resp = client.post(
            "/api/v1/auth/login",
            data={"username": email, "password": "StrongPass123"},
        )
    assert resp.status_code in {200, 201}, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_profile_update_and_persistence(client):
    headers = _auth(client)
    payload = {
        "full_name": "Profile User",
        "email": "profile@example.com",
        "phone": "+91 98765 43210",
        "location": "Noida, India",
        "headline": "Senior Power BI Developer",
        "total_experience_years": 7,
        "bio_summary": "BI lead with semantic model experience.",
        "linkedin_url": "https://www.linkedin.com/in/profile-user",
    }
    saved = client.put("/api/v1/users/me/profile", headers=headers, json=payload)
    assert saved.status_code == 200, saved.text
    assert saved.json()["headline"] == "Senior Power BI Developer"

    client.post(
        "/api/v1/users/me/work-experience",
        headers=headers,
        json={"company": "Contoso", "designation": "Senior BI", "start_date": "2020-01-01", "current": True},
    )
    client.post(
        "/api/v1/users/me/skills",
        headers=headers,
        json={"name": "Power BI", "proficiency": 4},
    )
    client.post(
        "/api/v1/users/me/education",
        headers=headers,
        json={"school": "DTU", "degree": "B.Tech", "field_of_study": "CSE", "end_date": "2017-06-01"},
    )

    fresh = _auth(client, "profile@example.com")
    fetched = client.get("/api/v1/users/me/profile", headers=fresh)
    assert fetched.status_code == 200
    assert fetched.json()["headline"] == "Senior Power BI Developer"
    assert fetched.json()["total_experience_years"] == 7

    work = client.get("/api/v1/users/me/work-experience", headers=fresh).json()["items"]
    assert work[0]["company"] == "Contoso"
    assert work[0]["current"] is True
    skills = client.get("/api/v1/users/me/skills", headers=fresh).json()["items"]
    assert skills[0]["name"] == "Power BI"
    education = client.get("/api/v1/users/me/education", headers=fresh).json()["items"]
    assert education[0]["school"] == "DTU"


def test_profile_completion_endpoint_and_isolation(client):
    first = _auth(client, "first-profile@example.com")
    second = _auth(client, "second-profile@example.com")
    client.put(
        "/api/v1/users/me/profile",
        headers=first,
        json={"full_name": "First User", "headline": "BI Lead"},
    )
    other = client.get("/api/v1/users/me/profile", headers=second).json()
    assert other["full_name"] != "First User"
    assert other.get("headline") != "BI Lead"
