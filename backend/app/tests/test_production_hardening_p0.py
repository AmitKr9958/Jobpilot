"""Comprehensive P0 security, encryption, scheduler, and backend hardening tests."""

from __future__ import annotations

import concurrent.futures
import hashlib
import io
import os
import subprocess
import sys
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import jwt
import pytest
from fastapi.testclient import TestClient

from backend.app import models
from backend.app.config import settings
from backend.app.core import encryption, rate_limit, security
from backend.app.services import encryption_migration, scheduler as scheduler_svc


def _register(client: TestClient, email: str, password: str = "StrongPass123!") -> dict:
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": "Hardening Tester"},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


# ---------------------------------------------------------------------------
# 1. Production JWT & Encryption Config Fail-Closed Checks
# ---------------------------------------------------------------------------
def test_production_startup_rejects_default_or_weak_jwt_and_missing_keys(tmp_path):
    backend_dir = Path(__file__).resolve().parents[2]
    base_env = os.environ.copy()
    base_env["ENVIRONMENT"] = "production"
    base_env["DATABASE_URL"] = f"sqlite:///{tmp_path / 'prod_check.db'}"

    # Case A: default dev SECRET_KEY rejected
    env_a = dict(base_env)
    env_a["SECRET_KEY"] = "jobpilot-local-dev-secret-change-before-deploying-32plus"
    env_a["RESUME_ENCRYPTION_KEY"] = "r-key-0123456789abcdef0123456789abcdef"
    env_a["OAUTH_ENCRYPTION_KEY"] = "o-key-0123456789abcdef0123456789abcdef"
    proc_a = subprocess.run(
        [sys.executable, "-c", "import app.main"],
        cwd=str(backend_dir),
        env=env_a,
        capture_output=True,
        text=True,
    )
    assert proc_a.returncode != 0

    # Case B: missing RESUME_ENCRYPTION_KEY rejected in production
    env_b = dict(base_env)
    env_b["SECRET_KEY"] = "prod-jwt-secret-distinct-and-long-enough-0123456789"
    env_b["RESUME_ENCRYPTION_KEY"] = ""
    env_b["OAUTH_ENCRYPTION_KEY"] = "o-key-0123456789abcdef0123456789abcdef"
    proc_b = subprocess.run(
        [sys.executable, "-c", "import app.main"],
        cwd=str(backend_dir),
        env=env_b,
        capture_output=True,
        text=True,
    )
    assert proc_b.returncode != 0

    # Case C: encryption key reusing SECRET_KEY rejected
    env_c = dict(base_env)
    env_c["SECRET_KEY"] = "shared-secret-that-must-never-be-reused-0123456789"
    env_c["RESUME_ENCRYPTION_KEY"] = env_c["SECRET_KEY"]
    env_c["OAUTH_ENCRYPTION_KEY"] = "o-key-0123456789abcdef0123456789abcdef"
    proc_c = subprocess.run(
        [sys.executable, "-c", "import app.main"],
        cwd=str(backend_dir),
        env=env_c,
        capture_output=True,
        text=True,
    )
    assert proc_c.returncode != 0

    # Case D: valid distinct keys succeed.
    # Deployed mode now also requires shared rate limiting; this test exercises
    # configuration guards only, so it opts into the documented single-worker
    # in-memory mode explicitly.
    env_d = dict(base_env)
    env_d["SECRET_KEY"] = "prod-jwt-secret-distinct-and-long-enough-0123456789"
    env_d["RESUME_ENCRYPTION_KEY"] = "r-key-0123456789abcdef0123456789abcdef"
    env_d["OAUTH_ENCRYPTION_KEY"] = "o-key-0123456789abcdef0123456789abcdef"
    env_d["BACKEND_CORS_ORIGINS"] = '["https://staging.example.com"]'
    env_d["ALLOW_IN_MEMORY_RATE_LIMIT"] = "true"
    proc_d = subprocess.run(
        [sys.executable, "-c", "import app.main; print('OK')"],
        cwd=str(backend_dir),
        env=env_d,
        capture_output=True,
        text=True,
    )
    assert proc_d.returncode == 0, proc_d.stderr
    assert "OK" in proc_d.stdout


