"""B1/B2 - PostgreSQL integration test for the JobPilot Pro backend.

Verifies that the full backend API (auth + users + profiles) works against a real
PostgreSQL database (jobpilot_test). Tests the same flows as the SQLite suite but
uses a real PostgreSQL session so we can verify DDL, transactions, indexes and
row-level persistence against the real engine.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import List

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.schema import DropTable

_ROOT = Path(__file__).resolve().parent.parent.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from backend.app.config import settings  # noqa: E402
from backend.app.db.base import Base  # noqa: E402
from backend.app import models  # noqa: E402
from backend.app.main import app as fastapi_app  # noqa: E402

# Router-specific get_db functions (distinct callables, each must be overridden).
from backend.app.db.session import get_db as db_session_get_db  # noqa: E402
from backend.app.api.auth_router import get_db as auth_get_db  # noqa: E402
from backend.app.api.users_router import get_db as users_get_db  # noqa: E402
from backend.app.api.job_router import get_db as job_get_db  # noqa: E402

# ---------------------------------------------------------------------------
# Real PostgreSQL engine (jobpilot_test) + session factory.
#
# These tests DROP every table in the target database, so they are opt-in only
# and refuse to run against anything whose database name does not look like a
# disposable test database.  The default SQLite suite never touches PostgreSQL.
# ---------------------------------------------------------------------------
TEST_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql+psycopg2://jobpilot_test:jobpilot_test@127.0.0.1:5432/jobpilot_test",
)

_RUN_POSTGRES = os.environ.get("RUN_POSTGRES_TESTS", "").strip().lower() in {"1", "true", "yes"}
_db_name = TEST_URL.rsplit("/", 1)[-1].split("?", 1)[0].lower()
_safe_db = _db_name in {"jobpilot_test", "jobpilot_ci"} or _db_name.endswith("_test")
if not _RUN_POSTGRES or not TEST_URL.startswith("postgresql") or not _safe_db:
    pytest.skip(
        "PostgreSQL integration tests are opt-in and require RUN_POSTGRES_TESTS=1 "
        "plus a disposable *_test/*_ci database.",
        allow_module_level=True,
    )

sync_engine = create_engine(TEST_URL, pool_pre_ping=True)
TestSessionLocal = sessionmaker(bind=sync_engine, autoflush=False, expire_on_commit=False)


@pytest.fixture(scope="session", autouse=True)
def _setup_postgres_db():
    """Create all tables on the test PostgreSQL database once per session.

    Tables are dropped in reverse DDL-creation order with CASCADE so that FK
    dependencies (e.g. scheduled_jobs -> users) are never touched while still
    referenced, which makes drop_all fail on Postgres with
    DependentObjectsStillExist.
    """
    with sync_engine.begin() as conn:
        # Drop in reverse DDL order (reverse of Base.metadata.sorted_tables),
        # each with CASCADE so dependent objects (FKs) are cleaned up too.
        for table in reversed(list(Base.metadata.sorted_tables)):
            conn.execute(text(f"DROP TABLE IF EXISTS {table.name} CASCADE"))
    Base.metadata.create_all(bind=sync_engine)
    yield
    sync_engine.dispose()


@pytest.fixture()
def client():
    """A TestClient whose DB dependency points at the real PostgreSQL DB."""
    fastapi_app.dependency_overrides.clear()

    def _get_postgres_db():
        db = TestSessionLocal()
        try:
            yield db
        finally:
            db.close()

    # Override every get_db callable used by the app's routers.
    overrides = {
        db_session_get_db: _get_postgres_db,
        auth_get_db: _get_postgres_db,
        users_get_db: _get_postgres_db,
        job_get_db: _get_postgres_db,
    }
    fastapi_app.dependency_overrides.update(overrides)

    return TestClient(fastapi_app)


# ---- End-to-end flows against real PostgreSQL -----------------------------


class TestPostgresRegistration:
    def test_register_creates_user_and_token(self, client):
        resp = client.post("/api/v1/auth/register", json={
            "email": "pg_amit@example.com",
            "password": "StrongPass123",
            "full_name": "Amit Kumar",
        })
        assert resp.status_code == 201, resp.text
        body = resp.json()
        assert body["access_token"]
        assert body["user"]["email"] == "pg_amit@example.com"
        assert body["user"]["role"] == "user"

    def test_register_duplicate_email_conflict(self, client):
        client.post("/api/v1/auth/register", json={
            "email": "dup@test.com", "password": "x" * 10, "full_name": "Dup"
        })
        resp = client.post("/api/v1/auth/register", json={
            "email": "dup@test.com", "password": "x" * 10, "full_name": "Dup2"
        })
        assert resp.status_code == 409, resp.text

    def test_login_success(self, client):
        client.post("/api/v1/auth/register", json={
            "email": "login@test.com", "password": "Whatever123", "full_name": "Login"
        })
        resp = client.post("/api/v1/auth/login", data={
            "username": "LOGIN@TEST.COM", "password": "Whatever123"
        })
        assert resp.status_code == 200, resp.text
        assert resp.json()["access_token"]

    def test_login_bad_credentials(self, client):
        client.post("/api/v1/auth/register", json={
            "email": "bad@test.com", "password": "Whatever123", "full_name": "Bad"
        })
        resp = client.post("/api/v1/auth/login", data={
            "username": "bad@test.com", "password": "wrong"
        })
        assert resp.status_code == 401, resp.text

    def test_password_too_short_rejected(self, client):
        resp = client.post("/api/v1/auth/register", json={
            "email": "short@test.com", "password": "123456", "full_name": "Short"
        })
        assert resp.status_code == 422, resp.text


class TestPostgresProtectedEndpoints:
    def test_no_public_user_collection_endpoint(self, client):
        # Listing all users is intentionally not exposed to any caller.
        resp = client.get("/api/v1/users")
        assert resp.status_code in (401, 403, 404, 405), resp.text
        assert '"items"' not in (resp.text or "")

    def test_profile_endpoint_works_after_login(self, client):
        client.post("/api/v1/auth/register", json={
            "email": "prof2@test.com", "password": "Whatever123", "full_name": "Prof2"
        })
        tok = client.post("/api/v1/auth/login", data={
            "username": "prof2@test.com", "password": "Whatever123"
        }).json()["access_token"]
        resp = client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {tok}"})
        assert resp.status_code == 200, resp.text
        assert resp.json()["email"] == "prof2@test.com"

    def test_profile_then_preferences_roundtrip(self, client):
        client.post("/api/v1/auth/register", json={
            "email": "pref@test.com", "password": "Whatever123", "full_name": "Pref"
        })
        tok = client.post("/api/v1/auth/login", data={
            "username": "pref@test.com", "password": "Whatever123"
        }).json()["access_token"]
        client.put(
            "/api/v1/users/me/profile",
            headers={"Authorization": f"Bearer {tok}"},
            json={"full_name": "Pref", "headline": "BI Analyst", "location": "Noida"},
        )
        resp = client.get("/api/v1/users/me/preferences", headers={"Authorization": f"Bearer {tok}"})
        # Defaults are provisioned on first read against real PostgreSQL.
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["id"] > 0
        # 3.5.0 removed fabricated preference defaults; the row starts empty.
        assert body["preferred_locations"] == ""
        saved = client.put(
            "/api/v1/users/me/preferences",
            headers={"Authorization": f"Bearer {tok}"},
            json={"preferred_locations": "Noida, Remote"},
        )
        assert saved.status_code == 200, saved.text
        assert saved.json()["preferred_locations"] == "Noida, Remote"
        again = client.get("/api/v1/users/me/preferences", headers={"Authorization": f"Bearer {tok}"})
        assert again.status_code == 200, again.text
        assert again.json()["id"] == body["id"]

    def test_upsert_profile(self, client):
        client.post("/api/v1/auth/register", json={
            "email": "prof@test.com", "password": "Whatever123", "full_name": "Prof"
        })
        tok = client.post("/api/v1/auth/login", data={
            "username": "prof@test.com", "password": "Whatever123"
        }).json()["access_token"]
        resp = client.put(
            "/api/v1/users/me/profile",
            headers={"Authorization": f"Bearer {tok}"},
            json={"full_name": "Amit", "headline": "Power BI Lead", "location": "Gurgaon"},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["full_name"] == "Amit"
        assert resp.json()["headline"] == "Power BI Lead"

    def test_cross_user_profile_access_denied(self, client):
        """User B must not read User A's profile data."""
        # Use unique emails (test_users.py uses xa@test.com / xb@test.com) to
        # avoid cross-file DB state conflicts.
        a_email = "xp_pg@test.com"
        b_email = "xb_pg@test.com"
        a_resp = client.post("/api/v1/auth/register", json={
            "email": a_email, "password": "JWTPass123", "full_name": "User A"
        })
        a_id = a_resp.json()["user"]["id"]
        a_tok = a_resp.json()["access_token"]

        b_resp = client.post("/api/v1/auth/register", json={
            "email": b_email, "password": "JWTPass123", "full_name": "User B"
        })
        b_tok = b_resp.json()["access_token"]

        # B reads A's profile -> should be 404 (no cross-user read by ID)
        resp = client.get(
            f"/api/v1/users/me/profile/{a_id}",
            headers={"Authorization": f"Bearer {b_tok}"},
        )
        assert resp.status_code in (401, 403, 404), resp.text
        # B reads own profile -> 200
        resp = client.get(
            "/api/v1/users/me/profile",
            headers={"Authorization": f"Bearer {b_tok}"},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["full_name"] == "User B"

    def test_cross_user_job_protection(self, client):
        """Cross-user isolation: protected endpoints need JWT, and user-specific
        job data (saved jobs, search history) is scoped to the owning user."""
        # Use unique emails (test_users.py uses xa@test.com / xb@test.com) to
        # avoid cross-file DB state conflicts.
        a_email = "xa_pg@test.com"
        b_email = "xb_pg@test.com"
        a_resp = client.post("/api/v1/auth/register", json={
            "email": a_email, "password": "JWTPass123", "full_name": "User A",
        })
        assert a_resp.status_code == 201, a_resp.text
        a_id = a_resp.json()["user"]["id"]
        a_tok = a_resp.json()["access_token"]

        b_resp = client.post("/api/v1/auth/register", json={
            "email": "xb@test.com", "password": "JWTPass123", "full_name": "User B",
        })
        assert b_resp.status_code == 201, b_resp.text
        b_id = b_resp.json()["user"]["id"]
        b_tok = b_resp.json()["access_token"]

        # --- Protected endpoints require JWT ---
        for method, path in (
            ("get", "/api/v1/jobs"),
            ("post", "/api/v1/jobs"),
            ("get", "/api/v1/jobs/99999/match"),
        ):
            resp = getattr(client, method)(path, headers={"Authorization": "Bearer missing"})
            assert resp.status_code == 401, resp.text

        # Normal users cannot write to the shared job registry.
        denied = client.post(
            "/api/v1/jobs", headers={"Authorization": f"Bearer {a_tok}"},
            json={"title": "Denied Job", "url": "https://example.com/denied", "source": "indeed"},
        )
        assert denied.status_code == 403, denied.text

        # Promote A to admin for the platform-wide write.
        db = TestSessionLocal()
        try:
            admin = db.query(models.User).filter(models.User.id == a_id).first()
            admin.role = "admin"
            db.commit()
        finally:
            db.close()

        job_a = client.post(
            "/api/v1/jobs", headers={"Authorization": f"Bearer {a_tok}"},
            json={"title": "A's Job", "url": "https://example.com/a", "source": "indeed"},
        )
        assert job_a.status_code == 201, job_a.text
        job_a_id = job_a.json()["id"]

        job_b = client.post(
            "/api/v1/jobs", headers={"Authorization": f"Bearer {b_tok}"},
            json={"title": "B's Job", "url": "https://example.com/b", "source": "linkedin"},
        )
        assert job_b.status_code == 403, job_b.text

        # Public get_job exposes only public fields (no user_id / ownership).
        resp = client.get(f"/api/v1/jobs/{job_a_id}", headers={"Authorization": f"Bearer {a_tok}"})
        assert resp.status_code == 200, resp.text
        payload = resp.json()
        assert "user_id" not in payload and "owner" not in payload

        # --- Protected endpoints require JWT ---
        for method, path in (
            ("get", "/api/v1/jobs"),
            ("post", "/api/v1/jobs"),
            ("get", "/api/v1/jobs/99999/match"),
        ):
            resp = getattr(client, method)(path, headers={"Authorization": "Bearer missing"})
            assert resp.status_code == 401, resp.text

        # --- User-specific data isolation (via DB, since no saved-jobs API endpoint
        # exists yet; the SavedJob model is user-scoped via user_id FK) ---
        # User B saves a job (service call only; no API endpoint yet), User A must
        # not see User B's saved job via the database.
        from backend.app import models as pg_models
        db = TestSessionLocal()
        try:
            db.add(pg_models.SavedJob(user_id=b_id, job_id=job_a_id))
            db.commit()
            user_b_saved = db.query(pg_models.SavedJob).filter(pg_models.SavedJob.user_id == b_id).all()
            user_a_saved = db.query(pg_models.SavedJob).filter(pg_models.SavedJob.user_id == a_id).all()
            assert len(user_b_saved) == 1, "User B should have 1 saved job"
            assert len(user_a_saved) == 0, "User A should have 0 saved jobs (isolation)"
            assert user_b_saved[0].job_id == job_a_id
        finally:
            db.close()

    def test_fk_constraint_rollback_and_reconnect_recovery(self, client):
        from sqlalchemy.exc import IntegrityError
        from backend.app import models as pg_models

        # Register a real user and verify PostgreSQL FK rejection + clean rollback
        reg = client.post(
            "/api/v1/auth/register",
            json={"email": "pg_resilience@example.com", "password": "StrongPassword123!", "full_name": "PG User"},
        )
        assert reg.status_code == 201, reg.text
        uid = reg.json()["user"]["id"]
        tok = reg.json()["access_token"]

        db = TestSessionLocal()
        try:
            db.add(pg_models.Application(user_id=uid, job_id=987654321, status="Applied"))
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()
            # Session remains usable after rollback
            assert db.execute(text("SELECT 1")).scalar() == 1
        finally:
            db.close()

        # Simulate DB connection pool reset / restart -> next query recovers transparently
        sync_engine.dispose()
        me = client.get("/api/v1/users/me/profile", headers={"Authorization": f"Bearer {tok}"})
        assert me.status_code == 200, me.text


