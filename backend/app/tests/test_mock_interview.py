"""Mock interview workflow tests (persistent, deterministic rubric)."""

from __future__ import annotations


def _auth(client, email="mock.interview@example.com"):
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPass123", "full_name": "Mock User"},
    )
    assert resp.status_code == 201, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _start(client, headers):
    resp = client.post(
        "/api/v1/interviews/mock/start",
        headers=headers,
        json={
            "job_title": "Senior Power BI Developer",
            "job_description": "Power BI, DAX, SQL, Microsoft Fabric and stakeholder communication.",
            "difficulty": "medium",
            "interview_type": "mixed",
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_mock_interview_full_workflow(client):
    headers = _auth(client)
    session = _start(client, headers)
    assert session["id"] > 0
    assert len(session["questions"]) >= 5
    assert session["status"] == "in_progress"

    answer = (
        "Situation: our finance dashboards were slow. Task: I owned the semantic model. "
        "Action: I rewrote DAX measures and moved Power BI datasets to Microsoft Fabric SQL. "
        "Result: load time dropped 40% and 120 users adopted the dashboards."
    )
    saved = client.post(
        f"/api/v1/interviews/mock/{session['id']}/answer",
        headers=headers,
        json={"question_index": 0, "answer": answer},
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["answers"][0] == answer

    report = client.post(f"/api/v1/interviews/mock/{session['id']}/complete", headers=headers)
    assert report.status_code == 200, report.text
    body = report.json()
    assert body["status"] == "completed"
    assert body["report"]["answered"] == 1
    assert 0 <= body["report"]["overall_score"] <= 100
    assert body["report"]["provider"] == "deterministic"
    assert body["report"]["suggestions"]


def test_mock_interview_ownership_and_validation(client):
    owner = _auth(client, "mock.owner@example.com")
    session = _start(client, owner)

    other = client.post(
        "/api/v1/auth/register",
        json={"email": "mock.other@example.com", "password": "StrongPass123", "full_name": "Other"},
    ).json()
    other_headers = {"Authorization": f"Bearer {other['access_token']}"}
    assert client.get(f"/api/v1/interviews/mock/{session['id']}", headers=other_headers).status_code == 404
    assert client.get(f"/api/v1/interviews/mock/{session['id']}").status_code == 401

    bad_index = client.post(
        f"/api/v1/interviews/mock/{session['id']}/answer",
        headers=owner,
        json={"question_index": 99, "answer": "x"},
    )
    assert bad_index.status_code == 422

    invalid = client.post(
        "/api/v1/interviews/mock/start",
        headers=owner,
        json={"job_title": "Role", "difficulty": "impossible"},
    )
    assert invalid.status_code == 422