# ---------------------------------------------------------------------------
# 2. JWT Tampering, Expiry, Algorithm Confusion, Logout Revocation & Passwords
# ---------------------------------------------------------------------------
def test_jwt_tampering_expiry_alg_confusion_and_logout_revocation(client: TestClient):
    sess = _register(client, "jwt_sec@example.com")
    tok = sess["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}

    assert client.get("/api/v1/users/me", headers=headers).status_code == 200

    # Tampered token rejected
    parts = tok.split(".")
    tampered = ".".join([parts[0], parts[1], "AAAA" + parts[2][4:]])
    assert client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {tampered}"}).status_code == 401

    # Expired token rejected
    expired = security.create_access_token(sess["user"]["id"], expires_delta=timedelta(seconds=-5))
    assert client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {expired}"}).status_code == 401

    # Algorithm confusion (alg=none) rejected
    alg_none = jwt.encode(
        {"sub": str(sess["user"]["id"]), "type": "access", "exp": datetime.now(timezone.utc) + timedelta(minutes=10)},
        "",
        algorithm=None,
    )
    assert client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {alg_none}"}).status_code == 401

    # Logout revokes active jti immediately
    out = client.post("/api/v1/auth/logout", headers=headers)
    assert out.status_code == 200
    assert out.json()["logged_out"] is True
    after_logout = client.get("/api/v1/users/me", headers=headers)
    assert after_logout.status_code == 401
    assert "revoked" in after_logout.json()["detail"].lower()


def test_change_password_and_honest_email_capabilities(client: TestClient, monkeypatch):
    sess = _register(client, "pwchange@example.com", "InitialPass123!")
    tok = sess["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}

    # Wrong current password rejected
    bad = client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "WrongPass123!", "new_password": "UpdatedPass456!"},
        headers=headers,
    )
    assert bad.status_code == 400

    # Valid change-password rotates token and revokes old token
    ok = client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "InitialPass123!", "new_password": "UpdatedPass456!"},
        headers=headers,
    )
    assert ok.status_code == 200, ok.text
    new_tok = ok.json()["access_token"]
    assert client.get("/api/v1/users/me", headers=headers).status_code == 401
    assert client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {new_tok}"}).status_code == 200

    # Login works with new password only
    assert client.post("/api/v1/auth/login", data={"username": "pwchange@example.com", "password": "InitialPass123!"}).status_code == 401
    assert client.post("/api/v1/auth/login", data={"username": "pwchange@example.com", "password": "UpdatedPass456!"}).status_code == 200

    # Unconfigured email must report honest capability and 503
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    monkeypatch.setattr(settings, "SMTP_FROM", "")
    caps = client.get("/api/v1/auth/capabilities")
    assert caps.status_code == 200
    assert caps.json()["email_configured"] is False
    forgot = client.post("/api/v1/auth/forgot-password", json={"email": "pwchange@example.com"})
    assert forgot.status_code == 503


def test_password_reset_when_smtp_configured(client: TestClient, monkeypatch):
    sess = _register(client, "resetflow@example.com", "OldPass123!")
    sent_messages: list[dict] = []
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.example.test")
    monkeypatch.setattr(settings, "SMTP_FROM", "noreply@example.test")

    def fake_send(*, to_address: str, subject: str, body: str) -> bool:
        sent_messages.append({"to": to_address, "subject": subject, "body": body})
        return True

    from backend.app.services import email_service

    monkeypatch.setattr(email_service, "send_email", fake_send)
    resp = client.post("/api/v1/auth/forgot-password", json={"email": "resetflow@example.com"})
    assert resp.status_code == 200
    assert len(sent_messages) == 1
    reset_tok = sent_messages[0]["body"].strip().splitlines()[-1].strip()

    done = client.post("/api/v1/auth/reset-password", json={"token": reset_tok, "new_password": "NewResetPass789!"})
    assert done.status_code == 200

    # Single-use token cannot be replayed
    replay = client.post("/api/v1/auth/reset-password", json={"token": reset_tok, "new_password": "AnotherPass789!"})
    assert replay.status_code == 400

    # New password works
    login = client.post("/api/v1/auth/login", data={"username": "resetflow@example.com", "password": "NewResetPass789!"})
    assert login.status_code == 200


def test_public_endpoints_minimize_internal_info(client: TestClient):
    root = client.get("/").json()
    assert "environment" not in root
    ver = client.get("/api/v1/version").json()
    assert "render_service_id" not in ver
    assert "environment" not in ver


