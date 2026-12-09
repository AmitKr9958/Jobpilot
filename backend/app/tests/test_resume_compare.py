"""Résumé comparison + factual consistency tests."""

from __future__ import annotations

import json

from backend.app import models


def _seed_user_and_resumes(test_db, email_suffix="cmp"):
    from backend.app.core import security

    db = test_db()
    try:
        user = models.User(
            email=f"compare.{email_suffix}@example.com",
            password_hash=security.hash_password("StrongPass123"),
            role="user",
            is_active=True,
            is_email_verified=True,
        )
        db.add(user)
        db.flush()
        original = models.Resume(user_id=user.id, title="Original", file_path="x", file_type="txt")
        tailored = models.Resume(user_id=user.id, title="Tailored", file_path="y", file_type="txt")
        db.add_all([original, tailored])
        db.flush()
        db.add_all([
            models.ResumeSection(resume_id=original.id, section_type="experience", title="Experience",
                                 content=json.dumps(["Senior Power BI Developer at Acme Corp 2019-2024"]), order_index=0),
            models.ResumeSection(resume_id=original.id, section_type="skills", title="Skills",
                                 content=json.dumps(["Power BI", "DAX", "SQL"]), order_index=1),
            models.ResumeSection(resume_id=tailored.id, section_type="experience", title="Experience",
                                 content=json.dumps(["Senior Power BI Developer at Acme Corp 2019-2024",
                                                     "Lead BI Developer at Fabricated Industries 2024-2026"]), order_index=0),
            models.ResumeSection(resume_id=tailored.id, section_type="skills", title="Skills",
                                 content=json.dumps(["Power BI", "DAX", "SQL", "Microsoft Fabric"]), order_index=1),
        ])
        db.commit()
        return user.id, original.id, tailored.id
    finally:
        db.close()


def _token_for(client, email):
    resp = client.post("/api/v1/auth/login", data={"username": email, "password": "StrongPass123"})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_compare_detects_additions_and_fabrication_risks(client, test_db):
    user_id, original_id, tailored_id = _seed_user_and_resumes(test_db)
    headers = _token_for(client, "compare.cmp@example.com")

    resp = client.get(f"/api/v1/resumes/{original_id}/compare/{tailored_id}", headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["resume_a_id"] == original_id and body["resume_b_id"] == tailored_id
    assert body["summary"]["added"] >= 2

    sections = {item["section"]: item for item in body["sections"]}
    experience_added = " ".join(sections["experience"]["added"])
    assert "Fabricated Industries" in experience_added

    warning_types = {warning["type"] for warning in body["warnings"]}
    assert any("added" in t for t in warning_types), warning_types
    assert body["summary"]["warnings"] >= 1
    # The original résumé is never modified by the comparison.
    db = test_db()
    try:
        rows = db.query(models.ResumeSection).filter(models.ResumeSection.resume_id == original_id).all()
        assert len(rows) == 2
    finally:
        db.close()


def test_compare_requires_ownership(client, test_db):
    user_id, original_id, tailored_id = _seed_user_and_resumes(test_db, "owner")
    other = client.post(
        "/api/v1/auth/register",
        json={"email": "compare.other@example.com", "password": "StrongPass123", "full_name": "Other"},
    )
    assert other.status_code == 201
    headers = {"Authorization": f"Bearer {other.json()['access_token']}"}
    assert client.get(f"/api/v1/resumes/{original_id}/compare/{tailored_id}", headers=headers).status_code == 404
    assert client.get(f"/api/v1/resumes/{original_id}/compare/{tailored_id}").status_code == 401
