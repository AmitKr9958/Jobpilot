"""Protocol-level tests for the dependency-free MCP server.

Spawns ``mcp/jobpilot_mcp.py`` the way a real client does — a subprocess speaking
newline-delimited JSON-RPC on stdio — and asserts handshake, discovery and tool
execution. ``parse_links`` is computed locally, so this needs no server, token or
network.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SERVER = REPO / "mcp" / "jobpilot_mcp.py"


class McpClient:
    def __init__(self) -> None:
        self.proc = subprocess.Popen(
            [sys.executable, str(SERVER)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=str(REPO),
        )
        self._id = 0

    def send(self, method: str, params: dict | None = None, *, expect: bool = True):
        self._id += 1
        message = {"jsonrpc": "2.0", "id": self._id, "method": method}
        if params is not None:
            message["params"] = params
        assert self.proc.stdin is not None and self.proc.stdout is not None
        self.proc.stdin.write(json.dumps(message) + "\n")
        self.proc.stdin.flush()
        if not expect:
            return None
        line = self.proc.stdout.readline()
        assert line.strip(), "server produced no response"
        return json.loads(line)

    def notify(self, method: str, params: dict | None = None) -> None:
        assert self.proc.stdin is not None
        message = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            message["params"] = params
        self.proc.stdin.write(json.dumps(message) + "\n")
        self.proc.stdin.flush()

    def close(self) -> None:
        assert self.proc.stdin is not None
        self.proc.stdin.close()
        try:
            self.proc.wait(timeout=15)
        finally:
            if self.proc.stderr is not None:
                self.proc.stderr.close()


def _start() -> McpClient:
    return McpClient()


def test_initialize_handshake_and_tool_discovery():
    client = _start()
    try:
        init = client.send("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}})
        assert init["jsonrpc"] == "2.0"
        assert init["result"]["serverInfo"]["name"] == "jobpilot-pro"
        assert init["result"]["capabilities"]["tools"] == {"listChanged": False}

        client.notify("notifications/initialized")
        tools = client.send("tools/list")["result"]["tools"]
        names = {t["name"] for t in tools}
        assert {
            "parse_links", "queue_links", "list_queue", "queue_counts", "open_next", "preview_item",
            "search_jobs", "recommended_jobs", "match_score", "save_job", "get_profile",
            "dashboard", "parse_resume_file", "parse_resume_text", "tailor_resume",
            "get_job_details", "get_saved_jobs", "get_application_status",
            "get_application_history", "get_skills_gap", "generate_screening_answer",
            "generate_cover_letter", "create_profile_from_resume", "get_system_health",
        } <= names
        for tool in tools:
            assert tool["inputSchema"]["type"] == "object"
    finally:
        client.close()


def test_parse_links_runs_offline_and_dedupes():
    client = _start()
    try:
        client.send("initialize")
        result = client.send(
            "tools/call",
            {
                "name": "parse_links",
                "arguments": {
                    "text": (
                        "https://boards.greenhouse.io/acme/jobs/1?utm_source=x\n"
                        "https://boards.greenhouse.io/acme/jobs/1\n"
                        "https://acme.wd1.myworkdayjobs.com/en-US/job/R9"
                    )
                },
            },
        )["result"]
        assert result.get("isError") is not True
        payload = json.loads(result["content"][0]["text"])
        assert payload["total"] == 2
        assert payload["by_portal"] == {"greenhouse": 1, "workday": 1}
    finally:
        client.close()


def test_unknown_tool_is_a_protocol_error():
    client = _start()
    try:
        client.send("initialize")
        err = client.send("tools/call", {"name": "does_not_exist", "arguments": {}})
        assert err["error"]["code"] == -32602
    finally:
        client.close()


def test_network_tool_failure_is_reported_not_crashing():
    client = _start()
    try:
        client.send("initialize")
        result = client.send("tools/call", {"name": "queue_counts", "arguments": {}})["result"]
        assert result["isError"] is True
        assert "cannot reach" in result["content"][0]["text"] or "HTTP" in result["content"][0]["text"]
    finally:
        client.close()


def test_missing_resume_file_errors_without_network():
    client = _start()
    try:
        client.send("initialize")
        result = client.send(
            "tools/call",
            {"name": "parse_resume_file", "arguments": {"path": "C:/nope/does-not-exist.pdf"}},
        )["result"]
        assert result["isError"] is True
        assert "file not found" in result["content"][0]["text"]
    finally:
        client.close()


def test_short_resume_text_is_rejected_without_network():
    client = _start()
    try:
        client.send("initialize")
        result = client.send(
            "tools/call",
            {"name": "parse_resume_text", "arguments": {"text": "Amit Kumar"}},
        )["result"]
        assert result["isError"] is True
        assert "too short" in result["content"][0]["text"]
    finally:
        client.close()


def test_ping_and_unknown_method():
    client = _start()
    try:
        client.send("initialize")
        assert client.send("ping")["result"] == {}
        err = client.send("bogus/method")
        assert err["error"]["code"] == -32601
    finally:
        client.close()


# --------------------------------------------------------------------------- request shapes

def _load_server_module():
    import importlib.util

    spec = importlib.util.spec_from_file_location("jpp_mcp", SERVER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_search_jobs_sends_only_provided_filters():
    module = _load_server_module()
    calls = []
    module.http_json = lambda method, path, payload=None: calls.append((method, path, payload)) or []

    module._tool_search_jobs({"query": "power bi", "location": "Noida", "limit": 5})
    assert calls[0][0] == "POST"
    assert calls[0][1] == "/api/v1/jobs/search"
    assert calls[0][2] == {"keywords": "power bi", "location": "Noida"}


def test_save_job_posts_the_documented_payload():
    module = _load_server_module()
    calls = []
    module.http_json = lambda method, path, payload=None: calls.append((method, path, payload)) or {"id": 1}

    module._tool_save_job({"job_id": 42, "notes": "referral"})
    assert calls[0] == ("POST", "/api/v1/saved-jobs", {"job_id": 42, "notes": "referral"})


def test_tailor_resume_composes_sections_and_job_description():
    module = _load_server_module()
    calls = []

    def fake(method, path, payload=None):
        calls.append((method, path, payload))
        if path.endswith("/sections"):
            return {"sections": {"summary": "x"}}
        if path == "/api/v1/jobs/7":
            return {"title": "BI Lead", "description": "Power BI and Fabric"}
        return {"optimized_sections": {}, "provider": "ollama"}

    module.http_json = fake
    module._tool_tailor({"resume_id": 3, "job_id": 7})

    assert calls[0][1] == "/api/v1/resumes/3/sections"
    assert calls[1][1] == "/api/v1/jobs/7"
    method, path, payload = calls[2]
    assert method == "POST" and path == "/api/v1/resumes/3/optimize"
    assert payload["job_id"] == 7
    assert payload["job_title"] == "BI Lead"
    assert payload["job_description"] == "Power BI and Fabric"
    assert payload["master_sections"] == {"summary": "x"}


def test_token_can_come_from_a_refreshable_file(tmp_path, monkeypatch):
    module = _load_server_module()
    monkeypatch.delenv("JOBPILOT_TOKEN", raising=False)
    token_file = tmp_path / "mcp-token.txt"
    token_file.write_text("  jwt-from-file  \n", encoding="utf-8")
    monkeypatch.setenv("JOBPILOT_TOKEN_FILE", str(token_file))
    assert module._resolve_token() == "jwt-from-file"

    monkeypatch.setenv("JOBPILOT_TOKEN", "explicit-wins")
    assert module._resolve_token() == "explicit-wins"


def test_resume_text_is_uploaded_as_a_txt_file():
    module = _load_server_module()
    captured = {}

    def fake_upload(filename, content, content_type):
        captured.update(filename=filename, content=content, content_type=content_type)
        return {"id": 9, "filename": filename}

    module._upload_resume = fake_upload
    result = module._tool_parse_resume_text({"text": "Amit Kumar\nPower BI\nDAX\n" * 5})

    assert result["id"] == 9
    assert captured["filename"].endswith(".txt")
    assert captured["content_type"] == "text/plain"
    assert b"Power BI" in captured["content"]


def test_saved_jobs_unwraps_pagination():
    module = _load_server_module()
    module.http_json = lambda method, path, payload=None: {
        "items": [{"id": 1, "job_id": 2}], "total": 1, "page": 1, "page_size": 25,
    }
    result = module._tool_saved_jobs({"limit": 25})
    assert result["count"] == 1
    assert result["saved_jobs"][0]["job_id"] == 2


def test_skills_gap_normalises_json_encoded_subscores():
    module = _load_server_module()
    module.http_json = lambda method, path, payload=None: {
        "score": 71,
        "subscores": {
            "skills_matched": '["Power BI", "SQL"]',
            "skills_missing": '["Kafka"]',
        },
    }
    result = module._tool_skills_gap({"job_id": 5})
    assert result["matched"] == ["Power BI", "SQL"]
    assert result["missing"] == ["Kafka"]
    assert result["score"] == 71


def test_screening_answer_payload_uses_job_and_questions():
    module = _load_server_module()
    calls = []

    def fake(method, path, payload=None):
        calls.append((method, path, payload))
        if path == "/api/v1/jobs/9":
            return {"title": "BI Lead", "description": "Power BI and Fabric"}
        return [{"question": "Why us?", "answer": "Because."}]

    module.http_json = fake
    module._tool_generate_screening({"job_id": 9, "questions": ["Why us?"]})

    method, path, payload = calls[1]
    assert (method, path) == ("POST", "/api/v1/screening/9/draft-answers")
    assert payload["job_title"] == "BI Lead"
    assert payload["questions"] == ["Why us?"]
    assert payload["hosted_consent"] is False


def test_create_profile_from_resume_never_invents_a_name():
    module = _load_server_module()
    calls = []

    def fake(method, path, payload=None):
        calls.append((method, path, payload))
        if path.startswith("/api/v1/resumes/upload"):
            return {"id": 3}
        if path == "/api/v1/resumes/3":
            return {"skills": '["Power BI"]', "summary": "BI lead"}
        if path.startswith("/api/v1/users/me/skills"):
            return {"items": []}
        if path == "/api/v1/jobs/recommended":
            return [{"id": 1, "title": "BI Lead"}]
        return {}

    module.http_json = fake
    module._upload_resume = lambda filename, content, content_type: {"id": 3}
    result = module._tool_create_profile_from_resume({"text": "x" * 60})

    assert result["profile_update_skipped_reason"] == "full_name not provided"
    assert not any(p == "/api/v1/users/me/profile" and m == "PUT" for m, p, _ in calls)
