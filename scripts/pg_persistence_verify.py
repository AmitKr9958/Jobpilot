"""PostgreSQL 17 persistence verification harness for JobPilot Pro.

This harness is deliberately black-box: it drives the *real* HTTP API of a
running backend, then independently inspects PostgreSQL with psycopg2 to prove
the records were committed.  It never uses SQLite and never mocks a response.

Two phases exist so the caller can restart the backend in between:

    python scripts/pg_persistence_verify.py --phase seed
    # ... restart backend ...
    python scripts/pg_persistence_verify.py --phase verify

Every workflow below is exercised against the isolated ``jobpilot_e2e``
database, which is separate from the developer database ``jobpilot``.

Exit code 0 only when every check passes.  Any FAIL/BLOCKED yields exit 1.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import psycopg2
import requests

DEFAULT_BASE = os.environ.get("JOBPILOT_BASE_URL", "http://127.0.0.1:8000")
DEFAULT_DB = os.environ.get(
    "JOBPILOT_PG_DSN",
    "postgresql://jobpilot_test:jobpilot_test@127.0.0.1:5432/jobpilot_e2e",
)
ARTIFACT_DIR = Path(__file__).resolve().parent.parent / "tmp" / "pg_verify"
CHECKPOINT = ARTIFACT_DIR / "checkpoint.json"

PASSWORD = "PgVerify!2026x"


class Checks:
    def __init__(self) -> None:
        self.rows: list[dict] = []

    def add(self, step: str, ok: bool, detail: str = "", status: str | None = None) -> bool:
        self.rows.append(
            {
                "step": step,
                "status": status or ("PASS" if ok else "FAIL"),
                "detail": detail,
            }
        )
        mark = "PASS" if ok else (status or "FAIL")
        print(f"[{mark}] {step}: {detail}" if detail else f"[{mark}] {step}")
        return ok

    def expect(self, step: str, ok: bool, detail: str = "") -> bool:
        return self.add(step, ok, detail)

    def counts(self) -> dict:
        passed = sum(1 for r in self.rows if r["status"] == "PASS")
        failed = sum(1 for r in self.rows if r["status"] == "FAIL")
        blocked = sum(1 for r in self.rows if r["status"] == "BLOCKED")
        return {"passed": passed, "failed": failed, "blocked": blocked, "total": len(self.rows)}


def db_connect(dsn: str):
    parsed = urlparse(dsn)
    return psycopg2.connect(
        host=parsed.hostname or "127.0.0.1",
        port=parsed.port or 5432,
        user=parsed.username,
        password=parsed.password,
        dbname=(parsed.path or "/jobpilot_e2e").lstrip("/"),
        connect_timeout=10,
    )


def query_one(dsn: str, sql: str, params: tuple = ()):
    with db_connect(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchone()


def api(method: str, path: str, *, token: str | None = None, **kwargs):
    headers = kwargs.pop("headers", {})
    if token:
        headers["Authorization"] = f"Bearer {token}"
    url = f"{BASE}{path}"
    return requests.request(method, url, headers=headers, timeout=30, **kwargs)


def now_ms() -> int:
    return int(time.time() * 1000)


def write_checkpoint(data: dict) -> None:
    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    CHECKPOINT.write_text(json.dumps(data, indent=2), encoding="utf-8")


def read_checkpoint() -> dict:
    return json.loads(CHECKPOINT.read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- #
# Phase: seed
# --------------------------------------------------------------------------- #
def phase_seed(checks: Checks) -> dict:
    state: dict = {"started_at": datetime.now(timezone.utc).isoformat()}
    email = f"pgverify.{now_ms()}@example.com"
    state["email"] = email
    state["password"] = PASSWORD

    # 1. Health + database readiness (proves the app is wired to PostgreSQL)
    r = api("GET", "/api/v1/health")
    checks.expect("health_endpoint", r.status_code == 200, f"HTTP {r.status_code}")
    health = r.json() if r.status_code == 200 else {}
    checks.expect(
        "health_database_ok",
        health.get("database") == "ok" and health.get("readiness") == "ready",
        f"database={health.get('database')} readiness={health.get('readiness')}",
    )

    # 2. Registration
    r = api(
        "POST",
        "/api/v1/auth/register",
        json={"email": email, "password": PASSWORD, "full_name": "PG Verify User"},
    )
    ok = r.status_code == 201 and bool(r.json().get("access_token"))
    checks.expect("user_registration", ok, f"HTTP {r.status_code}")
    if not ok:
        state["error"] = r.text[:500]
        return state
    body = r.json()
    token = body["access_token"]
    user_id = body["user"]["id"]
    state["user_id"] = user_id

    # 3. Login (fresh token via the real credential flow)
    r = api(
        "POST",
        "/api/v1/auth/login",
        data={"username": email, "password": PASSWORD},
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    checks.expect("user_login", r.status_code == 200, f"HTTP {r.status_code}")
    if r.status_code == 200:
        token = r.json()["access_token"]

    # 4. Session/token validation
    r = api("GET", "/api/v1/users/me", token=token)
    checks.expect(
        "token_validation",
        r.status_code == 200 and r.json().get("id") == user_id,
        f"HTTP {r.status_code}",
    )

    # 4b. Unauthenticated access is rejected
    r = api("GET", "/api/v1/users/me")
    checks.expect("unauthenticated_rejected", r.status_code == 401, f"HTTP {r.status_code}")

    # 5. Profile persistence
    r = api(
        "PUT",
        "/api/v1/users/me/profile",
        token=token,
        json={
            "full_name": "PG Verify User",
            "headline": "Analytics Engineer",
            "location": "Noida",
            "total_experience_years": 8,
            "bio_summary": "Data and BI specialist.",
        },
    )
    checks.expect("profile_upsert", r.status_code == 200, f"HTTP {r.status_code}")

    # 6. Preferences persistence
    r = api(
        "PUT",
        "/api/v1/users/me/preferences",
        token=token,
        json={
            "preferred_locations": "Noida, Gurgaon",
            "remote_allowed": True,
            "min_salary": 1200000,
            "max_salary": 2400000,
            "required_skills": "Python, SQL, Power BI",
            "seniority": "senior",
            "auto_apply": False,
            "approval_required": True,
        },
    )
    checks.expect("preferences_upsert", r.status_code == 200, f"HTTP {r.status_code}")

    # 7. Resume upload + parsing metadata
    resume_text = (
        "PG Verify User\nAnalytics Engineer\nEmail: %s\n"
        "Summary: Eight years building BI dashboards and ETL pipelines.\n"
        "Skills: Python, SQL, Power BI, Azure Data Factory\n"
        "Experience:\n- Lead Analytics Engineer at Example Corp 2019-2026\n"
        "Education:\n- B.Tech Computer Science, 2016\n" % email
    )
    r = api(
        "POST",
        "/api/v1/resumes/upload",
        token=token,
        files={"file": ("pg_verify_resume.txt", resume_text.encode("utf-8"), "text/plain")},
        data={"title": "PG Verify Resume"},
    )
    ok = r.status_code == 201
    checks.expect("resume_upload", ok, f"HTTP {r.status_code}")
    resume_id = None
    if ok:
        resume = r.json()
        resume_id = resume.get("id")
        state["resume_id"] = resume_id
        checks.expect(
            "resume_word_count_parsed",
            int(resume.get("word_count") or 0) > 0,
            f"word_count={resume.get('word_count')}",
        )
        r2 = api("GET", f"/api/v1/resumes/{resume_id}/sections", token=token)
        checks.expect("resume_sections_persisted", r2.status_code == 200, f"HTTP {r2.status_code}")

    # 8. Promote the fixture user to admin so job ingestion can be exercised
    with db_connect(DB) as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE users SET role='admin' WHERE id=%s", (user_id,))
            conn.commit()
    r = api("POST", "/api/v1/jobs", token=token, json={
        "source": "pg_verify_harness",
        "title": f"Persistence Verification Engineer {now_ms()}",
        "url": f"https://example.com/pg-verify/{now_ms()}",
        "location": "Remote",
        "remote_allowed": True,
        "employment_type": "full_time",
        "job_description": "Verify PostgreSQL persistence end to end with SQL and BI skills.",
        "job_status": "active",
    })
    checks.expect("job_creation", r.status_code == 201, f"HTTP {r.status_code}")
    job_id = None
    if r.status_code == 201:
        job_id = r.json()["id"]
        state["job_id"] = job_id

    # 9. Job retrieval
    if job_id:
        r = api("GET", f"/api/v1/jobs/{job_id}", token=token)
        checks.expect("job_retrieval", r.status_code == 200, f"HTTP {r.status_code}")

    # 10. Job search (bare-array contract)
    r = api("POST", "/api/v1/jobs/search", token=token, json={"keywords": "Persistence Verification"})
    ok = r.status_code == 200 and isinstance(r.json(), list)
    checks.expect("job_search_shape", ok, f"HTTP {r.status_code} list={isinstance(r.json() if r.status_code==200 else None, list)}")
    if ok and job_id:
        checks.expect(
            "job_search_contains_created_job",
            any(item.get("id") == job_id for item in r.json()),
            f"matches={len(r.json())}",
        )

    # 11. Job matching
    if job_id:
        r = api("POST", "/api/v1/jobs/match/batch", token=token, json={"job_ids": [job_id], "recompute": True})
        ok = r.status_code == 200 and any(m.get("job_id") == job_id for m in r.json().get("matches", []))
        checks.expect("job_matching", ok, f"HTTP {r.status_code}")
        if ok:
            state["match_score"] = r.json()["matches"][0].get("score")

    # 12. Saved job creation + retrieval
    if job_id:
        r = api("POST", "/api/v1/saved-jobs", token=token, json={"job_id": job_id, "notes": "pg verify"})
        checks.expect("saved_job_create", r.status_code == 201, f"HTTP {r.status_code}")
        r = api("GET", "/api/v1/saved-jobs", token=token)
        ok = r.status_code == 200 and any(i.get("job_id") == job_id for i in r.json().get("items", []))
        checks.expect("saved_job_retrieval", ok, f"HTTP {r.status_code}")
        # Duplicate save must conflict, not duplicate the row
        r = api("POST", "/api/v1/saved-jobs", token=token, json={"job_id": job_id})
        checks.expect("saved_job_duplicate_rejected", r.status_code == 409, f"HTTP {r.status_code}")

    app_id = None
    if job_id:
        # 13. Application creation (never auto-applied)
        r = api("POST", "/api/v1/applications", token=token, json={
            "job_id": job_id,
            "status": "Review Required",
            "reviewed": False,
            "application_url": f"https://example.com/pg-verify/{job_id}",
        })
        ok = r.status_code == 201
        checks.expect("application_create", ok, f"HTTP {r.status_code}")
        if ok:
            app_id = r.json()["id"]
            state["application_id"] = app_id
            checks.expect(
                "application_not_auto_applied",
                r.json().get("status") == "Review Required" and not r.json().get("submission_date"),
                f"status={r.json().get('status')}",
            )

        # 14. Duplicate application rejected (unique constraint)
        r = api("POST", "/api/v1/applications", token=token, json={"job_id": job_id, "status": "Review Required"})
        checks.expect("duplicate_application_rejected", r.status_code == 409, f"HTTP {r.status_code}")

    if app_id:
        # 15. Human-confirmation gate: submit without confirm must be refused
        r = api("PUT", f"/api/v1/applications/{app_id}/submit", token=token)
        checks.expect("submit_without_confirmation_rejected", r.status_code == 409, f"HTTP {r.status_code}")

        # Submit while unreviewed must also be refused
        r = api("PUT", f"/api/v1/applications/{app_id}/submit?confirm=true", token=token)
        checks.expect("submit_while_unreviewed_rejected", r.status_code == 409, f"HTTP {r.status_code}")

        # 16. Mark reviewed, then authorized submission
        r = api("PUT", f"/api/v1/applications/{app_id}", token=token, json={"reviewed": True})
        checks.expect("application_mark_reviewed", r.status_code == 200, f"HTTP {r.status_code}")

        r = api("PUT", f"/api/v1/applications/{app_id}/submit?confirm=true", token=token)
        ok = r.status_code == 200 and r.json().get("status") == "Applied" and bool(r.json().get("submission_date"))
        checks.expect("authorized_submission", ok, f"HTTP {r.status_code}")
        state["submission_date"] = r.json().get("submission_date") if r.status_code == 200 else None

        # 17. Application status update
        r = api("PUT", f"/api/v1/applications/{app_id}", token=token, json={"status": "Interview", "notes": "Onsite round scheduled"})
        ok = r.status_code == 200 and r.json().get("status") == "Interview"
        checks.expect("application_status_update", ok, f"HTTP {r.status_code}")

        # Audit event trail
        r = api("GET", f"/api/v1/applications/{app_id}/events", token=token)
        checks.expect("application_events_recorded", r.status_code == 200 and len(r.json()) >= 2, f"HTTP {r.status_code} events={len(r.json()) if r.status_code==200 else 0}")

    # 18. Dashboard analytics
    r = api("GET", "/api/v1/analytics/dashboard", token=token)
    checks.expect("dashboard_analytics", r.status_code == 200, f"HTTP {r.status_code}")
    if r.status_code == 200:
        state["analytics_keys"] = sorted(r.json().keys())[:12]

    # 19. Notifications
    r = api("GET", "/api/v1/notifications", token=token)
    checks.expect("notifications_read", r.status_code == 200, f"HTTP {r.status_code}")

    # 20. Cross-user isolation: a second user must not see the first user's rows
    other_email = f"pgverify.other.{now_ms()}@example.com"
    r = api("POST", "/api/v1/auth/register", json={"email": other_email, "password": PASSWORD, "full_name": "Other"})
    if r.status_code == 201:
        other_token = r.json()["access_token"]
        r = api("GET", "/api/v1/applications?page=1&page_size=100", token=other_token)
        items = r.json().get("items", []) if r.status_code == 200 else []
        checks.expect("cross_user_application_isolation", r.status_code == 200 and not any(i.get("id") == app_id for i in items), f"HTTP {r.status_code} items={len(items)}")
        r = api("GET", "/api/v1/saved-jobs", token=other_token)
        items = r.json().get("items", []) if r.status_code == 200 else []
        checks.expect("cross_user_saved_job_isolation", r.status_code == 200 and len(items) == 0, f"HTTP {r.status_code} items={len(items)}")
        r = api("GET", f"/api/v1/applications/{app_id}", token=other_token)
        checks.expect("cross_user_application_read_denied", r.status_code == 404, f"HTTP {r.status_code}")
    else:
        checks.add("cross_user_isolation", False, f"second registration HTTP {r.status_code}", status="FAIL")

    # 21. Direct SQL proof of committed rows + constraints
    with db_connect(DB) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, email, role, token_version FROM users WHERE id=%s", (user_id,))
            row = cur.fetchone()
            checks.expect("sql_user_row", row is not None, f"row={row}")
            cur.execute("SELECT count(*) FROM user_profiles WHERE user_id=%s", (user_id,))
            checks.expect("sql_profile_row", cur.fetchone()[0] == 1)
            cur.execute("SELECT count(*) FROM candidate_preferences WHERE user_id=%s", (user_id,))
            checks.expect("sql_preferences_row", cur.fetchone()[0] == 1)
            if resume_id:
                cur.execute("SELECT file_path, word_count, status FROM resumes WHERE id=%s AND user_id=%s", (resume_id, user_id))
                rrow = cur.fetchone()
                checks.expect("sql_resume_row", rrow is not None and int(rrow[1] or 0) > 0, f"row={rrow}")
                cur.execute("SELECT count(*) FROM resume_sections WHERE resume_id=%s", (resume_id,))
                checks.expect("sql_resume_sections", cur.fetchone()[0] >= 1)
            if job_id:
                cur.execute("SELECT source, title FROM jobs WHERE id=%s", (job_id,))
                checks.expect("sql_job_row", cur.fetchone() is not None)
                cur.execute("SELECT count(*) FROM saved_jobs WHERE user_id=%s AND job_id=%s", (user_id, job_id))
                checks.expect("sql_saved_job_row", cur.fetchone()[0] == 1, "exactly one (unique constraint)")
                cur.execute("SELECT count(*) FROM job_match_scores WHERE user_id=%s AND job_id=%s", (user_id, job_id))
                checks.expect("sql_match_score_row", cur.fetchone()[0] >= 1)
            if app_id:
                cur.execute("SELECT status, reviewed, submission_date FROM applications WHERE id=%s AND user_id=%s", (app_id, user_id))
                arow = cur.fetchone()
                checks.expect("sql_application_row", arow is not None, f"row={arow}")
                checks.expect("sql_application_owned_by_user", arow is not None)
            # FK integrity: no orphaned user-owned rows
            cur.execute(
                "SELECT count(*) FROM applications a LEFT JOIN users u ON u.id=a.user_id WHERE u.id IS NULL"
            )
            checks.expect("fk_no_orphan_applications", cur.fetchone()[0] == 0)
            cur.execute(
                "SELECT count(*) FROM saved_jobs s LEFT JOIN jobs j ON j.id=s.job_id WHERE j.id IS NULL"
            )
            checks.expect("fk_no_orphan_saved_jobs", cur.fetchone()[0] == 0)

    state["finished_at"] = datetime.now(timezone.utc).isoformat()
    return state


# --------------------------------------------------------------------------- #
# Phase: verify (runs after a backend restart)
# --------------------------------------------------------------------------- #
def phase_verify(checks: Checks, cp: dict) -> dict:
    state: dict = {"verified_at": datetime.now(timezone.utc).isoformat()}
    email = cp["email"]
    user_id = cp["user_id"]

    r = api("GET", "/api/v1/health")
    health = r.json() if r.status_code == 200 else {}
    checks.expect("post_restart_health", r.status_code == 200 and health.get("database") == "ok", f"HTTP {r.status_code} database={health.get('database')}")

    # Login again after restart
    r = api("POST", "/api/v1/auth/login", data={"username": email, "password": PASSWORD}, headers={"Content-Type": "application/x-www-form-urlencoded"})
    checks.expect("login_after_restart", r.status_code == 200, f"HTTP {r.status_code}")
    if r.status_code != 200:
        return state
    token = r.json()["access_token"]

    r = api("GET", "/api/v1/users/me", token=token)
    checks.expect("user_survived_restart", r.status_code == 200 and r.json().get("id") == user_id)

    r = api("GET", "/api/v1/users/me/profile", token=token)
    checks.expect("profile_survived_restart", r.status_code == 200 and r.json().get("headline") == "Analytics Engineer", f"HTTP {r.status_code}")

    r = api("GET", "/api/v1/users/me/preferences", token=token)
    prefs = r.json() if r.status_code == 200 else {}
    checks.expect("preferences_survived_restart", r.status_code == 200 and prefs.get("preferred_locations") == "Noida, Gurgaon", f"HTTP {r.status_code}")

    resume_id = cp.get("resume_id")
    if resume_id:
        r = api("GET", f"/api/v1/resumes/{resume_id}", token=token)
        checks.expect("resume_survived_restart", r.status_code == 200, f"HTTP {r.status_code}")

    job_id = cp.get("job_id")
    if job_id:
        r = api("GET", f"/api/v1/jobs/{job_id}", token=token)
        checks.expect("job_survived_restart", r.status_code == 200, f"HTTP {r.status_code}")
        r = api("GET", "/api/v1/saved-jobs", token=token)
        checks.expect("saved_job_survived_restart", r.status_code == 200 and any(i.get("job_id") == job_id for i in r.json().get("items", [])))

    app_id = cp.get("application_id")
    if app_id:
        r = api("GET", f"/api/v1/applications/{app_id}", token=token)
        ok = r.status_code == 200
        checks.expect("application_survived_restart", ok, f"HTTP {r.status_code}")
        if ok:
            body = r.json()
            checks.expect("application_status_persisted", body.get("status") == "Interview", f"status={body.get('status')}")
            checks.expect("submission_date_persisted", bool(body.get("submission_date")), f"submission_date={body.get('submission_date')}")
            checks.expect("reviewed_flag_persisted", body.get("reviewed") is True, f"reviewed={body.get('reviewed')}")
        r = api("GET", f"/api/v1/applications/{app_id}/events", token=token)
        checks.expect("application_events_survived_restart", r.status_code == 200 and len(r.json()) >= 2)

    r = api("GET", "/api/v1/analytics/dashboard", token=token)
    checks.expect("analytics_survived_restart", r.status_code == 200, f"HTTP {r.status_code}")

    # PostgreSQL re-check after restart
    with db_connect(DB) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM users WHERE id=%s", (user_id,))
            checks.expect("sql_user_after_restart", cur.fetchone()[0] == 1)
            if job_id:
                cur.execute("SELECT count(*) FROM jobs WHERE id=%s", (job_id,))
                checks.expect("sql_job_after_restart", cur.fetchone()[0] == 1)
            if app_id:
                cur.execute("SELECT status, submission_date FROM applications WHERE id=%s", (app_id,))
                row = cur.fetchone()
                checks.expect("sql_application_after_restart", row is not None and row[0] == "Interview", f"row={row}")
            # Alembic version must be at head after restart
            cur.execute("SELECT version_num FROM alembic_version")
            checks.expect("alembic_head_persisted", cur.fetchone()[0] == "e3f7a9c1b204", "revision e3f7a9c1b204")

    state["finished_at"] = datetime.now(timezone.utc).isoformat()
    return state


BASE = DEFAULT_BASE
DB = DEFAULT_DB


def main() -> int:
    global BASE, DB
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", choices=["seed", "verify"], required=True)
    parser.add_argument("--base-url", default=DEFAULT_BASE)
    parser.add_argument("--dsn", default=DEFAULT_DB)
    args = parser.parse_args()
    BASE = args.base_url.rstrip("/")
    DB = args.dsn

    checks = Checks()
    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)

    if args.phase == "seed":
        state = phase_seed(checks)
        if "error" in state:
            payload = {"phase": "seed", "counts": checks.counts(), "checks": checks.rows, "state": state}
            (ARTIFACT_DIR / "seed_report.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
            return 1
        write_checkpoint(state)
        payload = {"phase": "seed", "counts": checks.counts(), "checks": checks.rows, "state": state}
        (ARTIFACT_DIR / "seed_report.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    else:
        cp = read_checkpoint()
        state = phase_verify(checks, cp)
        payload = {"phase": "verify", "counts": checks.counts(), "checks": checks.rows, "state": state}
        (ARTIFACT_DIR / "verify_report.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    counts = checks.counts()
    print("\n=== SUMMARY ===")
    print(json.dumps(counts))
    return 0 if counts["failed"] == 0 and counts["blocked"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
