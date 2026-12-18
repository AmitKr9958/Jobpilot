"""Admin overview authorization and shape.

The endpoint exposes counts only, and only to admin/superadmin. These tests prove
the role gate, not a UI behaviour.
"""

from __future__ import annotations


def _auth(client, email: str) -> dict:
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPass123", "full_name": "Admin Test"},
    )
    assert resp.status_code in {200, 201}, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_admin_overview_requires_auth(client):
    assert client.get("/api/v1/admin/overview").status_code == 401


def test_admin_overview_forbidden_for_normal_user(client):
    headers = _auth(client, "normal-user@example.com")
    resp = client.get("/api/v1/admin/overview", headers=headers)
    assert resp.status_code == 403


def test_admin_overview_returns_counts_for_admin(client, test_db):
    from backend.app import models

    headers = _auth(client, "admin-user@example.com")
    session = test_db()
    try:
        user = session.query(models.User).filter_by(email="admin-user@example.com").one()
        user.role = "admin"
        session.commit()
    finally:
        session.close()

    resp = client.get("/api/v1/admin/overview", headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["read_only"] is True
    assert body["role"] == "admin"
    assert set(body["counts"]) >= {"users", "jobs", "applications", "resumes"}
    assert all(isinstance(value, int) for value in body["counts"].values())
    assert "agent_jobs_by_status" in body and "assisted_by_status" in body
