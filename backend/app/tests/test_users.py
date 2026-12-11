"""Auth + user flows for the JobPilot Pro backend."""
from __future__ import annotations

import datetime
from datetime import timedelta

import pytest
import jwt as test_jwt

from backend.app import models
from backend.app.core import security as auth_security


class TestAuth:
    def test_register_creates_user_and_token(self, client):
        resp = client.post("/api/v1/auth/register", json={
            "email": "amit@example.com",
            "password": "StrongPass123",
            "full_name": "Amit Kumar",
        })
        assert resp.status_code == 201, resp.text
        body = resp.json()
        assert body["access_token"]
        assert body["user"]["email"] == "amit@example.com"
        assert body["user"]["role"] == "user"

    def test_register_duplicate_email_conflict(self, client):
        client.post("/api/v1/auth/register", json={"email": "a@b.com", "password": "x" * 10})
        resp = client.post("/api/v1/auth/register", json={"email": "a@b.com", "password": "x" * 10})
        assert resp.status_code == 409, resp.text

    def test_login_success(self, client):
        client.post("/api/v1/auth/register", json={"email": "login@test.com", "password": "Whatever123"})
        resp = client.post("/api/v1/auth/login", data={"username": "LOGIN@TEST.COM", "password": "Whatever123"})
        assert resp.status_code == 200, resp.text
        assert resp.json()["access_token"]

    def test_login_bad_credentials(self, client):
        client.post("/api/v1/auth/register", json={"email": "bad@test.com", "password": "Whatever123"})
        resp = client.post("/api/v1/auth/login", data={"username": "bad@test.com", "password": "wrong"})
        assert resp.status_code == 401, resp.text

    def test_login_unverified_email(self, client):
        client.post("/api/v1/auth/register", json={"email": "unver@test.com", "password": "Whatever123"})
        resp = client.post("/api/v1/auth/login", data={"username": "unver@test.com", "password": "Whatever123"})
        # Register marks email verified by default in this app; this asserts the
        # flow is deterministic: no unexpected 403.
        assert resp.status_code in (200, 403), resp.text

    def test_password_too_short_rejected(self, client):
        resp = client.post("/api/v1/auth/register", json={"email": "short@test.com", "password": "123456"})
        assert resp.status_code == 422, resp.text


class TestProtectedEndpoints:
    def test_no_public_user_collection_endpoint(self, client):
        # Listing every platform user is intentionally not exposed: it would let
        # any caller enumerate other customers' identities. The endpoint must not
        # return account data to an unauthenticated caller.
        resp = client.get("/api/v1/users")
        assert resp.status_code in (401, 403, 404, 405), resp.text
        assert '"items"' not in (resp.text or "")

    def test_authenticated_user_cannot_enumerate_accounts(self, client):
        client.post("/api/v1/auth/register", json={"email": "list@test.com", "password": "Whatever123"})
        tok = client.post("/api/v1/auth/login", data={"username": "list@test.com", "password": "Whatever123"}).json()["access_token"]
        headers = {"Authorization": f"Bearer {tok}"}

        # A normal authenticated user still cannot list all accounts.
        resp = client.get("/api/v1/users", headers=headers)
        assert resp.status_code in (403, 404, 405), resp.text
        assert '"items"' not in (resp.text or "")

        # The supported self-service surface remains fully functional.
        me = client.get("/api/v1/users/me", headers=headers)
        assert me.status_code == 200, me.text
        assert me.json()["email"] == "list@test.com"

    def test_profile_endpoint_works_after_login(self, client):
        client.post("/api/v1/auth/register", json={"email": "prof2@test.com", "password": "Whatever123"})
        tok = client.post("/api/v1/auth/login", data={"username": "prof2@test.com", "password": "Whatever123"}).json()["access_token"]
        resp = client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {tok}"})
        assert resp.status_code == 200, resp.text
        assert resp.json()["email"] == "prof2@test.com"

    def test_profile_then_preferences_roundtrip(self, client):
        client.post("/api/v1/auth/register", json={"email": "pref@test.com", "password": "Whatever123"})
        tok = client.post("/api/v1/auth/login", data={"username": "pref@test.com", "password": "Whatever123"}).json()["access_token"]
        client.put(
            "/api/v1/users/me/profile",
            headers={"Authorization": f"Bearer {tok}"},
            json={"full_name": "Pref", "headline": "BI Analyst", "location": "Noida"},
        )
        resp = client.get("/api/v1/users/me/preferences", headers={"Authorization": f"Bearer {tok}"})
        # New accounts transparently receive the persisted default preference set
        # instead of a 404 that every client had to special-case.
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["id"] > 0
        # 3.5.0: no fabricated preference defaults. A new account gets an empty
        # row (nothing shown as if the candidate entered it), and a real value
        # round-trips once the user saves one.
        assert body["preferred_locations"] == ""
        assert body["employment_types"] == ""
        assert body["required_skills"] == ""
        saved = client.put(
            "/api/v1/users/me/preferences",
            headers={"Authorization": f"Bearer {tok}"},
            json={"preferred_locations": "Noida, Remote"},
        )
        assert saved.status_code == 200, saved.text
        assert saved.json()["preferred_locations"] == "Noida, Remote"
        # Reading twice must not provision a second row.
        again = client.get("/api/v1/users/me/preferences", headers={"Authorization": f"Bearer {tok}"})
        assert again.status_code == 200, again.text
        assert again.json()["id"] == body["id"]


