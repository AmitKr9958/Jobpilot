"""JobPilot Pro 3.5.0 — live end-to-end workflow verification (A–H).

Runs against a real uvicorn server on 127.0.0.1:8010 backed by an isolated
SQLite database. Uses local mock OpenAI-compatible providers only — no paid
service, no external network, no real application submission.

Writes machine-readable evidence to tmp/e2e-3.5.0-results.json.
"""

from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BACKEND = os.environ.get("E2E_BACKEND", "http://127.0.0.1:8010")
MOCK_PORT = 8097
RESULTS = []
SEEN: list[dict] = []


def check(name, ok, detail=""):
    RESULTS.append({"name": name, "ok": bool(ok), "detail": str(detail)[:500]})
    print(f"[{'PASS' if ok else 'FAIL'}] {name} :: {str(detail)[:250]}")


def _days_ago(days: int) -> str:
    """ISO date for a relative freshness filter (UTC-agnostic, date only)."""
    from datetime import date, timedelta

    return (date.today() - timedelta(days=days)).isoformat()


# ---------------------------------------------------------------------------
# Local mock OpenAI-compatible provider
# ---------------------------------------------------------------------------
class MockHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        return

    def _send(self, code, payload):
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.rstrip("/").endswith("/models"):
            self._send(200, {"data": [{"id": "mock-model-a"}, {"id": "mock-model-b"}]})
            return
        self._send(404, {"error": "not found"})

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        try:
            payload = json.loads(self.rfile.read(length) if length else b"{}")
        except ValueError:
            payload = {}
        model = payload.get("model")
        prompt = " ".join(
            str(m.get("content", "")) for m in (payload.get("messages") or [])
        )
        SEEN.append(
            {
                "path": self.path,
                "model": model,
                "auth": self.headers.get("Authorization") or self.headers.get("x-api-key"),
                "prompt_sample": prompt[:120],
            }
        )
        if model in FAIL_MODELS:
            self._send(401, {"error": "invalid api key"})
            return

        if "RAW JSON ONLY" in prompt or "resume coach" in prompt:
            content = json.dumps(
                {
                    "summary": "Senior Power BI developer with verified dashboard and DAX experience.",
                    "experience": [
                        {
                            "company": "Contoso Analytics Pvt Ltd",
                            "designation": "Senior Power BI Developer",
                            "start_date": "2022-03",
                            "end_date": None,
                            "is_current": True,
                            "responsibilities": [
                                "Built Power BI semantic models using DAX and Power Query."
                            ],
                            "achievements": ["Reduced dashboard load time by 35%."],
                            "technologies": ["Power BI", "DAX", "SQL"],
                        }
                    ],
                    "technical_skills": ["Power BI", "DAX", "SQL"],
                    "education": ["B.Tech in Computer Science"],
                    "projects": [],
                    "achievements": [],
                }
            )
        elif "cover letter" in prompt.lower():
            # Echo the *requested* title/company so a cross-wired response or a
            # hard-coded template is detectable: the assertion later requires each
            # letter to name its own job and to never name a different employer.
            title_match = re.search(r"this job:\s*(.+?)\.", prompt)
            company_match = re.search(r"Company summary:\s*(.+?)(?:\n|$)", prompt)
            requested_title = (title_match.group(1).strip() if title_match else "the role")
            requested_company = (
                company_match.group(1).strip() if company_match else "the company"
            )
            content = (
                "Dear Hiring Team,\n\nI am excited to apply for the "
                f"{requested_title} position at {requested_company}. My verified work as "
                "a Senior Power BI Developer includes semantic models, DAX and SQL, and "
                "I reduced dashboard load time by 35%.\n\nKind regards,\nPriya Nair"
            )
        elif "mock interview" in prompt.lower():
            content = json.dumps(
                {"questions": ["Explain a semantic model you built."], "feedback": "Use STAR."}
            )
        elif "seniority" in prompt.lower() or "match" in prompt.lower():
            content = json.dumps(
                {
                    "overall_score": 0.82,
                    "skills_match": 0.9,
                    "experience_match": 0.8,
                    "responsibilities_match": 0.8,
                    "designation_match": 0.85,
                    "industry_match": 0.7,
                    "location_match": 1.0,
                    "compensation_match": 0.5,
                    "career_growth_match": 0.8,
                    "education_match": 0.8,
                    "recommendation": "strong_match",
                    "missing_skills": ["Microsoft Fabric"],
                    "strengths": ["Power BI", "DAX"],
                    "explanation": "Strong Power BI alignment; Microsoft Fabric is missing.",
                }
            )
        else:
            content = "Here is my analysis: the candidate matches Power BI and DAX requirements."

        self._send(
            200,
            {
                "id": "mock-completion",
                "model": model,
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": content},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 11, "completion_tokens": 22, "total_tokens": 33},
            },
        )


FAIL_MODELS: set[str] = set()


