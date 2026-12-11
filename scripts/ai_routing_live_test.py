"""Verify per-task routing actually uses the selected provider/model.

Starts a local OpenAI-compatible mock provider that records the model each
request asked for, registers it as two separate provider configs with different
keys, routes resume_tailoring and cover_letter to different models, then calls
the real endpoints and checks the mock server saw exactly those models.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.request
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BACKEND = "http://127.0.0.1:8010"
MOCK_PORT = 8096
SEEN: list[dict] = []


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # silence
        return

    def do_GET(self):
        if self.path.startswith("/v1/models"):
            body = json.dumps({"data": [{"id": "mock-model-a"}, {"id": "mock-model-b"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            payload = json.loads(raw)
        except ValueError:
            payload = {}
        SEEN.append({
            "path": self.path,
            "model": payload.get("model"),
            "auth": self.headers.get("Authorization"),
            "ts": time.time(),
        })
        content = json.dumps({
            "id": "mock",
            "model": payload.get("model"),
            "choices": [{"index": 0, "message": {"role": "assistant", "content": json.dumps({
                "optimized_sections": {"summary": "Mock tailored summary for the role."},
                "revision_notes": "Mock revision notes.",
            }) if "resume" in self.path else "Dear Hiring Team, this is a mock cover letter body with enough characters to be usable by the client code path."}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20},
        }).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)


def call(method, path, body=None, token=None, timeout=90):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"{BACKEND}{path}", data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode() or "{}")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode()


def main() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", MOCK_PORT), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    results = []

    def check(name, ok, detail=""):
        results.append((name, ok, str(detail)[:400]))
        print(f"[{'PASS' if ok else 'FAIL'}] {name} :: {str(detail)[:250]}")

    email = f"route.{int(time.time()*1000)}@example.com"
    _, reg = call("POST", "/api/v1/auth/register", {"email": email, "password": "StrongPass123", "full_name": "Route User"})
    token = reg["access_token"]
    H = {"Content-Type": "application/json"}

    _, ds = call("POST", "/api/v1/ai/config", {
        "provider_id": "mocka", "name": "Mock A", "kind": "openai",
        "base_url": f"http://127.0.0.1:{MOCK_PORT}/v1", "api_key": "key-for-mock-a",
        "default_model": "mock-model-a",
    }, token)
    _, other = call("POST", "/api/v1/ai/config", {
        "provider_id": "mockb", "name": "Mock B", "kind": "openai",
        "base_url": f"http://127.0.0.1:{MOCK_PORT}/v1", "api_key": "key-for-mock-b",
        "default_model": "mock-model-b",
    }, token)
    check("two_mock_providers", ds.get("id") and other.get("id"), f'{ds.get("id")}/{other.get("id")}')

    status, rules = call("PUT", "/api/v1/ai/config/routing/rules", [
        {"task": "resume_tailoring", "provider_config_id": ds["id"], "model": "mock-model-a"},
        {"task": "cover_letter", "provider_config_id": other["id"], "model": "mock-model-b"},
    ], token)
    check("routing_saved", status == 200, status)

    # Profile + resume for the tailoring call
    call("PUT", "/api/v1/users/me/profile", {"full_name": "Route User", "headline": "Senior BI", "location": "Noida"}, token)
    status, up = call("POST", "/api/v1/resumes/upload", {"file": "x"}, token) if False else (0, {})
    # Upload requires multipart; use the JSON create + sections path instead.
    status, resume = call("POST", "/api/v1/resumes", {"title": "Master", "file_path": "resumes/1/x.txt", "file_type": "txt"}, token)
    check("resume_record", status == 201, status)

    SEEN.clear()
    status, opt = call("POST", f'/api/v1/resumes/{resume["id"]}/optimize', {
        "job_title": "Senior Power BI Developer",
        "job_description": "Power BI, DAX and SQL required.",
        "master_sections": {"summary": "BI engineer", "skills": ["Power BI", "SQL"]},
        "profile": {"full_name": "Route User", "headline": "Senior BI"},
        "hosted_consent": True,
    }, token, timeout=120)
    tailoring_calls = [s for s in SEEN]
    check("tailoring_used_route_model", status == 200 and any(s["model"] == "mock-model-a" for s in tailoring_calls),
          f'status={status} models={[s["model"] for s in tailoring_calls]}')
    check("tailoring_used_route_key", any(s["auth"] == "Bearer key-for-mock-a" for s in tailoring_calls),
          f'auth={[s["auth"] for s in tailoring_calls]}')

    SEEN.clear()
    status, job = call("POST", "/api/v1/jobs", {
        "source": "route_test", "title": "Senior Power BI Developer",
        "url": f"https://example.com/route/{int(time.time())}", "company_name": "RouteCo",
        "location": "Noida", "job_description": "Power BI DAX SQL", "job_status": "active",
    }, token)
    job_id = job.get("id") if isinstance(job, dict) else None
    if not job_id:
        # non-admin users cannot create jobs; pick an existing one
        status, listing = call("GET", "/api/v1/jobs?page=1&page_size=1", token=token)
        job_id = listing["items"][0]["id"]
    status, letter = call("POST", f"/api/v1/cover-letters/{job_id}/generate", {
        "job_title": "Senior Power BI Developer",
        "job_description": "Power BI DAX SQL",
        "company_summary": "RouteCo",
        "profile": {"full_name": "Route User", "headline": "Senior BI", "skills": ["Power BI"]},
        "hosted_consent": True,
    }, token, timeout=120)
    letter_calls = [s for s in SEEN]
    check("cover_letter_used_route_model", status == 200 and any(s["model"] == "mock-model-b" for s in letter_calls),
          f'status={status} models={[s["model"] for s in letter_calls]}')
    check("cover_letter_used_route_key", any(s["auth"] == "Bearer key-for-mock-b" for s in letter_calls),
          f'auth={[s["auth"] for s in letter_calls]}')
    check("routes_differ", any(s["model"] == "mock-model-a" for s in tailoring_calls) and any(s["model"] == "mock-model-b" for s in letter_calls),
          "resume=model-a cover=model-b")

    server.shutdown()
    failed = [r for r in results if not r[1]]
    print(f"\nSUMMARY passed={len(results)-len(failed)} failed={len(failed)} total={len(results)}")
    with open("tmp/ai-routing-live.json", "w", encoding="utf-8") as fh:
        json.dump({"results": [{"name": n, "ok": ok, "detail": d} for n, ok, d in results], "seen": SEEN}, fh, indent=2)


if __name__ == "__main__":
    main()