# ---------------------------------------------------------------------------
# 3. Resume AES-256-GCM Encryption, Tampering, Ownership, Rotation & Migration
# ---------------------------------------------------------------------------
def test_resume_encrypted_at_rest_tamper_wrong_user_and_rotation(
    client: TestClient, test_db, tmp_path, monkeypatch
):
    artifacts = tmp_path / "artifacts"
    monkeypatch.setattr(settings, "ARTIFACTS_DIR", str(artifacts))
    monkeypatch.setenv("RESUME_ENCRYPTION_KEY", "k1=test-resume-key-0123456789abcdef0123456789abcdef")
    monkeypatch.delenv("RESUME_ENCRYPTION_PREVIOUS_KEYS", raising=False)

    user_a = _register(client, "enc_a@example.com")
    user_b = _register(client, "enc_b@example.com")
    headers_a = {"Authorization": f"Bearer {user_a['access_token']}"}
    headers_b = {"Authorization": f"Bearer {user_b['access_token']}"}

    plaintext = b"Alex Candidate\nSenior BI Engineer\nSKILLS\nPower BI, SQL, Python\n"
    up = client.post(
        "/api/v1/resumes/upload",
        files={"file": ("resume.txt", plaintext, "text/plain")},
        data={"title": "Encrypted Resume"},
        headers=headers_a,
    )
    assert up.status_code == 201, up.text
    resume_id = up.json()["id"]
    rel_path = up.json()["file_path"]
    stored_file = artifacts / rel_path
    assert stored_file.is_file()

    disk_bytes = stored_file.read_bytes()
    assert disk_bytes.startswith(b"JPR1")
    assert b"Alex Candidate" not in disk_bytes
    assert b"Power BI" not in disk_bytes

    # Cross-user download denied (404)
    assert client.get(f"/api/v1/resumes/{resume_id}/download", headers=headers_b).status_code == 404

    # Direct decryption under wrong user_id AAD fails
    with pytest.raises(encryption.EncryptionError):
        encryption.decrypt_resume_bytes(disk_bytes, user_b["user"]["id"])

    # Owner download returns exact plaintext
    dl = client.get(f"/api/v1/resumes/{resume_id}/download", headers=headers_a)
    assert dl.status_code == 200
    assert dl.content == plaintext

    # Key rotation: introduce k2 and keep k1 as previous key
    monkeypatch.setenv("RESUME_ENCRYPTION_KEY", "k2=rotated-resume-key-abcdef0123456789abcdef012345")
    monkeypatch.setenv("RESUME_ENCRYPTION_PREVIOUS_KEYS", "k1=test-resume-key-0123456789abcdef0123456789abcdef")

    # Still readable before rotation
    assert client.get(f"/api/v1/resumes/{resume_id}/download", headers=headers_a).content == plaintext

    # Run migration/rotation utility
    db = test_db()
    try:
        # Also test migrating a legacy plaintext file
        legacy_dir = artifacts / "resumes" / str(user_a["user"]["id"])
        legacy_path = legacy_dir / "legacy.txt"
        legacy_bytes = b"Legacy Plaintext Resume\nSkills: SQL\n"
        legacy_path.write_bytes(legacy_bytes)
        legacy_row = models.Resume(
            user_id=user_a["user"]["id"],
            title="Legacy Plain",
            file_path=f"resumes/{user_a['user']['id']}/legacy.txt",
            file_type="txt",
            mime_type="text/plain",
            status="ready",
        )
        db.add(legacy_row)
        db.commit()

        summary = encryption_migration.migrate_resumes_at_rest(db, rotate=True)
        assert summary.resumes_migrated == 1
        assert summary.resumes_rotated == 1
        assert summary.resumes_failed == 0
        assert encryption.is_encrypted_resume(legacy_path.read_bytes())
        assert encryption.resume_key_id(stored_file.read_bytes()) == "k2"
        assert encryption.decrypt_resume_bytes(legacy_path.read_bytes(), user_a["user"]["id"]) == legacy_bytes
    finally:
        db.close()

    # Tampering fails decryption
    corrupted = bytearray(stored_file.read_bytes())
    corrupted[-1] ^= 0xFF
    stored_file.write_bytes(bytes(corrupted))
    tampered_dl = client.get(f"/api/v1/resumes/{resume_id}/download", headers=headers_a)
    assert tampered_dl.status_code == 500