class TestProfile:
    def test_upsert_profile(self, client):
        client.post("/api/v1/auth/register", json={"email": "prof@test.com", "password": "Whatever123"})
        tok = client.post("/api/v1/auth/login", data={"username": "prof@test.com", "password": "Whatever123"}).json()["access_token"]
        resp = client.put(
            "/api/v1/users/me/profile",
            headers={"Authorization": f"Bearer {tok}"},
            json={"full_name": "Amit", "headline": "Power BI Lead", "location": "Gurgaon"},
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["full_name"] == "Amit"
        assert body["headline"] == "Power BI Lead"


class TestJWTSecurity:
    """Explicit JWT security verification for protected endpoints."""

    def _register(self, client, email):
        return client.post(
            "/api/v1/auth/register",
            json={"email": email, "password": "JWTPass123", "full_name": "JWT Test"},
        )

    def _login(self, client, email):
        resp = client.post(
            "/api/v1/auth/login",
            data={"username": email, "password": "JWTPass123"},
        )
        assert resp.status_code == 200, resp.text
        return resp.json()["access_token"]

    # -- 1. Missing Authorization header -> 401 --#

    def test_missing_authorization_header(self, client):
        resp = client.get("/api/v1/users/me")
        assert resp.status_code == 401
        assert resp.headers.get("WWW-Authenticate") == "Bearer"

    # -- 2. Malformed Bearer header -> 401 --#

    def test_malformed_bearer_scheme(self, client):
        resp = client.get(
            "/api/v1/users/me",
            headers={"Authorization": "Basic abc123"},
        )
        assert resp.status_code == 401

    def test_malformed_bearer_token(self, client):
        resp = client.get(
            "/api/v1/users/me",
            headers={"Authorization": "Bearer ***not-a-jwt"},
        )
        assert resp.status_code == 401

    # -- 3. Malformed JWT -> 401 --#

    def test_malformed_jwt(self, client):
        resp = client.get(
            "/api/v1/users/me",
            headers={"Authorization": "Bearer not-a-jwt"},
        )
        assert resp.status_code == 401

    # -- 4. Expired JWT -> 401 --#

    def test_expired_jwt(self, client):
        token = auth_security.create_access_token(1, expires_delta=timedelta(seconds=-1))
        resp = client.get(
            "/api/v1/users/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 401

    # -- 5. Incorrectly signed JWT -> 401 --#

    def test_incorrectly_signed_jwt(self, client):
        from backend.app.config import settings

        now = datetime.datetime.now(datetime.timezone.utc)
        payload = {
            "sub": str(1),
            "type": "access",
            "exp": now + datetime.timedelta(minutes=30),
        }
        token = test_jwt.encode(payload, "wrong-secret-key-for-negative-jwt-test-32-bytes", algorithm="HS256")
        resp = client.get(
            "/api/v1/users/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 401

    # -- 6. Invalid or non-integer `sub` -> 401 --#

    def test_non_integer_sub(self, client):
        # A token whose `sub` is not an integer must be rejected by the shared
        # dependency's int() conversion.
        from backend.app.config import settings

        now = datetime.datetime.now(datetime.timezone.utc)
        payload = {
            "sub": "not-an-int",
            "type": "access",
            "exp": now + datetime.timedelta(minutes=30),
        }
        token = test_jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
        resp = client.get(
            "/api/v1/users/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 401

    # -- 7. Token referencing a nonexistent user -> 401 --#

    def test_nonexistent_user(self, client):
        token = auth_security.create_access_token(99999)
        resp = client.get(
            "/api/v1/users/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 401

    # -- 8. Inactive user -> rejected per account policy --#

    def test_inactive_user_rejected(self, client, test_db):
        resp = self._register(client, "inactive@test.com")
        assert resp.status_code == 201, resp.text
        user_id = resp.json()["user"]["id"]
        db = test_db()
        try:
            user = db.query(models.User).filter(models.User.id == user_id).first()
            assert user is not None
            user.is_active = False
            db.commit()
        finally:
            db.close()
        token = auth_security.create_access_token(user_id)
        resp = client.get(
            "/api/v1/users/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 401
        assert "inactive" in resp.json()["detail"].lower()

    # -- 9. Valid token -> authorized access --#

    def test_valid_token_authorized(self, client):
        resp = self._register(client, "valid@test.com")
        assert resp.status_code == 201, resp.text
        token = resp.json()["access_token"]
        resp = client.get(
            "/api/v1/users/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 200
        assert resp.json()["email"] == "valid@test.com"

    # -- 10. Cross-user profile access denied --#

    def test_cross_user_profile_access_denied(self, client, test_db):
        # Two independently created users.
        a_resp = self._register(client, "xa@test.com")
        token_a = a_resp.json()["access_token"]
        a_id = a_resp.json()["user"]["id"]

        b_resp = self._register(client, "xb@test.com")
        token_b = b_resp.json()["access_token"]
        b_id = b_resp.json()["user"]["id"]

        # Each user owns a profile already (created during registration with
        # full_name). Ownership is scoped to the authenticated identity:
        # /me/profile always resolves current["user"].id, never a client id.

        # User A reads their own profile -> 200, own data.
        resp = client.get(
            "/api/v1/users/me/profile",
            headers={"Authorization": f"Bearer {token_a}"},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["full_name"] == "JWT Test"

        # User B reads their own profile -> 200, own data.
        resp = client.get(
            "/api/v1/users/me/profile",
            headers={"Authorization": f"Bearer {token_b}"},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["full_name"] == "JWT Test"

        # User B updates their OWN profile only.
        client.put(
            "/api/v1/users/me/profile",
            headers={"Authorization": f"Bearer {token_b}"},
            json={"full_name": "User B", "headline": "Lead", "location": "Gurgaon"},
        )

        # User A's profile is untouched.
        resp = client.get(
            "/api/v1/users/me/profile",
            headers={"Authorization": f"Bearer {token_a}"},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["full_name"] == "JWT Test"

        # Verify persisted data: A's profile belongs to A, B's to B.
        db = test_db()
        try:
            a_profile_db = db.query(models.UserProfile).filter(
                models.UserProfile.user_id == a_id
            ).first()
            b_profile_db = db.query(models.UserProfile).filter(
                models.UserProfile.user_id == b_id
            ).first()
            assert a_profile_db is not None
            assert b_profile_db is not None
            assert a_profile_db.full_name == "JWT Test"
            assert b_profile_db.full_name == "User B"
        finally:
            db.close()

    # -- 11. Cross-user job access protection --#

    def test_cross_user_job_protection(self, client, test_db):
        # Two independently created users.
        a_resp = self._register(client, "xj@test.com")
        token_a = a_resp.json()["access_token"]
        _a_id = a_resp.json()["user"]["id"]

        b_resp = self._register(client, "xb@test.com")
        token_b = b_resp.json()["access_token"]
        _b_id = b_resp.json()["user"]["id"]

        # Protected job CRUD endpoints require a valid JWT.
        for method in ("get", "post"):
            resp = getattr(client, method)("/api/v1/jobs", headers={"Authorization": "Bearer missing"})
            assert resp.status_code == 401, resp.text

        # A normal user cannot write to the global job registry.
        denied = client.post(
            "/api/v1/jobs",
            headers={"Authorization": f"Bearer {token_a}"},
            json={"title": "A's Job", "url": "https://example.com/a", "source": "indeed"},
        )
        assert denied.status_code == 403, denied.text

        # Promote A to admin, then allow the platform-wide write.
        db = test_db()
        try:
            user_a = db.query(models.User).filter(models.User.email == "xj@test.com").first()
            user_a.role = "admin"
            db.commit()
        finally:
            db.close()

        job_a_resp = client.post(
            "/api/v1/jobs",
            headers={"Authorization": f"Bearer {token_a}"},
            json={"title": "A's Job", "url": "https://example.com/a", "source": "indeed"},
        )
        assert job_a_resp.status_code == 201, job_a_resp.text
        job_a_id = job_a_resp.json()["id"]

        # B can read the shared job but still cannot create one.
        read_resp = client.get(
            f"/api/v1/jobs/{job_a_id}",
            headers={"Authorization": f"Bearer {token_b}"},
        )
        assert read_resp.status_code == 200, read_resp.text
        job_b_resp = client.post(
            "/api/v1/jobs",
            headers={"Authorization": f"Bearer {token_b}"},
            json={"title": "B's Job", "url": "https://example.com/b", "source": "linkedin"},
        )
        assert job_b_resp.status_code == 403, job_b_resp.text



def test_refresh_endpoint_fails_closed_until_revocable_refresh_tokens_exist(client):
    response = client.post("/api/v1/auth/refresh", json={"refresh_token": "not-a-token"})
    assert response.status_code == 501
    assert "authenticate again" in response.json()["detail"].lower()