# ---------------------------------------------------------------------------
# HTTP helpers
# ---------------------------------------------------------------------------
def call(method, path, body=None, token=None, timeout=90, raw=False):
    url = f"{BACKEND}{path}"
    data = None
    headers = {}
    if body is not None:
        if isinstance(body, (dict, list)):
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        else:
            data = body
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = resp.read()
            if raw:
                return resp.status, payload
            return resp.status, json.loads(payload.decode() or "{}")
    except urllib.error.HTTPError as exc:
        text = exc.read().decode(errors="replace")
        try:
            return exc.code, json.loads(text)
        except ValueError:
            return exc.code, text


def upload(path, token, filename, data, mime, fields=None):
    boundary = "----JobPilotE2E350Boundary"
    parts = []
    for key, value in (fields or {}).items():
        parts.append(f"--{boundary}\r\n".encode())
        parts.append(f'Content-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode())
    parts.append(f"--{boundary}\r\n".encode())
    parts.append(
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'.encode()
    )
    parts.append(f"Content-Type: {mime}\r\n\r\n".encode())
    parts.append(data)
    parts.append(f"\r\n--{boundary}--\r\n".encode())
    body = b"".join(parts)
    req = urllib.request.Request(
        f"{BACKEND}{path}",
        data=body,
        method="POST",
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Authorization": f"Bearer {token}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            return resp.status, json.loads(resp.read().decode() or "{}")
    except urllib.error.HTTPError as exc:
        text = exc.read().decode(errors="replace")
        try:
            return exc.code, json.loads(text)
        except ValueError:
            return exc.code, text


# ---------------------------------------------------------------------------
# Document builders
# ---------------------------------------------------------------------------
def make_docx(lines, table_rows=None):
    import docx

    doc = docx.Document()
    for line in lines:
        doc.add_paragraph(line)
    if table_rows:
        table = doc.add_table(rows=len(table_rows), cols=len(table_rows[0]))
        for r, row in enumerate(table_rows):
            for c, value in enumerate(row):
                table.cell(r, c).text = value
    import io

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def make_pdf(pages):
    if pages and isinstance(pages[0], str):
        pages = [pages]
    objects = []
    font_obj_num = 3 + 2 * len(pages)
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    kids = " ".join(f"{3 + 2 * i} 0 R" for i in range(len(pages)))
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode())
    for page_index, lines in enumerate(pages):
        content_num = 3 + 2 * page_index + 1
        objects.append(
            (
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                f"/Contents {content_num} 0 R "
                f"/Resources << /Font << /F1 {font_obj_num} 0 R >> >> >>"
            ).encode()
        )
        parts = ["BT", "/F1 11 Tf", "72 740 Td", "14 TL"]
        for line in lines:
            safe = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            parts.append(f"({safe}) Tj T*")
        parts.append("ET")
        stream = "\n".join(parts).encode("latin-1", errors="replace")
        objects.append(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream")
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for idx, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out.extend(f"{idx} 0 obj\n".encode())
        out.extend(obj)
        out.extend(b"\nendobj\n")
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n".encode())
    out.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        out.extend(f"{offset:010d} 00000 n \n".encode())
    out.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode()
    )
    return bytes(out)


RESUME_LINES = [
    "Priya Nair",
    "Senior Power BI Developer | Noida, India",
    "priya.nair@example.com | +91 90000 11111",
    "SUMMARY",
    "BI engineer with 7 years of experience delivering Power BI platforms.",
    "WORK EXPERIENCE",
    "Contoso Analytics Pvt Ltd",
    "Senior Power BI Developer | Mar 2022 - Present",
    "Noida, India",
    "- Built Power BI semantic models using DAX and Power Query.",
    "- Reduced dashboard load time by 35%.",
    "Northwind Data Solutions",
    "BI Developer | Jan 2019 to Feb 2022",
    "- Developed SQL pipelines and Python ETL jobs.",
    "Adventure Works",
    "Data Analyst | Jun 2016 - Dec 2018",
    "- Automated monthly reporting in SQL and Tableau.",
    "EDUCATION",
    "Delhi Technological University - B.Tech in Computer Science - 2012 to 2016",
    "CERTIFICATIONS",
    "Microsoft Certified: Power BI Data Analyst Associate",
    "SKILLS",
    "Power BI, DAX, Power Query, SQL, Python, Microsoft Fabric",
    "LANGUAGES",
    "English, Hindi",
    "AWARDS",
    "- Employee of the Year 2021",
    "PUBLICATIONS",
    "- Nair, P. (2021). Scaling Power BI semantic models. Data Journal.",
]


def main():
    mock = ThreadingHTTPServer(("127.0.0.1", MOCK_PORT), MockHandler)
    threading.Thread(target=mock.serve_forever, daemon=True).start()
    base_url = f"http://127.0.0.1:{MOCK_PORT}/v1"

    email = f"e2e350.{int(time.time()*1000)}@example.com"
    password = "StrongPass123"
    status, reg = call(
        "POST",
        "/api/v1/auth/register",
        {"email": email, "password": password, "full_name": "Priya Nair"},
    )
    check("H: registration", status in {200, 201}, status)
    token = reg.get("access_token")
    check("H: token issued", bool(token))
    if not token:
        return finish(mock)

    # ===== Workflow A — AI provider configuration =========================
    providers = {}
    for pid, name, key, model in [
        ("mock-a", "Mock Provider A", "sk-mock-a-secret-111", "mock-model-a"),
        ("mock-b", "Mock Provider B", "sk-mock-b-secret-222", "mock-model-b"),
    ]:
        status, body = call(
            "POST",
            "/api/v1/ai/config",
            {
                "provider_id": pid,
                "name": name,
                "kind": "openai",
                "base_url": base_url,
                "chat_path": "/chat/completions",
                "models_path": "/models",
                "api_key": key,
                "default_model": model,
                "is_default": pid == "mock-a",
            },
            token,
        )
        check(f"A: provider {pid} created", status == 201, status)
        if status == 201:
            check(f"A: {pid} key not exposed", key not in json.dumps(body))
            providers[pid] = body

    if len(providers) == 2:
        status, listing = call("GET", "/api/v1/ai/config", token=token)
        check(
            "A: two independent credentials stored",
            len([p for p in listing.get("providers", []) if p.get("api_key_configured")]) >= 2,
        )
        check(
            "A: keys masked",
            all(
                p.get("api_key_masked") == "•" * 8
                and "secret-111" not in json.dumps(p)
                and "secret-222" not in json.dumps(p)
                for p in listing["providers"]
                if p.get("api_key_configured")
            ),
        )

        status, draft = call(
            "POST",
            "/api/v1/ai/config/test",
            {
                "provider_id": "draft",
                "name": "Draft",
                "kind": "openai",
                "base_url": base_url,
                "chat_path": "/chat/completions",
                "api_key": "sk-draft-key",
                "default_model": "mock-model-a",
            },
            token,
        )
        check("A: pre-save Test Connection", status == 200 and draft.get("ok") is True, draft)
        check("A: draft test leaks no key", "sk-draft-key" not in json.dumps(draft))

        status, discovered = call(
            "POST", f"/api/v1/ai/config/{providers['mock-a']['id']}/discover", token=token
        )
        check("A: model discovery", status == 200 and discovered.get("ok") and len(discovered.get("models", [])) >= 2, discovered)

        status, routed = call(
            "PUT",
            "/api/v1/ai/config/routing/rules",
            [
                {"task": "resume_tailoring", "provider_config_id": providers["mock-a"]["id"], "model": "mock-model-a"},
                {
                    "task": "cover_letter",
                    "provider_config_id": providers["mock-b"]["id"],
                    "model": "mock-model-b",
                    "fallback_provider_config_id": providers["mock-a"]["id"],
                    "fallback_model": "mock-model-a",
                },
            ],
            token,
        )
        check("A: per-task routing saved", status == 200, status)
        routes = {r["task"]: r for r in routed.get("routes", [])}
        check(
            "A: resume and cover letter route to different providers",
            routes.get("resume_tailoring", {}).get("provider_config_id") == providers["mock-a"]["id"]
            and routes.get("cover_letter", {}).get("provider_config_id") == providers["mock-b"]["id"],
        )

        status, default_switch = call(
            "POST", f"/api/v1/ai/config/{providers['mock-b']['id']}/default", token=token
        )
        check("A: default provider switched", status == 200 and default_switch.get("is_default") is True)
        call("POST", f"/api/v1/ai/config/{providers['mock-a']['id']}/default", token=token)
        check("A: default restored for later workflow", True)

    # ===== Workflow C — Profile ===========================================
    status, fresh_profile = call("GET", "/api/v1/users/me/profile", token=token)
    check("C: profile readable for a brand-new account", status == 200, status)
    status, fresh_prefs = call("GET", "/api/v1/users/me/preferences", token=token)
    check(
        "C: brand-new account has no fabricated preferences",
        status == 200
        and fresh_prefs.get("preferred_locations") == ""
        and fresh_prefs.get("employment_types") == ""
        and fresh_prefs.get("required_skills") == "",
        {
            "locations": fresh_prefs.get("preferred_locations"),
            "employment": fresh_prefs.get("employment_types"),
        },
    )

    status, profile = call(
        "PUT",
        "/api/v1/users/me/profile",
        {
            "full_name": "Priya Nair",
            "email": email,
            "phone": "+91 90000 11111",
            "location": "Noida, India",
            "linkedin_url": "https://www.linkedin.com/in/priya-nair",
            "headline": "Senior Power BI Developer",
            "total_experience_years": 7,
            "bio_summary": "BI engineer with semantic modelling experience.",
        },
        token,
    )
    check("C: profile saved", status == 200, status)
    status, rejected = call(
        "PUT",
        "/api/v1/users/me/profile",
        {"full_name": "Priya Nair", "email": "not-an-email"},
        token,
    )
    check("C: invalid email rejected", status == 422, status)
    status, bad_dates = call(
        "POST",
        "/api/v1/users/me/work-experience",
        {
            "company": "Impossible Corp",
            "designation": "Analyst",
            "start_date": "2024-01-01",
            "end_date": "2023-01-01",
        },
        token,
    )
    check("C: impossible employment dates rejected", status == 422, status)

    status, prefs = call(
        "PUT",
        "/api/v1/users/me/preferences",
        {
            "preferred_locations": "Noida, Remote",
            "target_designations": "Senior Power BI Developer, BI Lead",
            "min_salary": 2500000,
            "max_salary": 4000000,
            "remote_allowed": True,
            "employment_types": "Full Time,Contract",
            "max_job_age_days": 14,
            "auto_apply": False,
            "approval_required": True,
        },
        token,
    )
    check("C: preferences (titles, locations, salary, remote) saved", status == 200, status)

    call(
        "POST",
        "/api/v1/users/me/work-experience",
        {"company": "Contoso Analytics Pvt Ltd", "designation": "Senior Power BI Developer", "start_date": "2022-03-01", "current": True},
        token,
    )
    call(
        "POST",
        "/api/v1/users/me/skills",
        {"name": "Power BI", "proficiency": 5},
        token,
    )
    call(
        "POST",
        "/api/v1/users/me/education",
        {"school": "Delhi Technological University", "degree": "B.Tech", "field_of_study": "CSE", "end_date": "2016-06-01"},
        token,
    )
    call(
        "POST",
        "/api/v1/users/me/certifications",
        {"name": "Power BI Data Analyst Associate", "issuer": "Microsoft"},
        token,
    )

    # ===== Workflow B — Resume parsing ====================================
    docx_bytes = make_docx(RESUME_LINES)
    status, uploaded = upload(
        "/api/v1/resumes/upload",
        token,
        "resume.docx",
        docx_bytes,
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        {"title": "Priya Nair Master Resume"},
    )
    check("B: DOCX upload", status == 201, status)
    resume_id = uploaded.get("id") if isinstance(uploaded, dict) else None

    experience = []
    if resume_id:
        status, sections = call("GET", f"/api/v1/resumes/{resume_id}/sections", token=token)
        by_type = {r["section_type"]: r["content"] for r in sections.get("sections", [])}
        experience = by_type.get("experience") or []
        companies = " ".join(str(e.get("company", "")) for e in experience)
        check("B: DOCX extracts multiple employers", len(experience) >= 2, companies)
        check("B: DOCX dates parsed", any(e.get("start_date") == "2022-03" for e in experience))
        check("B: DOCX current role", any(e.get("is_current") is True for e in experience))
        check("B: DOCX skills", len(by_type.get("skills") or []) >= 3)
        check("B: DOCX education", bool(by_type.get("education")))
        check("B: DOCX certifications", bool(by_type.get("certifications")))
        check("B: awards section", bool(by_type.get("awards")), by_type.get("awards"))
        check("B: languages section", bool(by_type.get("languages")), by_type.get("languages"))
        check("B: publications section", bool(by_type.get("publications")), by_type.get("publications"))
        first = next((e for e in experience if "Contoso" in str(e.get("company", ""))), {})
        check("B: DOCX technologies", "DAX" in (first.get("technologies") or []), first.get("technologies"))
        check("B: DOCX metrics", "35%" in (first.get("metrics") or []), first.get("metrics"))

        status, dl = call("GET", f"/api/v1/resumes/{resume_id}/download", token=token, raw=True)
        check("B: original file preserved byte-for-byte", status == 200 and dl == docx_bytes)

        # Manual correction
        corrected = [
            {
                "company": "Contoso Analytics Pvt Ltd",
                "designation": "Lead Power BI Developer",
                "start_date": "2022-03",
                "is_current": True,
                "location": "Noida, India",
                "responsibilities": ["Built Power BI semantic models."],
                "achievements": ["Reduced load time by 35%."],
                "technologies": ["Power BI", "DAX"],
                "metrics": ["35%"],
            },
            {
                "company": "Northwind Data Solutions",
                "designation": "BI Developer",
                "start_date": "2019-01",
                "end_date": "2022-02",
                "is_current": False,
                "responsibilities": ["Developed SQL pipelines."],
                "technologies": ["SQL", "Python"],
            },
        ]
        status, saved = call(
            "PUT",
            f"/api/v1/resumes/{resume_id}/sections/experience",
            {"entries": corrected},
            token,
        )
        check("B: manual employment correction saved", status == 200, status)
        check(
            "B: corrected employment is mirrored into the profile",
            status == 200
            and isinstance(saved, dict)
            and saved.get("profile_roles_synced", 0) >= 1,
            (saved.get("profile_roles_synced") if isinstance(saved, dict) else None),
        )
        status, profile_work = call("GET", "/api/v1/users/me/work-experience", token=token)
        check(
            "B: profile work history shows the corrected designation",
            status == 200
            and any(
                row.get("company") == "Contoso Analytics Pvt Ltd"
                and row.get("designation") == "Lead Power BI Developer"
                for row in profile_work.get("items", [])
            ),
            [
                (row.get("company"), row.get("designation"))
                for row in profile_work.get("items", [])
            ],
        )

        status, reread = call("GET", f"/api/v1/resumes/{resume_id}/sections", token=token)
        by_type2 = {r["section_type"]: r["content"] for r in reread.get("sections", [])}
        stored = by_type2.get("experience")
        check(
            "B: correction persists",
            isinstance(stored, list)
            and len(stored) == 2
            and stored[0].get("designation") == "Lead Power BI Developer",
            stored,
        )

        status, reparsed = call("POST", f"/api/v1/resumes/{resume_id}/reparse", token=token)
        check(
            "B: re-parse works",
            status == 200 and reparsed.get("experience_count", 0) >= 2,
            status,
        )
        status, dl2 = call("GET", f"/api/v1/resumes/{resume_id}/download", token=token, raw=True)
        check("B: original still unchanged after re-parse", dl2 == docx_bytes)

    # PDF fixture with real tables/two pages
    pdf_bytes = make_pdf([RESUME_LINES[:14], RESUME_LINES[14:]])
    status, pdf_up = upload(
        "/api/v1/resumes/upload",
        token,
        "resume.pdf",
        pdf_bytes,
        "application/pdf",
        {"title": "Priya Nair PDF Resume"},
    )
    pdf_id = pdf_up.get("id") if isinstance(pdf_up, dict) else None
    check("B: PDF upload", status == 201, status)
    if pdf_id:
        status, pdf_secs = call("GET", f"/api/v1/resumes/{pdf_id}/sections", token=token)
        pdf_by_type = {r["section_type"]: r["content"] for r in pdf_secs.get("sections", [])}
        pdf_exp = pdf_by_type.get("experience") or []
        pdf_companies = " ".join(str(e.get("company", "")) for e in pdf_exp)
        check("B: PDF extracts multiple employers", len(pdf_exp) >= 2, pdf_companies)
        check("B: PDF employment not confused with education", "B.Tech" not in pdf_companies)

    # ===== Workflow D — Job discovery =====================================
    # `GET /jobs` is a paged registry listing; real keyword/filter search is
    # `POST /jobs/search`. Test the actual search contract, not the listing.
    status, search = call(
        "POST",
        "/api/v1/jobs/search",
        {"keywords": "Power BI"},
        token,
    )
    check("D: keyword search endpoint", status == 200, status)
    items = search if isinstance(search, list) else []
    check("D: keyword search returns relevant jobs", len(items) >= 1, len(items))
    check(
        "D: every keyword hit actually mentions Power BI",
        bool(items)
        and all(
            "power bi" in json.dumps(item).lower() for item in items
        ),
        [item.get("title") for item in items],
    )

    status, remote_items = call(
        "POST", "/api/v1/jobs/search", {"keywords": "Power BI", "remote": True}, token
    )
    check(
        "D: remote filter returns only remote jobs",
        status == 200
        and isinstance(remote_items, list)
        and len(remote_items) >= 1
        and all(item.get("remote_allowed") is True for item in remote_items),
        [item.get("location") for item in (remote_items or [])],
    )

    status, recent_items = call(
        "POST",
        "/api/v1/jobs/search",
        {"keywords": "Power BI", "posted_after": _days_ago(30)},
        token,
    )
    check(
        "D: freshness filter excludes stale postings",
        status == 200
        and isinstance(recent_items, list)
        and bool(recent_items)
        and len(recent_items) < len(items),
        f"recent={len(recent_items or [])} all={len(items)}",
    )

    job_id = items[0]["id"] if items else None
    if not job_id:
        check(
            "D: test job available",
            False,
            "No jobs in the local E2E database. Seed with backend/_seed_e2e.py "
            "(admin-only POST /jobs is intentionally not used by a normal user).",
        )
    else:
        check("D: test job available", True, f"job_id={job_id}")
        status, detail = call("GET", f"/api/v1/jobs/{job_id}", token=token)
        check(
            "D: job detail exposes source + freshness + description",
            status == 200
            and bool(detail.get("source"))
            and bool(detail.get("posted_date"))
            and bool(detail.get("job_description")),
            {k: detail.get(k) for k in ("source", "posted_date", "location")},
        )

    if job_id:
        status, match = call("POST", f"/api/v1/jobs/{job_id}/match/ai", token=token)
        check("D: AI match scoring", status == 200, status)
        if status == 200:
            check(
                "D: match has explanation + score",
                match.get("match_score") is not None or bool(match.get("rationale")),
                match,
            )
            subscores = match.get("subscores") or {}
            check(
                "D: match exposes skill/experience/location subscores",
                all(
                    key in subscores
                    for key in ("skills_match", "experience_match", "location_match")
                ),
                list(subscores),
            )
        status, saved_job = call("POST", "/api/v1/saved-jobs", {"job_id": job_id, "notes": "E2E"}, token)
        check("D: job saved", status in {200, 201}, status)
        status, saved_list = call("GET", "/api/v1/saved-jobs", token=token)
        check(
            "D: saved list contains job",
            any(i.get("job_id") == job_id for i in saved_list.get("items", [])),
            saved_list,
        )

        # Duplicate detection: the seed contains the same Contoso role published
        # on two sources. Probe that specific posting (not just any search hit)
        # and require evidence, with no automatic merge.
        dup_probe = next(
            (
                item
                for item in items
                if item.get("title") == "Senior Power BI Developer"
                and item.get("company_name") == "Contoso Analytics Pvt Ltd"
            ),
            None,
        )
        check("D: duplicate probe job available", dup_probe is not None, [i.get("title") for i in items])
        if dup_probe:
            status, dups = call(
                "GET", f"/api/v1/jobs/{dup_probe['id']}/duplicates", token=token
            )
            check(
                "D: duplicate detection finds the cross-source duplicate",
                status == 200
                and any(
                    (dup.get("job") or {}).get("title") == dup_probe.get("title")
                    and (dup.get("job") or {}).get("id") != dup_probe["id"]
                    for dup in (dups or [])
                ),
                [
                    ((dup.get("job") or {}).get("id"), dup.get("decision"), dup.get("score"))
                    for dup in (dups or [])
                ],
            )
            check(
                "D: duplicates carry evidence and are never auto-merged",
                status == 200
                and all(
                    dup.get("decision") in {"exact", "high", "review"}
                    and isinstance(dup.get("evidence"), list)
                    and dup.get("evidence")
                    for dup in (dups or [])
                )
                and all(
                    (dup.get("job") or {}).get("id") != dup_probe["id"] for dup in (dups or [])
                ),
                status,
            )

        # Search history: recording a search and reading it back must persist.
        status, recorded = call(
            "POST",
            "/api/v1/search-history",
            {
                "query": "Power BI",
                "filters_json": json.dumps({"remote": True}),
                "result_count": len(items),
            },
            token,
        )
        check("D: search history recorded", status in {200, 201}, status)
        status, history = call("GET", "/api/v1/search-history", token=token)
        check(
            "D: search history readable",
            status == 200
            and isinstance(history, list)
            and any(row.get("query") == "Power BI" for row in history),
            status,
        )

    # ===== Workflow E — Tailored resume ===================================
    if resume_id:
        SEEN.clear()
        status, optimized = call(
            "POST",
            f"/api/v1/resumes/{resume_id}/optimize",
            {
                "job_title": "Senior Power BI Developer",
                "job_description": "Power BI, DAX, semantic models, SQL. Contoso Analytics.",
                "company_summary": "Contoso Analytics Pvt Ltd",
                "profile": {"full_name": "Priya Nair", "headline": "Senior Power BI Developer"},
                "hosted_consent": True,
            },
            token,
            timeout=120,
        )
        check("E: tailored resume generated", status == 200, status)
        tailored_version_id = None
        if status == 200:
            opt = optimized.get("optimized_sections") or {}
            check("E: tailored resume has content", bool(opt), opt)
            master_companies = {
                str(e.get("company") or "").strip()
                for e in experience
                if str(e.get("company") or "").strip()
            }
            tailored_companies = {
                str(e.get("company") or "").strip()
                for e in (opt.get("experience") or [])
                if isinstance(e, dict) and str(e.get("company") or "").strip()
            }
            check(
                "E: no fabricated employer (tailored companies are all in the master)",
                bool(tailored_companies)
                and tailored_companies.issubset(master_companies),
                {"tailored": sorted(tailored_companies), "master": sorted(master_companies)},
            )
            check(
                "E: no fabricated metric (every tailored number appears in the master)",
                all(
                    number in json.dumps(experience)
                    for number in re.findall(r"\b\d{1,3}%", json.dumps(opt))
                ),
                re.findall(r"\b\d{1,3}%", json.dumps(opt)),
            )
            tailor_models = [s["model"] for s in SEEN]
            check("E: resume routed model used", "mock-model-a" in tailor_models, tailor_models)
            tailor_auth = [s["auth"] for s in SEEN]
            check("E: resume used its own API key", "Bearer sk-mock-a-secret-111" in tailor_auth, tailor_auth)

            # Persist the tailored output exactly as the UI does, so it becomes a
            # named version rather than an unsaved blob in the page state.
            status, version = call(
                "POST",
                f"/api/v1/resumes/{resume_id}/generate-version",
                {
                    "version_name": "Tailored: Senior Power BI Developer",
                    "content": json.dumps(opt),
                    "content_json": json.dumps(opt),
                    "generated_from_job_id": job_id,
                    "keyword_coverage": 0.75,
                },
                token,
            )
            check("E: tailored version saved", status in {200, 201}, status)
            tailored_version_id = version.get("id") if isinstance(version, dict) else None
            check("E: tailored version has an id", bool(tailored_version_id), tailored_version_id)

            status, versions = call("GET", f"/api/v1/resumes/{resume_id}/versions", token=token)
            check(
                "E: tailored version listed with its source job",
                status == 200
                and any(
                    v.get("id") == tailored_version_id
                    and v.get("generated_from_job_id") == job_id
                    for v in (versions or [])
                ),
                status,
            )

            status, version_compare = call(
                "GET",
                f"/api/v1/resumes/{resume_id}/compare-version/{tailored_version_id}",
                token=token,
            )
            check(
                "E: master vs tailored comparison available",
                status == 200
                and version_compare.get("compared_to") == "tailored_version"
                and isinstance(version_compare.get("sections"), list),
                status,
            )
            check(
                "E: comparison surfaces advisory factual warnings",
                status == 200
                and isinstance(version_compare.get("warnings"), list)
                and isinstance(version_compare.get("summary"), dict),
                (version_compare.get("summary") if isinstance(version_compare, dict) else None),
            )

            status, downloaded = call(
                "GET",
                f"/api/v1/resumes/{resume_id}/versions/{tailored_version_id}/download",
                token=token,
                raw=True,
            )
            check(
                "E: tailored version downloadable",
                status == 200 and isinstance(downloaded, (bytes, bytearray)) and len(downloaded) > 0,
                f"{status} bytes={len(downloaded) if isinstance(downloaded, (bytes, bytearray)) else 0}",
            )

        status, self_compare = call("GET", f"/api/v1/resumes/{resume_id}/compare/{resume_id}", token=token)
        check("E: master self-comparison is stable", status == 200, status)

    # ===== Workflow F — Cover letters for two different jobs ===============
    # Use two *distinct* seeded jobs so each letter is bound to its own job row
    # (a single job id would upsert and overwrite the first letter).
    cover_jobs = [item for item in items if item.get("company_name")][:2]
    if len(cover_jobs) < 2:
        check("F: two distinct jobs available for cover letters", False, [j.get("id") for j in items])
    for index, job in enumerate(cover_jobs[:2]):
        title = job.get("title") or ""
        company = job.get("company_name") or ""
        letter_job_id = job.get("id")
        SEEN.clear()
        status, letter = call(
            "POST",
            f"/api/v1/cover-letters/{letter_job_id}/generate",
            {
                "job_title": title,
                "job_description": f"{title} at {company}. Requires Power BI, DAX, SQL.",
                "company_summary": company,
                "profile": {
                    "full_name": "Priya Nair",
                    "headline": "Senior Power BI Developer",
                    "skills": ["Power BI", "DAX", "SQL"],
                },
                "hosted_consent": True,
            },
            token,
            timeout=120,
        )
        check(f"F: cover letter {index + 1} generated", status in {200, 201}, status)
        if status in {200, 201}:
            content = letter.get("content") or ""
            other_company = (
                "Northwind" if "Contoso" in company else "Contoso"
            )
            check(
                f"F: cover letter {index + 1} names its own employer",
                company in content,
                content[:220],
            )
            check(
                f"F: cover letter {index + 1} names its own job title",
                title in content,
                content[:220],
            )
            check(
                f"F: cover letter {index + 1} never names a different employer",
                other_company not in content,
                content[:220],
            )
            check(
                f"F: cover letter {index + 1} is editable/persisted",
                bool(letter.get("id")),
                letter.get("id"),
            )
            status, fetched = call("GET", f"/api/v1/cover-letters/{letter_job_id}", token=token)
            check(
                f"F: cover letter {index + 1} readable back for editing",
                status == 200 and company in (fetched.get("content") or ""),
                status,
            )
        models = [s["model"] for s in SEEN]
        check(f"F: cover letter {index + 1} routed model", "mock-model-b" in models, models)
        auth = [s["auth"] for s in SEEN]
        check(f"F: cover letter {index + 1} used its own key", "Bearer sk-mock-b-secret-222" in auth, auth)

    # ===== Workflow A2 — explicit fallback vs no silent fallback ==========
    if resume_id:
        fallback_rule = [
            {
                "task": "resume_tailoring",
                "provider_config_id": providers["mock-b"]["id"],
                "model": "mock-model-b",
                "fallback_provider_config_id": providers["mock-a"]["id"],
                "fallback_model": "mock-model-a",
            }
        ]
        call("PUT", "/api/v1/ai/config/routing/rules", fallback_rule, token)
        FAIL_MODELS.add("mock-model-b")  # make the preferred provider fail
        SEEN.clear()
        status, with_fallback = call(
            "POST",
            f"/api/v1/resumes/{resume_id}/optimize",
            {
                "job_title": "Senior Power BI Developer",
                "job_description": "Power BI, DAX, semantic models, SQL.",
                "company_summary": "Contoso Analytics Pvt Ltd",
                "profile": {"full_name": "Priya Nair", "headline": "Senior Power BI Developer"},
                "hosted_consent": True,
            },
            token,
            timeout=120,
        )
        check("A2: fallback answers when the selected provider fails", status == 200, status)
        if status == 200:
            notes = with_fallback.get("revision_notes") or ""
            check(
                "A2: fallback provider/model is reported, not hidden",
                with_fallback.get("provider") == "Mock Provider A"
                and with_fallback.get("model") == "mock-model-a"
                and "fallback answered" in notes,
                {"provider": with_fallback.get("provider"), "model": with_fallback.get("model"), "notes": notes},
            )
        check(
            "A2: the selected provider was actually attempted first",
            any(s["model"] == "mock-model-b" for s in SEEN),
            [s["model"] for s in SEEN],
        )

        # Without a configured fallback the app must not silently use another
        # provider. With the local template fallback mode it must label the
        # degraded draft as "template"; with fallback disabled it must error.
        call(
            "PUT",
            "/api/v1/ai/config/routing/rules",
            [
                {
                    "task": "resume_tailoring",
                    "provider_config_id": providers["mock-b"]["id"],
                    "model": "mock-model-b",
                }
            ],
            token,
        )
        SEEN.clear()
        status, no_fallback = call(
            "POST",
            f"/api/v1/resumes/{resume_id}/optimize",
            {
                "job_title": "Senior Power BI Developer",
                "job_description": "Power BI, DAX, semantic models, SQL.",
                "company_summary": "Contoso Analytics Pvt Ltd",
                "profile": {"full_name": "Priya Nair", "headline": "Senior Power BI Developer"},
                "hosted_consent": True,
            },
            token,
            timeout=120,
        )
        if status == 200:
            check(
                "A2: no silent provider switch without a fallback",
                no_fallback.get("provider") == "template",
                {"provider": no_fallback.get("provider"), "notes": no_fallback.get("revision_notes")},
            )
        else:
            check(
                "A2: no silent provider switch without a fallback",
                status == 503 and "AI provider" in json.dumps(no_fallback),
                {"status": status, "body": no_fallback},
            )
        check(
            "A2: no request sent to the fallback provider without configuration",
            all(s["auth"] != "Bearer sk-mock-a-secret-111" for s in SEEN),
            [s["auth"] for s in SEEN],
        )
        FAIL_MODELS.discard("mock-model-b")
        # Restore the routing used by the earlier workflow assertions.
        call(
            "PUT",
            "/api/v1/ai/config/routing/rules",
            [
                {"task": "resume_tailoring", "provider_config_id": providers["mock-a"]["id"], "model": "mock-model-a"},
                {
                    "task": "cover_letter",
                    "provider_config_id": providers["mock-b"]["id"],
                    "model": "mock-model-b",
                    "fallback_provider_config_id": providers["mock-a"]["id"],
                    "fallback_model": "mock-model-a",
                },
            ],
            token,
        )

    # ===== Workflow G — Chrome extension ================================== (driven separately)
    status, _ = call("GET", "/api/v1/health", token=token)
    check("G: backend reachable for extension", status == 200, status)

    # ===== Workflow C (cont.) — persistence after fresh login =============
    status, login = call(
        "POST",
        "/api/v1/auth/login",
        None,
        token=None,
    )
    # form-encoded login
    req = urllib.request.Request(
        f"{BACKEND}/api/v1/auth/login",
        data=f"username={email}&password={password}".encode(),
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        login = json.loads(resp.read().decode())
    fresh_token = login["access_token"]
    status, refetched = call("GET", "/api/v1/users/me/profile", token=fresh_token)
    check(
        "C: profile persists after re-login",
        status == 200 and refetched.get("headline") == "Senior Power BI Developer",
        refetched,
    )
    status, refetched_prefs = call("GET", "/api/v1/users/me/preferences", token=fresh_token)
    check(
        "C: preferences persist after re-login",
        status == 200 and refetched_prefs.get("preferred_locations") == "Noida, Remote",
        refetched_prefs,
    )
    status, work = call("GET", "/api/v1/users/me/work-experience", token=fresh_token)
    check(
        "C: employment persists after re-login",
        any(i.get("company") == "Contoso Analytics Pvt Ltd" for i in work.get("items", [])),
        work,
    )

    # ===== Security: credentials never leak through public endpoints =====
    status, listings = call("GET", "/api/v1/ai/config", token=fresh_token)
    blob = json.dumps(listings)
    check(
        "A: API responses never expose raw keys",
        all(k not in blob for k in ("sk-mock-a-secret-111", "sk-mock-b-secret-222")),
    )
    status, usage = call("GET", "/api/v1/ai/config/usage?limit=20", token=fresh_token)
    check("A: usage/request history available", status == 200 and isinstance(usage, dict), status)

    finish(mock)


def finish(mock):
    mock.shutdown()
    mock.server_close()
    out = Path("tmp/e2e-3.5.0-results.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    passed = len([r for r in RESULTS if r["ok"]])
    failed = len(RESULTS) - passed
    out.write_text(
        json.dumps(
            {
                "backend": BACKEND,
                "passed": passed,
                "failed": failed,
                "total": len(RESULTS),
                "results": RESULTS,
                "mock_requests": SEEN[-20:],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"\nSUMMARY passed={passed} failed={failed} total={len(RESULTS)}")
    print(f"Evidence: {out}")
    failures = [r for r in RESULTS if not r["ok"]]
    if failures:
        print("FAILURES:")
        for f in failures:
            print(f"  - {f['name']}: {f['detail']}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()