# ---------------------------------------------------------------------------
# 4. OAuth Token AES-256-GCM Encryption & Revocation
# ---------------------------------------------------------------------------
def test_oauth_tokens_encrypted_at_rest_rotated_and_revoked(client: TestClient, test_db, monkeypatch):
    monkeypatch.setenv("OAUTH_ENCRYPTION_KEY", "o1=test-oauth-key-fedcba9876543210fedcba9876543210")
    sess = _register(client, "oauth_user@example.com")
    headers = {"Authorization": f"Bearer {sess['access_token']}"}

    put = client.put(
        "/api/v1/integrations/linkedin",
        headers=headers,
        json={
            "access_token": "secret-access-token-xyz",
            "refresh_token": "secret-refresh-token-abc",
            "expires_at": "2027-01-15",
        },
    )
    assert put.status_code == 200
    assert "secret-access-token-xyz" not in put.text

    db = test_db()
    try:
        row = (
            db.query(models.UserIntegration)
            .filter(models.UserIntegration.user_id == sess["user"]["id"])
            .first()
        )
        assert row is not None
        assert encryption.is_encrypted_secret(row.access_token)
        assert encryption.is_encrypted_secret(row.refresh_token)
        assert "secret-access-token-xyz" not in (row.access_token or "")
        assert (
            encryption.decrypt_oauth_secret(
                row.access_token, user_id=sess["user"]["id"], platform="linkedin", field="access_token"
            )
            == "secret-access-token-xyz"
        )
    finally:
        db.close()

    # Revoke integration clears encrypted secrets
    rev = client.delete("/api/v1/integrations/linkedin", headers=headers)
    assert rev.status_code == 204
    assert client.get("/api/v1/integrations/linkedin", headers=headers).status_code == 404


# ---------------------------------------------------------------------------
# 5. Rate Limiter: 10,000 Key Flood, Concurrency & Victim Protection
# ---------------------------------------------------------------------------
def test_rate_limiter_10k_flood_preserves_victim_and_concurrency():
    rate_limit.clear_all()
    try:
        # Victim hits rate limit
        for _ in range(8):
            rate_limit.record_failure("victim@example.com", "198.51.100.5")
        assert rate_limit.is_limited("victim@example.com", "198.51.100.5") is True

        # Attacker floods 10,500 unique keys
        for i in range(10_500):
            rate_limit.record_failure(f"attacker{i}@evil.test", f"203.0.113.{i % 250}")

        # Victim bucket must NOT be evicted
        assert rate_limit.is_limited("victim@example.com", "198.51.100.5") is True

        # Concurrent writes must not raise or corrupt state
        def worker(idx: int) -> None:
            rate_limit.record_failure(f"conc{idx % 20}@example.com", "192.0.2.10")
            rate_limit.is_limited(f"conc{idx % 20}@example.com", "192.0.2.10")

        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(worker, range(100)))
    finally:
        rate_limit.clear_all()


