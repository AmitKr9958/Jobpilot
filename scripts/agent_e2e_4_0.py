"""JobPilot Pro 4.0 â€” full-stack autonomous application E2E.

Starts the real local stack (Node mock ATS on :8792, Playwright browser service on
:8791, in-process FastAPI app, mock Google Sheets) and drives the complete
workflow through the public API with the *real* worker and *real* Chrome:

    profile/resume -> knowledge facts -> Sheets queue -> sync -> eligibility ->
    open -> analyse -> answer -> fill -> validate -> submit -> confirmation ->
    sheet update -> duplicate prevention -> CAPTCHA stop -> missing-info inbox ->
    resolve -> emergency stop

No external network calls; nothing is submitted to a real employer.

Run: backend\\.venv\\Scripts\\python.exe scripts\\agent_e2e_4_0.py
Evidence: tmp/agent-e2e-4.0-results.json
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BACKEND = REPO / "backend"
sys.path.insert(0, str(REPO))
os.chdir(BACKEND)

DB_FILE = BACKEND / "data" / "e2e_agent4.db"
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

RESULTS: list[dict] = []


def check(name: str, ok: bool, detail="") -> None:
    RESULTS.append({"name": name, "ok": bool(ok), "detail": str(detail)[:500]})
    print(f"[{'PASS' if ok else 'FAIL'}] {name} :: {str(detail)[:200]}")


def wait_http(url: str, timeout: float = 60.0) -> dict | None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            response = httpx.get(url, timeout=2.0)
            if response.status_code == 200:
                return response.json()
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.5)
    return None


def start_service(name: str, script: Path, log: Path) -> subprocess.Popen:
    log.parent.mkdir(parents=True, exist_ok=True)
    handle = open(log, "ab", buffering=0)
    proc = subprocess.Popen(  # noqa: S603
        ["node", str(script)],
        cwd=str(REPO),
        stdout=handle,
        stderr=subprocess.STDOUT,
        close_fds=True,
    )
    print(f"started {name} pid={proc.pid} -> {log}")
    return proc


def main() -> int:
    mock_ats = start_service("mock-ats", REPO / "agent" / "mock-ats-server.mjs", BACKEND / "tmp" / "agent-worker" / "e2e-mock-ats.log")
    browser = start_service("browser-service", REPO / "agent" / "browser-service.mjs", BACKEND / "tmp" / "agent-worker" / "e2e-browser.log")
    try:
        ats_health = wait_http("http://127.0.0.1:8792/health")
        browser_health = wait_http("http://127.0.0.1:8791/health")
        check("mock ATS server is up", bool(ats_health), str(ats_health)[:100])
        check("browser service is up with Chrome", bool(browser_health and browser_health.get("healthy")), str(browser_health)[:150])
        if not browser_health or not browser_health.get("healthy"):
            return finish(mock_ats, browser, 1)

        httpx.get("http://127.0.0.1:8792/reset", timeout=5)

        from backend.app.tests.mock_google_sheets import MockGoogleSheets

        with MockGoogleSheets() as sheets_mock:
            os.environ["JOBPILOT_SHEETS_MOCK_URL"] = sheets_mock.url
            code = run_workflow(sheets_mock)
            return finish(mock_ats, browser, code)
    finally:
        pass


def run_workflow(sheets_mock) -> int:
    from backend.app.main import app
    from backend.app.services.agent import queue as agent_queue
    from backend.app.services.agent.contracts import SHEET_COLUMNS

    MOCK = "http://127.0.0.1:8792"
    email = f"agent-e2e-{int(time.time())}@example.com"
    password = "StrongPass123"

    with TestClient(app) as client:
        # --- registration + profile ---------------------------------------
        reg = client.post("/api/v1/auth/register", json={"email": email, "password": password, "full_name": "Priya Nair"})
        check("registration", reg.status_code in {200, 201}, reg.status_code)
        token = reg.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        profile = client.put(
            "/api/v1/users/me/profile",
            headers=headers,
            json={
                "full_name": "Priya Nair",
                "email": email,
                "phone": "+91 90000 11111",
                "location": "Noida, India",
                "linkedin_url": "https://www.linkedin.com/in/priya-nair",
                "headline": "Senior Power BI Developer / BI Team Lead",
                "total_experience_years": 10,
                "bio_summary": "BI lead with 10.5 years; 40+ dashboards for Brightspeed and Virgin Media.",
            },
        )
        check("profile saved", profile.status_code == 200, profile.status_code)
        client.put(
            "/api/v1/users/me/preferences",
            headers=headers,
            json={
                "preferred_locations": "Noida, Delhi NCR, Gurugram, Remote",
                "target_designations": "Senior Power BI Developer, BI Lead, Power BI Developer",
                "remote_allowed": True,
                "auto_apply": False,
                "approval_required": True,
            },
        )
        for skill in ("Power BI", "DAX", "SQL", "Microsoft Fabric", "Azure"):
            client.post("/api/v1/users/me/skills", headers=headers, json={"name": skill, "proficiency": 4})
        client.post(
            "/api/v1/users/me/work-experience",
            headers=headers,
            json={
                "company": "Contoso Analytics Pvt Ltd",
                "designation": "Senior Power BI Developer / BI Team Lead",
                "start_date": "2022-03-01",
                "current": True,
                "description": "Led 4 analysts; 40+ dashboards for Brightspeed and Virgin Media.",
            },
        )
        client.post(
            "/api/v1/users/me/work-experience",
            headers=headers,
            json={
                "company": "Northwind Data Solutions",
                "designation": "BI Developer",
                "start_date": "2018-01-01",
                "end_date": "2022-02-28",
                "description": "Semantic models, DAX optimization, row-level security, on-prem gateway.",
            },
        )
        client.post(
            "/api/v1/users/me/work-experience",
            headers=headers,
            json={
                "company": "Adventure Works",
                "designation": "Data Analyst",
                "start_date": "2016-04-01",
                "end_date": "2017-12-31",
                "description": "SQL reporting, dashboards, incremental refresh.",
            },
        )
        client.post(
            "/api/v1/users/me/certifications",
            headers=headers,
            json={"name": "PL-300 (pursuing, not passed)", "issuer": "Microsoft"},
        )
        resume_upload = client.post(
            "/api/v1/resumes/upload",
            headers=headers,
            files={
                "file": (
                    "resume.txt",
                    b"Priya Nair\nSenior Power BI Developer / BI Team Lead\nNoida, India\n"
                    b"priya@example.com | +91 90000 11111\n\nSUMMARY\nBI lead with 10.5 years.\n\n"
                    b"WORK EXPERIENCE\nContoso Analytics Pvt Ltd\nSenior Power BI Developer | Mar 2022 - Present\n"
                    b"- Led a team of 4 analysts.\n- Built 40+ dashboards for Brightspeed and Virgin Media.\n\n"
                    b"SKILLS\nPower BI, DAX, SQL, Microsoft Fabric, Azure\n\n"
                    b"CERTIFICATIONS\nPL-300 (pursuing, not passed)\n",
                    "text/plain",
                )
            },
            data={"title": "Priya Nair Master Resume"},
        )
        check("resume uploaded", resume_upload.status_code == 201, resume_upload.status_code)

        # --- knowledge engine ---------------------------------------------
        seeded = client.post("/api/v1/agent/knowledge/seed", headers=headers)
        check("knowledge seeded from profile + resume", seeded.status_code == 200 and seeded.json()["seeded"] > 0, seeded.json() if seeded.status_code == 200 else seeded.text)
        facts = client.get("/api/v1/agent/knowledge", headers=headers).json()["items"]
        approved = [f for f in facts if f["status"] in {"VERIFIED", "USER_APPROVED"}]
        check("approved facts available for answers", len(approved) >= 4, f"{len(approved)} approved of {len(facts)}")
        check("every fact carries provenance", all((f.get("source_document") or "") for f in approved), approved[:2])

        # Approve the consequential facts a form may ask about (exact seeded keys).
        by_key = {(f["category"], f["key"]): f for f in facts}
        approvals = [
            ("preferences", "expected_salary", "3200000", "INR 32,00,000 per year"),
            ("preferences", "notice_period", "60", "60 days"),
            ("preferences", "work_authorization", "Yes", "Authorized to work in India"),
            ("preferences", "availability", "Immediate", "Available immediately"),
            ("skills", "power_bi_years", "7", "7 years"),
            ("skills", "dax_years", "7", "7 years"),
            ("skills", "sql_years", "9", "9 years"),
        ]
        approved_count = 0
        for category, key, value, display in approvals:
            fact = by_key.get((category, key))
            if not fact:
                continue
            put = client.put(
                f"/api/v1/agent/knowledge/{fact['id']}",
                headers=headers,
                json={"value": value, "display_value": display, "status": "USER_APPROVED"},
            )
            if put.status_code == 200:
                approved_count += 1
        check("consequential facts approved by the user", approved_count >= 5, f"{approved_count} approved")
        # Keep a record of what the operator approved for evidence.
        facts_after = client.get("/api/v1/agent/knowledge", headers=headers).json()["items"]
        check("user-approved facts survive", any(f["status"] == "USER_APPROVED" for f in facts_after), len(facts_after))

        # --- Google Sheets queue (mock) -----------------------------------
        rows = [list(SHEET_COLUMNS)]
        rows.append(
            [
                "JOB-1001",
                "Acme Analytics",
                "Senior Power BI Developer",
                f"{MOCK}/single_page.html",
                "Remote",
                "Power BI, DAX, SQL. 8-12 years experience. Build dashboards.",
                "Full Time",
                "INR 30-40 LPA",
                "",
                "1",
                "pending",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
            ]
        )
        rows.append(
            [
                "JOB-1002",
                "Acme Analytics",
                "BI Lead (CAPTCHA demo)",
                f"{MOCK}/captcha.html",
                "Noida, India",
                "Power BI lead with team management. 10+ years.",
                "Full Time",
                "",
                "",
                "2",
                "pending",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
            ]
        )
        spreadsheet_id = sheets_mock.seed_spreadsheet(rows)
        link = client.post("/api/v1/agent/sheets/spreadsheet", headers=headers, json={"spreadsheet_id": spreadsheet_id})
        check("spreadsheet linked", link.status_code == 200 and link.json()["sheets_spreadsheet_id"] == spreadsheet_id, link.status_code)
        oauth_url = client.get("/api/v1/agent/sheets/oauth-url", headers=headers)
        check("oauth url generated (mock)", oauth_url.status_code == 200 and "access_type=offline" in oauth_url.json()["url"], oauth_url.status_code)
        auth_code = f"e2e-code-{int(time.time())}"
        sheets_mock.issue_auth_code(auth_code)
        callback = client.post("/api/v1/agent/sheets/oauth-callback", headers=headers, json={"code": auth_code})
        check("oauth callback connects", callback.status_code == 200, callback.text[:200])
        sync = client.post("/api/v1/agent/sheets/sync", headers=headers)
        check("sheets sync imports queue", sync.status_code == 200 and sync.json()["imported"] == 2, sync.json() if sync.status_code == 200 else sync.text)

        status = client.get("/api/v1/agent/status", headers=headers).json()
        check("status reports sheets connected", status["sheets"]["connected"] is True, status["sheets"])
        check("status reports browser healthy", status["browser"]["healthy"] is True, status["browser"])
        check("status reports pending jobs", status["stats"]["pending"] == 2, status["stats"])

        # --- run 1: submit the single-page application --------------------
        run1 = client.post("/api/v1/agent/run-once", headers=headers, timeout=300)
        check("run-once processed one job", run1.status_code == 200 and run1.json()["processed"] == 1, run1.text[:300])
        jobs = client.get("/api/v1/agent/jobs", headers=headers).json()["items"]
        submitted_jobs = [j for j in jobs if j["status"] == "submitted"]
        check("eligible job submitted", len(submitted_jobs) == 1, [(j["title"], j["status"], j["last_error"]) for j in jobs])
        apps = client.get("/api/v1/agent/applications", headers=headers).json()["items"]
        submitted_app = next((a for a in apps if a["status"] == "submitted"), None)
        if submitted_app is None:
            check("application confirmed with reference", False, [(a["status"], a.get("error_details")) for a in apps])
            return 0
        check("application confirmed with reference", submitted_app["confirmation_reference"] == "APP-2026-0001", submitted_app.get("confirmation_reference"))
        check("ATS platform recorded", bool(submitted_app and submitted_app["ats_platform"] == "generic"), submitted_app and submitted_app.get("ats_platform"))
        detail = client.get(f"/api/v1/agent/applications/{submitted_app['id']}", headers=headers).json()
        actions = {row["action"] for row in detail["attempts"]}
        check("attempt audit covers open/fill/submit", {"open", "fill", "submit"} <= actions, sorted(actions))
        check("answers persisted with status", len(detail["answers"]) >= 2, [a["status"] for a in detail["answers"]])
        evidence = client.get(f"/api/v1/agent/evidence/{submitted_app['id']}", headers=headers)
        check("submission evidence downloadable", evidence.status_code == 200 and len(evidence.content) > 50, evidence.status_code)
        submissions = httpx.get(f"{MOCK}/submissions", timeout=5).json()
        count = len(submissions) if isinstance(submissions, list) else len(submissions.get("submissions", []))
        check("mock ATS received exactly one submission", count == 1, count)
        sheet_state = sheets_mock.state  # snapshot
        check("sheet updated with status/reference", _sheet_cell(sheets_mock, spreadsheet_id, "JOB-1001", "Application_Reference") == "APP-2026-0001", _sheet_cell(sheets_mock, spreadsheet_id, "JOB-1001", "Application_Status"))

        # --- run 2: CAPTCHA job stops for human input ---------------------
        run2 = client.post("/api/v1/agent/run-once", headers=headers, timeout=300)
        check("second run processed captcha job", run2.status_code == 200 and run2.json()["processed"] == 1, run2.text[:200])
        jobs = client.get("/api/v1/agent/jobs", headers=headers).json()["items"]
        captcha_job = next((j for j in jobs if j["external_job_id"] == "JOB-1002"), None)
        check("captcha job held for human", bool(captcha_job and captcha_job["status"] == "awaiting_input"), captcha_job and (captcha_job["status"], captcha_job["last_error"]))
        missing = client.get("/api/v1/agent/missing-info", headers=headers).json()["items"]
        check("missing-info inbox populated", len(missing) >= 1, [m["reason"] for m in missing][:2])
        submissions_after = httpx.get(f"{MOCK}/submissions", timeout=5).json()
        count_after = len(submissions_after) if isinstance(submissions_after, list) else len(submissions_after.get("submissions", []))
        check("captcha never submitted", count_after == 1, count_after)

        # resolve the missing information
        resolve = client.post(
            f"/api/v1/agent/missing-info/{missing[0]['id']}/resolve",
            headers=headers,
            json={"answer": "I will complete the CAPTCHA manually.", "approve_as_fact": True},
        )
        check("missing info resolvable", resolve.status_code == 200 and resolve.json()["resolved"] is True, resolve.text[:200])
        check("resolve can store an approved fact", bool(resolve.json().get("fact_id")), resolve.json())

        # --- duplicate prevention ----------------------------------------
        dup = client.post(
            "/api/v1/agent/jobs",
            headers=headers,
            json={
                "url": f"{MOCK}/single_page.html?utm_source=duplicate",
                "external_job_id": "JOB-1001-B",
                "company": "Acme Analytics",
                "title": "Senior Power BI Developer",
                "location": "Remote",
            },
        )
        check("duplicate queue entry accepted for evaluation", dup.status_code == 201, dup.status_code)
        run3 = client.post("/api/v1/agent/run-once", headers=headers, timeout=300)
        dup_job = client.get("/api/v1/agent/jobs", headers=headers).json()["items"]
        dup_row = next((j for j in dup_job if j["external_job_id"] == "JOB-1001-B"), None)
        check("duplicate application prevented", bool(dup_row and dup_row["status"] in {"duplicate", "skipped"}), dup_row and dup_row["status"])
        submissions_final = httpx.get(f"{MOCK}/submissions", timeout=5).json()
        count_final = len(submissions_final) if isinstance(submissions_final, list) else len(submissions_final.get("submissions", []))
        check("no second submission from the duplicate", count_final == 1, count_final)

        # --- emergency stop ---------------------------------------------
        estop = client.post("/api/v1/agent/worker/emergency-stop", headers=headers)
        check("emergency stop engages", estop.status_code == 200 and estop.json()["emergency_stop"] is True, estop.status_code)
        client.post(
            "/api/v1/agent/jobs",
            headers=headers,
            json={"url": f"{MOCK}/single_page.html?new=1", "external_job_id": "JOB-1003", "title": "Senior Power BI Developer", "location": "Remote"},
        )
        blocked_run = client.post("/api/v1/agent/run-once", headers=headers)
        check("emergency stop prevents processing", blocked_run.status_code == 200 and blocked_run.json()["processed"] == 0, blocked_run.json())
        resume = client.post("/api/v1/agent/worker/resume", headers=headers)
        check("resume clears emergency stop", resume.status_code == 200 and resume.json()["resumed"] is True, resume.status_code)

        # --- settings + activity + knowledge API -------------------------
        updated = client.put("/api/v1/agent/settings", headers=headers, json={"auto_submit": True, "max_attempts": 3, "ai_model": "qwen3.5:2b"})
        check("settings round-trip", updated.status_code == 200 and updated.json()["auto_submit"] is True, updated.json())
        activity = client.get("/api/v1/agent/activity", headers=headers).json()["items"]
        events = {row["event"] for row in activity}
        check("activity log records the workflow", {"submitted", "human_required", "duplicate_skipped"} <= events or len(events) >= 3, sorted(events))
        fact_create = client.post(
            "/api/v1/agent/knowledge",
            headers=headers,
            json={"category": "screening_answers", "key": "custom_notice", "value": "60 days", "status": "USER_APPROVED"},
        )
        check("knowledge fact can be created via API", fact_create.status_code == 201, fact_create.text[:150])

    return 0


def _sheet_cell(mock, spreadsheet_id: str, job_id: str, column: str):
    """Read a cell from the mock spreadsheet state."""
    from backend.app.services.agent.contracts import SHEET_COLUMNS

    try:
        doc = mock.state.spreadsheets.get(spreadsheet_id)
        if not doc:
            return None
        tabs = doc.get("sheets") or {}
        tab = next(iter(tabs.values()), None)
        if not tab:
            return None
        values = tab.get("rows") or []
        if not values:
            return None
        header = [str(cell) for cell in values[0]]
        if column not in header:
            return None
        col = header.index(column)
        for row in values[1:]:
            if row and str(row[0]) == job_id:
                return row[col] if col < len(row) else None
    except Exception:  # noqa: BLE001
        return None
    return None


def finish(mock_ats: subprocess.Popen, browser: subprocess.Popen, code: int) -> int:
    for proc in (browser, mock_ats):
        try:
            proc.terminate()
            proc.wait(timeout=10)
        except Exception:  # noqa: BLE001
            proc.kill()
    passed = len([r for r in RESULTS if r["ok"]])
    failed = len(RESULTS) - passed
    out = BACKEND.parent / "tmp" / "agent-e2e-4.0-results.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps({"passed": passed, "failed": failed, "total": len(RESULTS), "results": RESULTS}, indent=2),
        encoding="utf-8",
    )
    print(f"\nAGENT E2E SUMMARY passed={passed} failed={failed} total={len(RESULTS)}")
    print(f"Evidence: {out}")
    if failed:
        print("FAILURES:")
        for row in RESULTS:
            if not row["ok"]:
                print("  -", row["name"], "::", row["detail"])
    return 1 if failed else code


if __name__ == "__main__":
    raise SystemExit(main())

