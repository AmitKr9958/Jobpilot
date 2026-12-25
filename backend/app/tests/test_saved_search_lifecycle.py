"""SavedSearch persistence, timestamps, soft delete and ownership regression tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from backend.app import models


PASSWORD = "StrongPass123!"


def _register(client, email: str) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": PASSWORD, "full_name": "Saved Search Test"},
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _create(client, headers: dict[str, str]) -> dict:
    response = client.post(
        "/api/v1/search-history/saved",
        headers=headers,
        json={
            "name": "Power BI India",
            "query": "Power BI Lead",
            "filters_json": '{"preferred_locations":["Pune","Remote"]}',
            "is_alert_enabled": True,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _utc(value: datetime) -> datetime:
    """SQLite returns naive values even for DateTime(timezone=True)."""
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def test_saved_search_timestamps_change_on_patch(client, test_db):
    headers = _register(client, "saved-search-ts@example.com")
    created = _create(client, headers)
    assert created["created_at"]
    assert created["updated_at"]
    original_updated = datetime.fromisoformat(created["updated_at"])

    patched = client.patch(
        f"/api/v1/search-history/saved/{created['id']}",
        headers=headers,
        json={"name": "Power BI India — updated"},
    )
    assert patched.status_code == 200, patched.text
    updated = datetime.fromisoformat(patched.json()["updated_at"])
    assert updated > original_updated, (
        "updated_at must advance on SQLite as well as PostgreSQL"
    )

    db = test_db()
    try:
        row = db.query(models.SavedSearch).filter_by(id=created["id"]).one()
        assert row.is_deleted is False
        assert row.deleted_at is None
    finally:
        db.close()


def test_saved_search_soft_delete_restore_and_owner_isolation(client, test_db):
    owner = _register(client, "saved-search-owner@example.com")
    other = _register(client, "saved-search-other@example.com")
    created = _create(client, owner)
    saved_id = created["id"]

    # Simulate an older row to prove DELETE changes the persisted timestamp.
    db = test_db()
    try:
        row = db.query(models.SavedSearch).filter_by(id=saved_id).one()
        row.updated_at = datetime.now(timezone.utc) - timedelta(days=2)
        db.commit()
        old_updated = row.updated_at
    finally:
        db.close()

    deleted = client.delete(
        f"/api/v1/search-history/saved/{saved_id}", headers=owner
    )
    assert deleted.status_code == 204, deleted.text
    assert all(
        row["id"] != saved_id
        for row in client.get("/api/v1/search-history/saved", headers=owner).json()
    )

    db = test_db()
    try:
        row = db.query(models.SavedSearch).filter_by(id=saved_id).one()
        assert row.is_deleted is True
        assert row.deleted_at is not None
        assert _utc(row.updated_at) > _utc(old_updated)
    finally:
        db.close()

    # A different user cannot restore, delete or discover another user's row.
    assert (
        client.post(
            f"/api/v1/search-history/saved/{saved_id}/restore", headers=other
        ).status_code
        == 404
    )
    assert (
        client.delete(
            f"/api/v1/search-history/saved/{saved_id}", headers=other
        ).status_code
        == 404
    )

    restored = client.post(
        f"/api/v1/search-history/saved/{saved_id}/restore", headers=owner
    )
    assert restored.status_code == 200, restored.text
    body = restored.json()
    assert body["id"] == saved_id
    assert body["name"] == created["name"]

    listed = client.get("/api/v1/search-history/saved", headers=owner).json()
    assert [row["id"] for row in listed] == [saved_id]

    db = test_db()
    try:
        row = db.query(models.SavedSearch).filter_by(id=saved_id).one()
        assert row.is_deleted is False
        assert row.deleted_at is None
    finally:
        db.close()

    # Restoring an already-active owned row is an idempotent read/update,
    # not a second state transition.
    second = client.post(
        f"/api/v1/search-history/saved/{saved_id}/restore", headers=owner
    )
    assert second.status_code == 200
    assert second.json()["id"] == saved_id


def test_saved_search_orm_soft_delete_sets_deleted_at():
    row = models.SavedSearch(
        user_id=1,
        name="ORM lifecycle",
        query="BI",
    )
    row.soft_delete()
    assert row.is_deleted is True
    assert isinstance(row.deleted_at, datetime)
    row.restore()
    assert row.is_deleted is False
    assert row.deleted_at is None