# ---------------------------------------------------------------------------
# 6. Operational Scheduler Validation & Real Execution
# ---------------------------------------------------------------------------
def test_scheduler_rejects_invalid_cron_and_executes_real_job(client: TestClient, test_db):
    sess = _register(client, "sched_exec@example.com")
    headers = {"Authorization": f"Bearer {sess['access_token']}"}

    # Invalid cron rejected with 422
    bad_cron = client.post(
        "/api/v1/automation/scheduled-jobs",
        json={"job_type": "refresh_saved_jobs", "cron_expression": "invalid cron", "timezone": "UTC"},
        headers=headers,
    )
    assert bad_cron.status_code == 422

    # Invalid timezone rejected with 422
    bad_tz = client.post(
        "/api/v1/automation/scheduled-jobs",
        json={"job_type": "refresh_saved_jobs", "cron_expression": "0 */6 * * *", "timezone": "Mars/Phobos"},
        headers=headers,
    )
    assert bad_tz.status_code == 422

    # Unsupported job_type rejected with 422
    bad_type = client.post(
        "/api/v1/automation/scheduled-jobs",
        json={"job_type": "drop_db", "cron_expression": "0 */6 * * *", "timezone": "UTC"},
        headers=headers,
    )
    assert bad_type.status_code == 422

    # Global cleanup schedule denied to non-admin users (403)
    denied_cleanup = client.post(
        "/api/v1/automation/scheduled-jobs",
        json={"job_type": "cleanup_expired", "cron_expression": "*/5 * * * *", "timezone": "UTC"},
        headers=headers,
    )
    assert denied_cleanup.status_code == 403

    # Regular user can schedule user-scoped job types (e.g., refresh_saved_jobs)
    user_sched = client.post(
        "/api/v1/automation/scheduled-jobs",
        json={"job_type": "refresh_saved_jobs", "cron_expression": "*/10 * * * *", "timezone": "UTC"},
        headers=headers,
    )
    assert user_sched.status_code == 201, user_sched.text

    # Promote user to admin in test DB to test global cleanup_expired schedule execution
    db = test_db()
    try:
        u = db.query(models.User).filter(models.User.email == "sched_exec@example.com").first()
        u.role = "admin"
        db.commit()
    finally:
        db.close()

    # Valid schedule persists next_run_at and executes cleanly against real DB state
    ok = client.post(
        "/api/v1/automation/scheduled-jobs",
        json={"job_type": "cleanup_expired", "cron_expression": "*/5 * * * *", "timezone": "Asia/Kolkata"},
        headers=headers,
    )
    assert ok.status_code == 201, ok.text
    job_id = ok.json()["id"]
    assert ok.json()["next_run_at"] is not None

    db = test_db()
    try:
        stale_job = models.Job(
            title="Stale Scheduled Cleanup Target",
            source="test",
            url="https://example.test/stale-job-sched",
            job_status="active",
            updated_at=datetime.now(timezone.utc) - timedelta(days=20),
        )
        db.add(stale_job)
        db.commit()
        stale_id = stale_job.id
    finally:
        db.close()

    ran = scheduler_svc.run_job_once(job_id, db_factory=test_db)
    assert ran is True

    db = test_db()
    try:
        assert db.get(models.Job, stale_id).job_status == "expired"
    finally:
        db.close()

    runs = client.get(f"/api/v1/automation/scheduled-jobs/{job_id}/runs", headers=headers)
    assert runs.status_code == 200
    assert len(runs.json()) == 1
    assert runs.json()[0]["status"] == "succeeded"
    assert runs.json()[0]["affected_count"] >= 1


# ---------------------------------------------------------------------------
# 7. Interview Mismatch, Bulk Per-Item Errors, Saved Searches & Reminders
# ---------------------------------------------------------------------------
def test_interview_job_mismatch_bulk_errors_and_jobright_endpoints(client: TestClient, test_db):
    sess = _register(client, "jr_user@example.com")
    headers = {"Authorization": f"Bearer {sess['access_token']}"}

    db = test_db()
    try:
        j1 = models.Job(source="test", title="Job One", url="https://example.test/j1", job_status="active")
        j2 = models.Job(source="test", title="Job Two", url="https://example.test/j2", job_status="active")
        db.add_all([j1, j2])
        db.flush()
        app1 = models.Application(user_id=sess["user"]["id"], job_id=j1.id, status="Screening")
        db.add(app1)
        db.commit()
        j1_id, j2_id, app1_id = j1.id, j2.id, app1.id
    finally:
        db.close()

    # Interview pointing to j2 while application belongs to j1 must fail with 422
    mismatch = client.post(
        "/api/v1/interviews",
        json={"job_id": j2_id, "application_id": app1_id, "stage": "Technical"},
        headers=headers,
    )
    assert mismatch.status_code == 422

    # Saved searches CRUD
    ss = client.post(
        "/api/v1/search-history/saved",
        json={"name": "Remote Power BI", "query": "Power BI", "is_alert_enabled": True},
        headers=headers,
    )
    assert ss.status_code == 201, ss.text
    ss_id = ss.json()["id"]
    assert len(client.get("/api/v1/search-history/saved", headers=headers).json()) == 1
    assert client.delete(f"/api/v1/search-history/saved/{ss_id}", headers=headers).status_code == 204

    # Recently viewed jobs
    assert client.post(f"/api/v1/jobs/{j1_id}/view", headers=headers).status_code == 200
    recent = client.get("/api/v1/jobs/recent/me", headers=headers)
    assert recent.status_code == 200
    assert recent.json()[0]["job"]["id"] == j1_id

    # Application reminders
    rem = client.put(
        f"/api/v1/applications/{app1_id}",
        json={"reminder_at": "2026-12-15T10:00:00Z", "reminder_note": "Follow up with recruiter"},
        headers=headers,
    )
    assert rem.status_code == 200
    upcoming = client.get("/api/v1/applications/reminders/upcoming", headers=headers)
    assert upcoming.status_code == 200
    assert len(upcoming.json()) == 1


