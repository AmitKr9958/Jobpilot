"""Reproducible live-discovery acceptance probe against a temporary database.

Runs a synthetic account through the real FastAPI routes, persists a genuine
Greenhouse job, recomputes the canonical match, verifies the public source URL
responds, and writes a JSON evidence file.  It never touches the configured
developer/production database and never creates an application or submits
anything.

Run from the JobPilot Pro repository root:

    backend/.venv/Scripts/python.exe scripts/live_discovery_evidence.py \
        --output docs/evidence/live-discovery-2026-12-25.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _prepare_environment(db_path: Path) -> None:
    # These are unmistakably synthetic test values, never deployment secrets.
    os.environ["ENVIRONMENT"] = "test"
    os.environ["CREATE_ALL_ON_START"] = "true"
    os.environ["SCHEDULER_ENABLED"] = "false"
    os.environ["DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"
    os.environ["SECRET_KEY"] = "live-evidence-test-secret-key-0123456789abcdef"
    os.environ["RESUME_ENCRYPTION_KEY"] = (
        "live-evidence-test-resume-key-0123456789abcdef"
    )
    os.environ["OAUTH_ENCRYPTION_KEY"] = (
        "live-evidence-test-oauth-key-fedcba9876543210"
    )


def run(output: Path) -> dict:
    with tempfile.TemporaryDirectory(
        prefix="jobpilot-live-discovery-", ignore_cleanup_errors=True
    ) as temp:
        db_path = Path(temp) / "live-discovery.sqlite3"
        _prepare_environment(db_path)

        # Import after the environment is final: db.session creates engines at
        # import time and must not see the developer database URL.
        from fastapi.testclient import TestClient

        from backend.app.main import app
        from backend.app.db import session as db_session
        from backend.app.db import models

        with TestClient(app) as client:
            email = "live-discovery-evidence@example.com"
            password = "SyntheticLivePass123!"
            registered = client.post(
                "/api/v1/auth/register",
                json={
                    "email": email,
                    "password": password,
                    "full_name": "Synthetic Verification Candidate",
                },
            )
            assert registered.status_code == 201, registered.text
            login = client.post(
                "/api/v1/auth/login",
                data={"username": email, "password": password},
            )
            assert login.status_code == 200, login.text
            headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

            # Clearly synthetic candidate data. It mirrors the requested target
            # preferences without claiming any real person's history.
            profile_payload = {
                "full_name": "Synthetic Verification Candidate",
                "headline": "Power BI Lead / Analytics Manager",
                "location": "Gurugram, India",
                "total_experience_years": 11,
                "relevant_experience_years": 11,
                "bio_summary": (
                    "Synthetic verification fixture: Power BI, DAX, Microsoft "
                    "Fabric, SQL, data modelling and analytics team leadership."
                ),
            }
            profile = client.put(
                "/api/v1/users/me/profile", headers=headers, json=profile_payload
            )
            assert profile.status_code == 200, profile.text

            for skill in (
                "Power BI",
                "Power BI Service",
                "DAX",
                "Power Query",
                "Microsoft Fabric",
                "SQL",
                "Data Modeling",
                "Microsoft Azure",
                "Analytics",
                "Business Intelligence",
            ):
                response = client.post(
                    "/api/v1/users/me/skills",
                    headers=headers,
                    json={"name": skill, "proficiency": 4},
                )
                assert response.status_code == 201, response.text

            preferences = client.put(
                "/api/v1/users/me/preferences",
                headers=headers,
                json={
                    "preferred_locations": (
                        "Delhi NCR, Gurgaon, Gurugram, Noida, Faridabad, "
                        "Pune, Hyderabad, Remote"
                    ),
                    "target_designations": (
                        "Power BI Lead, BI Lead, Lead Power BI Developer, "
                        "Analytics Manager, Assistant Manager BI, "
                        "Power BI / Fabric / BI Manager, "
                        "Data Reporting / MIS leadership"
                    ),
                    "required_skills": "Power BI, DAX, Fabric, SQL",
                    "remote_allowed": True,
                    "approval_required": True,
                    "auto_apply": False,
                },
            )
            assert preferences.status_code == 200, preferences.text

            payload = {
                "keywords": "analytics",
                "location": "Gurugram",
                "sources": ["greenhouse:mongodb"],
                "limit": 10,
            }
            discovered = client.post(
                "/api/v1/jobs/discover", headers=headers, json=payload
            )
            assert discovered.status_code == 200, discovered.text
            first = discovered.json()
            assert first["unavailable"] == [], first["unavailable"]
            assert first["created"] >= 1, first
            matching = [
                row
                for row in first["jobs"]
                if row["title"] == "Director, Analytics"
                and row["company_name"] == "MongoDB"
                and row["location"] == "Gurugram"
            ]
            assert len(matching) == 1, first["jobs"]
            job = matching[0]

            # Repeating the real discovery must not insert a second record.
            repeated = client.post(
                "/api/v1/jobs/discover", headers=headers, json=payload
            )
            assert repeated.status_code == 200, repeated.text
            second = repeated.json()
            assert second["created"] == 0, second
            assert second["existing"] >= 1, second

            job_ids = [row["id"] for row in first["jobs"]]
            batch = client.post(
                "/api/v1/jobs/match/batch",
                headers=headers,
                json={"job_ids": job_ids, "recompute": True},
            )
            assert batch.status_code == 200, batch.text
            matches = batch.json()["matches"]
            match = next(row for row in matches if row["job_id"] == job["id"])

            ranked = client.get(
                "/api/v1/jobs/recommended?limit=10&scan=100", headers=headers
            )
            assert ranked.status_code == 200, ranked.text
            ranked_rows = ranked.json()
            assert any(row["job"]["id"] == job["id"] for row in ranked_rows)

            filtered = client.post(
                "/api/v1/jobs/search",
                headers=headers,
                json={
                    "keywords": "Director Analytics",
                    "location": "Gurugram",
                    "posted_after": job["posted_date"],
                },
            )
            assert filtered.status_code == 200, filtered.text
            filtered_rows = filtered.json()
            assert any(row["id"] == job["id"] for row in filtered_rows)

            with db_session.SessionLocal() as db:
                persisted = db.get(models.Job, job["id"])
                assert persisted is not None
                persisted_jobs = db.query(models.Job).count()
                persisted_matches = db.query(models.JobMatchScore).count()
                persisted_sources = {
                    row[0]: row[1]
                    for row in db.query(models.Job.source, models.Job.id)
                    .filter(models.Job.is_deleted != True)  # noqa: E712
                    .all()
                }

        # Validate the direct employer URL outside the app, with redirects.
        with httpx.Client(
            timeout=httpx.Timeout(30.0, connect=10.0),
            follow_redirects=True,
            headers={"User-Agent": "JobPilotPro/1.0 live-discovery-verification"},
        ) as http:
            page = http.get(job["url"])
        assert page.status_code == 200, (page.status_code, job["url"])

        # Release SQLite file handles before TemporaryDirectory cleanup.
        db_session.engine.dispose()
        import asyncio

        asyncio.run(db_session.async_engine.dispose())

        evidence = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "repository": "AmitKr9958/Jobpilot",
            "working_branch": "remediation/production-final-20261225",
            "database": "isolated temporary SQLite file (not developer/production)",
            "candidate": "SYNTHETIC verification fixture (not a real applicant)",
            "search": payload,
            "provider": {
                "source": "greenhouse:mongodb",
                "api": "https://boards-api.greenhouse.io/v1/boards/mongodb/jobs",
                "unavailable": first["unavailable"],
                "retrieved_at": datetime.now(timezone.utc).isoformat(),
            },
            "job": {
                "id": job["id"],
                "title": job["title"],
                "company_name": job["company_name"],
                "location": job["location"],
                "remote_allowed": job["remote_allowed"],
                "employment_type": job["employment_type"],
                "posted_date": job["posted_date"],
                "source": job["source"],
                "url": job["url"],
                "job_status": job["job_status"],
            },
            "source_url_check": {
                "status_code": page.status_code,
                "final_url": str(page.url),
                "opened": True,
            },
            "deduplication": {
                "first_created": first["created"],
                "first_existing": first["existing"],
                "repeat_created": second["created"],
                "repeat_existing": second["existing"],
            },
            "persistence": {
                "jobs": persisted_jobs,
                "match_scores": persisted_matches,
                "job_sources": persisted_sources,
            },
            "match": {
                "match_score": match["match_score"],
                "match_percent": match["match_percent"],
                "subscores": match["subscores"],
                "recommendation": match["subscores"].get("recommendation"),
            },
            "ranking": {
                "recommended_endpoint_contains_job": True,
                "recommended_total_returned": len(ranked_rows),
                "top_job_id": ranked_rows[0]["job"]["id"] if ranked_rows else None,
            },
            "registry_filter": {
                "query": "Director Analytics",
                "location": "Gurugram",
                "result_count": len(filtered_rows),
                "contains_discovered_job": True,
            },
        }

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return evidence


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "docs" / "evidence" / "live-discovery.json",
    )
    args = parser.parse_args()
    evidence = run(args.output)
    print(
        json.dumps(
            {
                "output": str(args.output),
                "job": {
                    "title": evidence["job"]["title"],
                    "company": evidence["job"]["company_name"],
                    "location": evidence["job"]["location"],
                    "url": evidence["job"]["url"],
                },
                "source_url_status": evidence["source_url_check"]["status_code"],
                "match_percent": evidence["match"]["match_percent"],
                "dedup": evidence["deduplication"],
                "persistence": evidence["persistence"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
