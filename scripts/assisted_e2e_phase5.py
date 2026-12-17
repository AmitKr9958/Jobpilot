"""Phase 5 — human-assisted execution, full-stack E2E (real Chrome + mock ATS).

Runs the real FastAPI app (TestClient, isolated SQLite), the real Node mock ATS
fixtures and the real Playwright browser service:

  fixture queue (30/22/61/9/11) -> CAPTCHA pause -> human solves -> resume ->
  identity re-check -> answer preview -> validated submit -> independent
  verification + SHA-256 evidence -> duplicate refusal -> reconciliation.

No real employer is contacted; nothing is submitted outside 127.0.0.1.

Run: backend\\.venv\\Scripts\\python.exe scripts\\assisted_e2e_phase5.py
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BACKEND = REPO / "backend"
sys.path.insert(0, str(REPO))
os.chdir(BACKEND)

DB_FILE = BACKEND / "data" / "phase5_e2e.db"
DB_FILE.unlink(missing_ok=True)
os.environ["DATABASE_URL"] = f"sqlite:///./data/{DB_FILE.name}"
os.environ["ENVIRONMENT"] = "test"
os.environ["CREATE_ALL_ON_START"] = "true"
os.environ["SCHEDULER_ENABLED"] = "false"
os.environ["JOBPILOT_BROWSER_URL"] = "http://127.0.0.1:8791"
os.environ.setdefault("SECRET_KEY", "test-only-secret-key-not-for-any-deployment-0123456789")
os.environ.setdefault("RESUME_ENCRYPTION_KEY", "test-resume-key-0123456789abcdef0123456789abcdef")
os.environ.setdefault("OAUTH_ENCRYPTION_KEY", "test-oauth-key-fedcba9876543210fedcba9876543210")

import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

MOCK = "http://127.0.0.1:8792"
BROWSER = "http://127.0.0.1:8791"
RESULTS: list[dict] = []


def check(name: str, ok: bool, detail="") -> None:
    RESULTS.append({"name": name, "ok": bool(ok), "detail": str(detail)[:500]})
    print(f"[{'PASS' if ok else 'FAIL'}] {name} :: {str(detail)[:200]}")


def main() -> int:
    mock_health = httpx.get(f"{MOCK}/health", timeout=5).json()
    browser_health = httpx.get(f"{BROWSER}/health", timeout=20).json()
    check("mock ATS is up", bool(mock_health.get("healthy")), mock_health)
    check("browser service is up with Chrome", bool(browser_health.get("healthy")), browser_health.get("chrome"))
    if not browser_health.get("healthy"):
        return finish(1)
    httpx.get(f"{MOCK}/reset", timeout=5)

    from backend.app.main import app

    with TestClient(app) as client:
        email = f"phase5-{os.getpid()}@example.com"
        reg = client.post(
            "/api/v1/auth/register",
            json={"email": email, "password": "StrongPass123", "full_name": "Priya Nair"},
        )
        check("registration", reg.status_code in {200, 201}, reg.status_code)
        headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
        client.put(
            "/api/v1/users/me/profile",
            headers=headers,
            json={
                "full_name": "Priya Nair",
                "email": "priya@example.com",
                "phone": "+91 90000 11111",
                "location": "Noida, India",
                "headline": "Senior Power BI Developer",
                "total_experience_years": 10,
            },
        )
        client.post("/api/v1/users/me/skills", headers=headers, json={"name": "Power BI", "proficiency": 5})
        resume = client.post(
            "/api/v1/resumes/upload",
            headers=headers,
            files={"file": ("resume.txt", b"Priya Nair\nSenior Power BI Developer\nNoida, India\n", "text/plain")},
            data={"title": "Priya Nair Master Resume"},
        )
        check("resume uploaded for the required file input", resume.status_code == 201, resume.status_code)

        # --- candidate facts + fixture queue ------------------------------
        facts = client.post("/api/v1/agent/assisted/seed-facts", headers=headers)
        check("phase5 candidate facts seeded", facts.status_code == 200 and facts.json()["seeded"] >= 6, facts.json())
        client.post("/api/v1/agent/knowledge/seed", headers=headers)  # identity facts from profile
        seeded = client.post("/api/v1/agent/assisted/seed-fixtures", headers=headers, json={"base_url": MOCK})
        check("133 fixture items queued", seeded.status_code == 201 and seeded.json()["created"] == 133, seeded.json() if seeded.status_code == 201 else seeded.text)
        counts = client.get("/api/v1/agent/assisted/counts", headers=headers).json()
        check("queue totals match the brief", counts["total"] == 133, counts)
        check("portal split 30/22/61", counts["by_portal"].get("greenhouse") == 30 and counts["by_portal"].get("smartrecruiters") == 22 and counts["by_portal"].get("enterprise_login") == 61, counts["by_portal"])
        check("9 prepared / 11 missing-information", counts["prepared"] == 9 and counts["awaiting_input"] == 11, counts)
        check("113 placed on human-verification hold", counts["blocked_human"] == 113, counts["blocked_human"])
        check("no submissions counted at intake", counts["attempted"] == 0 and counts["submitted_unverified"] == 0 and counts["verified"] == 0, counts)

        # --- a real human-assisted item: CAPTCHA -> human solves -> resume --
        imported = client.post(
            "/api/v1/agent/assisted/import",
            headers=headers,
            json={
                "rows": [
                    {
                        "url": f"{MOCK}/captcha.html?human=1",
                        "company": "Acme Analytics",
                        "title": "Senior Data Engineer",
                        "portal_type": "greenhouse",
                        "external_id": "E2E-HUMAN-1",
                    }
                ]
            },
        )
        check("human-assisted item imported", imported.status_code == 201 and imported.json()["created"] == 1, imported.json() if imported.status_code == 201 else imported.text)
        queue = client.get("/api/v1/agent/assisted/queue?status=paused_human", headers=headers).json()["items"]
        item = next(row for row in queue if row["external_id"] == "E2E-HUMAN-1")
        item_id = item["id"]

        opened = client.post(f"/api/v1/agent/assisted/items/{item_id}/open", headers=headers)
        check("open detects the CAPTCHA", opened.status_code == 200 and opened.json()["challenge"] == "captcha", opened.json() if opened.status_code == 200 else opened.text)
        session_id = opened.json()["session_id"]
        check("item paused for the human", opened.json()["status"] == "paused_human", opened.json().get("status"))
        check("required action explains the CAPTCHA", "CAPTCHA" in (opened.json().get("required_action") or ""), opened.json().get("required_action"))

        paused_resume = client.post(f"/api/v1/agent/assisted/items/{item_id}/resume", headers=headers)
        check("resume refuses while still blocked", paused_resume.status_code == 200 and paused_resume.json()["resumed"] is False, paused_resume.json())

        # The human completes the challenge; the legit application page is now shown.
        nav = httpx.post(
            f"{BROWSER}/sessions/{session_id}/navigate",
            json={"url": f"{MOCK}/single_page.html?human=1"},
            timeout=60,
        )
        check("human-completed page loads", nav.status_code == 200 and nav.json().get("ok"), nav.text[:200])
        resumed = client.post(f"/api/v1/agent/assisted/items/{item_id}/resume", headers=headers)
        check("resume re-checks and accepts the form", resumed.status_code == 200 and resumed.json()["resumed"] is True, resumed.json() if resumed.status_code == 200 else resumed.text)
        check("identity re-verified after the human step", resumed.json()["status"] == "ready", resumed.json().get("status"))

        preview = client.post(f"/api/v1/agent/assisted/items/{item_id}/preview", headers=headers)
        check("answers preview available", preview.status_code == 200 and preview.json()["total"] >= 1, preview.json() if preview.status_code == 200 else preview.text)
        preview_answers = {a["question"].lower(): a for a in preview.json()["answers"]}
        check("preview carries sources for approved answers", any(a.get("source_fact") for a in preview.json()["answers"]), [(a["question"], a.get("source_fact")) for a in preview.json()["answers"]])
        if any("ctc" in q or "salary" in q for q in preview_answers):
            salary = next(a for q, a in preview_answers.items() if "ctc" in q or "salary" in q)
            check("salary preview never uses the 8 LPA last-drawn figure as current", "8" not in str(salary.get("answer") or ""), salary)

        submitted = client.post(f"/api/v1/agent/assisted/items/{item_id}/submit", headers=headers)
        check("validated submit succeeds", submitted.status_code == 200 and submitted.json().get("submitted") is True, submitted.json() if submitted.status_code == 200 else submitted.text)
        check("confirmation reference captured", submitted.json().get("reference") == "APP-2026-0001", submitted.json())
        check("submission stays unverified until checked", submitted.json().get("status") == "submitted", submitted.json().get("status"))
        counts = client.get("/api/v1/agent/assisted/counts", headers=headers).json()
        check("counts separate attempted/submitted/verified", counts["attempted"] == 1 and counts["submitted_unverified"] == 1 and counts["verified"] == 0, counts)

        verified = client.post(f"/api/v1/agent/assisted/items/{item_id}/verify", headers=headers)
        body = verified.json() if verified.status_code == 200 else {}
        check("independent verification succeeds", verified.status_code == 200 and body.get("verified") is True, body or verified.text[:300])
        digest = body.get("evidence_sha256") or ""
        check("evidence SHA-256 recorded", len(digest) == 64, digest)
        evidence_path = body.get("evidence_path")
        if evidence_path:
            path = Path(evidence_path)
            if not path.is_absolute():
                path = Path.cwd() / path
            check("evidence file matches its hash", path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == digest, str(path))
        counts = client.get("/api/v1/agent/assisted/counts", headers=headers).json()
        check("verified count is separate from submitted", counts["verified"] == 1 and counts["submitted_unverified"] == 0, counts)

        duplicate = client.post(f"/api/v1/agent/assisted/items/{item_id}/submit", headers=headers)
        check("duplicate submission refused", duplicate.status_code == 200 and duplicate.json().get("blocked") is True and duplicate.json().get("submitted") is False, duplicate.json())
        submissions = httpx.get(f"{MOCK}/submissions", timeout=5).json()
        total_submissions = len(submissions) if isinstance(submissions, list) else len(submissions.get("submissions", []))
        check("mock ATS received exactly one submission", total_submissions == 1, total_submissions)

        registry = client.get("/api/v1/agent/assisted/registry", headers=headers).json()["items"]
        check("registry has one verified row", len(registry) == 1 and registry[0]["status"] == "verified", registry[:1])

        recon = client.post("/api/v1/agent/assisted/reconcile", headers=headers).json()
        check("reconciliation reports queue vs registry", recon["queue_total"] == 134 and recon["registry_total"] == 1, recon)
        check("missing external 1,306 source is disclosed", recon["external_reconciliation"]["available"] is False and recon["external_reconciliation"]["expected_records"] == 1306, recon["external_reconciliation"])

        # Blocked portals never reach submission.
        queue = client.get("/api/v1/agent/assisted/queue?limit=2000", headers=headers).json()["items"]
        datadome_item = next(row for row in queue if row["portal_type"] == "smartrecruiters")
        blocked_open = client.post(f"/api/v1/agent/assisted/items/{datadome_item['id']}/open", headers=headers)
        check("DataDome item pauses, never submits", blocked_open.status_code == 200 and blocked_open.json()["challenge"] == "datadome", blocked_open.text[:200])
        blocked_submit = client.post(f"/api/v1/agent/assisted/items/{datadome_item['id']}/submit", headers=headers)
        check("blocked item submit refused", blocked_submit.status_code == 200 and blocked_submit.json().get("submitted") is False, blocked_submit.json())

        # TechTorch / Weekday rules
        rule_rows = client.post(
            "/api/v1/agent/assisted/import",
            headers=headers,
            json={
                "rows": [
                    {"url": f"{MOCK}/single_page.html?t=1", "company": "TechTorch", "title": "Power BI Developer", "external_id": "E2E-TECH"},
                    {"url": f"{MOCK}/single_page.html?w=1", "company": "Weekday AI", "title": "BI Developer", "external_id": "E2E-WEEKDAY"},
                ]
            },
        )
        check("TechTorch/Weekday items imported", rule_rows.status_code == 201 and rule_rows.json()["created"] == 2, rule_rows.text[:200])
        queue = client.get("/api/v1/agent/assisted/queue?limit=2000", headers=headers).json()["items"]
        for external_id, label in (("E2E-TECH", "TechTorch UNKNOWN rate"), ("E2E-WEEKDAY", "Weekday current-salary field")):
            row = next(item for item in queue if item["external_id"] == external_id)
            check(f"{label} pauses for user input", row["status"] == "awaiting_input", row["status"])
            blocked = client.post(f"/api/v1/agent/assisted/items/{row['id']}/submit", headers=headers)
            check(f"{label} cannot be submitted", blocked.status_code == 200 and blocked.json().get("submitted") is False, blocked.json())

        # close the browser session cleanly
        httpx.post(f"{BROWSER}/sessions/{session_id}/close", timeout=10)

    return finish(0)


def finish(code: int) -> int:
    passed = len([r for r in RESULTS if r["ok"]])
    failed = len(RESULTS) - passed
    out = REPO / "tmp" / "phase5-e2e-results.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"passed": passed, "failed": failed, "total": len(RESULTS), "results": RESULTS}, indent=2), encoding="utf-8")
    print(f"\nPHASE 5 E2E SUMMARY passed={passed} failed={failed} total={len(RESULTS)}")
    print(f"Evidence: {out}")
    if failed:
        print("FAILURES:")
        for row in RESULTS:
            if not row["ok"]:
                print("  -", row["name"], "::", row["detail"])
    return 1 if failed else code


if __name__ == "__main__":
    raise SystemExit(main())