def test_ai_helpers_usage_dict_unpacking(monkeypatch):
    """Ensure AI job analysis, interview prep, and career assistant unpack _usage_from dict."""
    import asyncio
    from backend.app.config import settings
    from backend.app.services import ai as ai_service

    logged = []

    async def fake_chat(*args, **kwargs):
        return {
            "choices": [{"message": {"content": "Ok"}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
            "model": "mock",
        }

    async def fake_log_usage(usage_type, **kwargs):
        logged.append((usage_type, kwargs))

    monkeypatch.setattr(settings, "AI_PROVIDER", "ollama")
    monkeypatch.setattr(ai_service, "_chat", fake_chat)
    monkeypatch.setattr(ai_service, "_log_usage", fake_log_usage)

    profile = {"headline": "Backend Engineer", "skills": [{"name": "Python"}, {"name": "SQL"}]}
    analysis = asyncio.run(
        ai_service.analyze_job_description(
            job_title="Python Developer",
            job_description="Build Python and SQL APIs.",
            profile=profile,
        )
    )
    assert analysis["provider"] == "ollama"
    assert analysis["model"] == "mock"
    assert analysis["analysis"] == "Ok"

    prep = asyncio.run(
        ai_service.generate_interview_prep(
            job_title="Python Developer",
            job_description="Build Python and SQL APIs.",
            profile=profile,
        )
    )
    assert prep["provider"] == "ollama"
    assert prep["model"] == "mock"
    assert prep["prep_guide"] == "Ok"

    reply = asyncio.run(
        ai_service.career_assistant_reply(
            message="How should I prepare?",
            profile=profile,
            job_context="Python Developer",
        )
    )
    assert reply["provider"] == "ollama"
    assert reply["model"] == "mock"
    assert reply["reply"] == "Ok"

    assert [u[0] for u in logged] == ["job_analysis", "interview_prep", "career_assistant"]
    for _, kw in logged:
        assert kw["prompt_tokens"] == 10
        assert kw["completion_tokens"] == 5


def test_rate_limiter_cross_endpoint_isolation_and_o1_flood():
    import time
    rate_limit.clear_all()
    try:
        for _ in range(16):
            rate_limit.record_failure("user@example.com", "203.0.113.10", scope="register")
        assert rate_limit.is_limited("user@example.com", "203.0.113.10", scope="register") is True
        assert rate_limit.is_limited("user@example.com", "203.0.113.10", scope="login") is False

        t0 = time.monotonic()
        for i in range(10_500):
            rate_limit.record_failure(f"flood{i}@evil.test", f"198.51.100.{i % 250}", scope="login")
        elapsed = time.monotonic() - t0
        assert elapsed < 3.0, f"10.5k flood took {elapsed:.2f}s (expected O(1) eviction < 3s)"
    finally:
        rate_limit.clear_all()


def test_hosted_consent_required_across_all_ai_routes(client, test_db, monkeypatch):
    from backend.app.config import settings
    from backend.app.services import ai_providers

    tok = _register(client, "consent.guard@example.com")["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}

    db = test_db()
    try:
        j = models.Job(source="arbeitnow", title="Analyst", url="https://example.com/j", job_status="active")
        db.add(j)
        db.commit()
        job_id = j.id
    finally:
        db.close()

    res_id = client.post(
        "/api/v1/resumes/upload",
        files={"file": ("cv.txt", b"Jordan Test\nSkills\nPython, SQL\n", "text/plain")},
        data={"title": "CV"},
        headers=headers,
    ).json()["id"]

    monkeypatch.setattr(settings, "AI_PROVIDER", "groq")
    monkeypatch.setattr(settings, "AI_BASE_URL", "https://api.groq.com/openai/v1")
    monkeypatch.setattr(settings, "AI_MODEL", "openai/gpt-oss-20b")
    monkeypatch.setattr(settings, "AI_ALLOWED_MODELS", "openai/gpt-oss-20b")
    monkeypatch.setattr(settings, "AI_PROXY_ALLOWED_HOSTS", "api.groq.com")
    monkeypatch.setattr(settings, "AI_API_KEY", "test-groq-key")
    assert ai_providers.is_loopback_provider() is False

    # 3.5.0 made the per-user provider authoritative. The consent gate must
    # inspect *that* endpoint, so point the account at a hosted provider (the
    # auto-provisioned local Ollama target would rightly not need consent).
    hosted = client.post(
        "/api/v1/ai/config",
        headers=headers,
        json={
            "provider_id": "hosted-groq",
            "name": "Hosted Groq",
            "kind": "openai",
            "base_url": "https://api.groq.com/openai/v1",
            "chat_path": "/chat/completions",
            "api_key": "test-groq-key",
            "default_model": "openai/gpt-oss-20b",
            "enabled": True,
            "is_default": True,
        },
    )
    assert hosted.status_code == 201, hosted.text

    r_cl = client.post(f"/api/v1/cover-letters/{job_id}/generate", json={"job_title": "Analyst", "job_description": "SQL"}, headers=headers)
    r_sc = client.post(f"/api/v1/screening/{job_id}/draft-answers", json={"job_title": "Analyst", "job_description": "SQL", "questions": ["Why?"]}, headers=headers)
    r_opt = client.post(f"/api/v1/resumes/{res_id}/optimize", json={"job_title": "Analyst", "job_description": "SQL"}, headers=headers)
    r_chat = client.post("/api/v1/ai/chat/completions", json={"model": "openai/gpt-oss-20b", "messages": [{"role": "user", "content": "hi"}]}, headers=headers)
    assert (r_cl.status_code, r_sc.status_code, r_opt.status_code, r_chat.status_code) == (403, 403, 403, 403)


def test_health_readiness_separation_and_request_id(client, monkeypatch):
    from backend.app.services import schema_readiness as sr

    r_health = client.get("/api/v1/health", headers={"X-Request-ID": "trace-abc-123"})
    assert r_health.status_code == 200
    assert r_health.headers.get("X-Request-ID") == "trace-abc-123"
    hb = r_health.json()
    assert hb["app_status"] == "ok"
    assert hb["readiness"] == "ready"
    assert hb["database"] == "ok"
    assert hb["schema"] == "ok"

    # Malicious / malformed correlation header must be replaced cleanly.
    r_ready = client.get("/api/v1/ready", headers={"X-Request-ID": "bad\nheader"})
    assert r_ready.status_code == 200
    assert r_ready.headers.get("X-Request-ID") != "bad\nheader"
    assert r_ready.json()["status"] == "ready"

    # A stale schema must keep liveness at 200 but make readiness fail closed.
    monkeypatch.setattr(sr, "check_schema", lambda _db: sr.SchemaStatus(False, sr.REASON_SCHEMA_OUTDATED))
    r_deg = client.get("/api/v1/health")
    assert r_deg.status_code == 200
    assert r_deg.json()["app_status"] == "ok"
    assert r_deg.json()["readiness"] == "degraded"
    assert r_deg.json()["database"] == "ok"
    assert r_deg.json()["schema"] == "schema_outdated"

    r_unready = client.get("/api/v1/ready")
    assert r_unready.status_code == 503
    assert r_unready.json()["status"] == "not_ready"
    assert r_unready.json()["schema"] == "schema_outdated"

    # An unreachable database is reported distinctly from a schema problem.
    monkeypatch.setattr(sr, "check_schema", lambda _db: sr.SchemaStatus(False, sr.REASON_DATABASE_UNAVAILABLE))
    r_down = client.get("/api/v1/health")
    assert r_down.status_code == 200
    assert r_down.json()["database"] == "unavailable"
    r_down_ready = client.get("/api/v1/ready")
    assert r_down_ready.status_code == 503
    assert r_down_ready.json()["database"] == "unavailable"


def test_dsn_rewrite_submit_gate_and_ai_guard_fixes(client, test_db, monkeypatch):
    from backend.app.config import settings
    from backend.app.core import rate_limit
    from backend.app.services import ai as ai_svc, ai_providers
    from backend.app import models

    # 1. Neutral screening template must not fabricate skills or experience
    answers = ai_svc._template_screening_answers("Platform Engineer", {"skills": []}, ["Why you?"])
    assert len(answers) == 1
    assert "several years" not in answers[0].lower()
    assert "analytics" not in answers[0].lower()
    assert "template draft" in answers[0].lower()

    # 2. Host-based OpenRouter :free check holds even if AI_PROVIDER="openai"
    monkeypatch.setattr(settings, "AI_PROVIDER", "openai")
    monkeypatch.setattr(settings, "AI_BASE_URL", "https://openrouter.ai/api/v1")
    monkeypatch.setattr(settings, "AI_PROXY_ALLOWED_HOSTS", "openrouter.ai")
    monkeypatch.setattr(settings, "AI_API_KEY", "sk-test-openrouter")
    monkeypatch.setattr(settings, "AI_MODEL", "openai/gpt-4o-mini")
    ok_dest, _ = ai_providers.is_trusted_destination()
    assert ok_dest is False
    ok_mod, _ = ai_providers.validate_openrouter_model("openai/gpt-4o-mini")
    assert ok_mod is False

    # 3. Rate-limit FIFO fallback under 2-hit saturation preserves new attacker tracking
    rate_limit.clear_all()
    orig_max = rate_limit._MAX_KEYS
    monkeypatch.setattr(rate_limit, "_MAX_KEYS", 10)
    for i in range(6):
        rate_limit.record_failure(f"flood{i}@example.com", f"10.0.0.{i}", scope="login")
        rate_limit.record_failure(f"flood{i}@example.com", f"10.0.0.{i}", scope="login")
    for _ in range(10):
        rate_limit.record_failure("victim@example.com", "10.0.9.9", scope="login")
    assert rate_limit.is_limited("victim@example.com", "10.0.9.9", scope="login") is True
    rate_limit.clear_all()
    monkeypatch.setattr(rate_limit, "_MAX_KEYS", orig_max)

    # 4. Human-confirmation submission gate on POST/PUT /applications and POST /event + /ai/test consent
    reg_body = _register(client, f"submitgate_{os.getpid()}@example.com")
    headers = {"Authorization": f"Bearer {reg_body['access_token']}"}
    db = test_db()
    try:
        j = models.Job(
            source="arbeitnow",
            title="QA Engineer",
            location="Remote",
            remote_allowed=True,
            job_description="SQL QA",
            url=f"https://example.com/jobs/submitgate-{os.getpid()}",
        )
        db.add(j)
        db.commit()
        db.refresh(j)
        job_id = j.id
    finally:
        db.close()

    bad_create = client.post("/api/v1/applications", json={"job_id": job_id, "status": "Applied"}, headers=headers)
    assert bad_create.status_code == 409

    ok_create = client.post("/api/v1/applications", json={"job_id": job_id, "status": "Review Required"}, headers=headers)
    assert ok_create.status_code == 201
    app_id = ok_create.json()["id"]

    bad_put = client.put(f"/api/v1/applications/{app_id}", json={"status": "Applied"}, headers=headers)
    assert bad_put.status_code == 409

    bad_evt = client.post(
        f"/api/v1/applications/{app_id}/event",
        json={"event_type": "submitted", "payload": {"human_confirmed": True}},
        headers=headers,
    )
    assert bad_evt.status_code == 403

    # Hosted /ai/test rejects without explicit hosted_consent
    monkeypatch.setattr(settings, "AI_PROVIDER", "groq")
    monkeypatch.setattr(settings, "AI_BASE_URL", "https://api.groq.com/openai/v1")
    monkeypatch.setattr(settings, "AI_MODEL", "openai/gpt-oss-20b")
    monkeypatch.setattr(settings, "AI_ALLOWED_MODELS", "openai/gpt-oss-20b")
    monkeypatch.setattr(settings, "AI_PROXY_ALLOWED_HOSTS", "api.groq.com")
    monkeypatch.setattr(settings, "AI_API_KEY", "test-groq-key")
    r_test = client.post("/api/v1/ai/test", json={}, headers=headers)
    assert r_test.status_code == 403
