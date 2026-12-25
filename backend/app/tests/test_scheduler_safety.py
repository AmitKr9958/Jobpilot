"""Regression tests for scheduler isolation, failure reporting and freshness."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from backend.app import models
from backend.app.services import system_services


def _user(db, email: str) -> models.User:
    user = models.User(
        email=email,
        password_hash="x",
        role="user",
        is_active=True,
        is_email_verified=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def test_saved_search_scoring_preserves_shared_job_updated_at(test_db):
    db = test_db()
    try:
        user = _user(db, "saved-search-isolation@example.com")
        stale_update = datetime.now(timezone.utc) - timedelta(days=3)
        job = models.Job(
            title="Power BI Lead",
            source="test",
            url="https://jobs.example.test/saved-search-isolation",
            job_description="Lead Power BI and Fabric delivery.",
            job_status="active",
            updated_at=stale_update,
        )
        db.add(job)
        db.commit()
        db.refresh(job)
        before = job.updated_at
        search = models.SavedSearch(
            user_id=user.id,
            name="Power BI",
            query="Power BI",
            filters_json="{}",
            is_alert_enabled=True,
        )
        db.add(search)
        db.commit()
        db.refresh(search)

        changed = system_services.saved_search_run_job_search(
            db, search.id, user.id, threshold=0
        )
        assert changed == 1
        db.expire_all()
        persisted = db.get(models.Job, job.id)
        assert persisted is not None
        assert _utc(persisted.updated_at) == _utc(before), (
            "a per-user saved search must not rewrite the shared job freshness "
            "timestamp"
        )
        score = (
            db.query(models.JobMatchScore)
            .filter_by(user_id=user.id, job_id=job.id)
            .one()
        )
        assert score.created_at is not None
    finally:
        db.close()


def test_scheduler_reports_total_failure_as_http_500(
    client, test_db, scheduler_token, monkeypatch
):
    db = test_db()
    try:
        _user(db, "scheduler-total-failure@example.com")
    finally:
        db.close()

    def explode(db, user_id):
        raise RuntimeError("synthetic scheduler failure")

    monkeypatch.setattr(system_services, "job_alert_digest", explode)
    response = client.post(
        "/api/v1/tasks/run",
        json={"task_type": "send_job_alerts"},
        headers={"Authorization": f"Bearer {scheduler_token}"},
    )
    assert response.status_code == 500, response.text
    assert "failed for every attempted user" in response.json()["detail"]


def test_scheduler_reports_partial_failure_in_success_payload(
    client, test_db, scheduler_token, monkeypatch
):
    db = test_db()
    try:
        first = _user(db, "scheduler-partial-first@example.com")
        second = _user(db, "scheduler-partial-second@example.com")
        first_id, second_id = first.id, second.id
    finally:
        db.close()

    def partial(db, user_id):
        if user_id == first_id:
            raise RuntimeError("synthetic one-user failure")
        if user_id == second_id:
            return 2
        return 0

    monkeypatch.setattr(system_services, "job_alert_digest", partial)
    response = client.post(
        "/api/v1/tasks/run",
        json={"task_type": "send_job_alerts"},
        headers={"Authorization": f"Bearer {scheduler_token}"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["users_failed"] == 1
    assert body["users_processed"] == 1
    assert body["affected"] == 2
