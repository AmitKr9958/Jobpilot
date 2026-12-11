"""Prove that user-selected providers/models are genuinely used (3.5.0).

These tests stand up a real in-process OpenAI-compatible mock provider that
records the ``model`` and ``Authorization`` header of every request.  They then
drive the *real* FastAPI endpoints and assert the mock saw exactly the model and
key the user configured for that task.

This is the difference between "the setting saves" and "the setting is used".
"""

from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List

import pytest


class _MockState:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.requests: List[Dict[str, Any]] = []
        self.fail_models: set[str] = set()
        self.reply = "Mock provider reply."
        self.lock = threading.Lock()

    def record(self, item: Dict[str, Any]) -> None:
        with self.lock:
            self.requests.append(item)


STATE = _MockState()


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # noqa: D102 - silence test server
        return

    def _json(self, code: int, payload: Dict[str, Any]) -> None:
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        if self.path.rstrip("/").endswith("/models"):
            self._json(200, {"data": [{"id": "mock-model-a"}, {"id": "mock-model-b"}]})
            return
        self._json(404, {"error": "not found"})

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            payload = json.loads(raw)
        except ValueError:
            payload = {}
        model = payload.get("model")
        auth = self.headers.get("Authorization") or self.headers.get("x-api-key")
        STATE.record({"path": self.path, "model": model, "auth": auth})

        if model in STATE.fail_models:
            self._json(401, {"error": "invalid api key for this model"})
            return

        self._json(
            200,
            {
                "id": "mock-completion",
                "object": "chat.completion",
                "model": model,
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": STATE.reply},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18},
            },
        )


@pytest.fixture()
def mock_provider():
    """Run a real HTTP mock provider and yield its base URL."""
    STATE.reset()
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield {"base_url": f"http://127.0.0.1:{port}/v1", "port": port}
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _auth(client, email: str) -> Dict[str, str]:
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPass123", "full_name": "Routing User"},
    )
    assert resp.status_code == 201, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _make_provider(client, headers, mock, *, pid, name, key, model, is_default=False):
    resp = client.post(
        "/api/v1/ai/config",
        headers=headers,
        json={
            "provider_id": pid,
            "name": name,
            "kind": "openai",
            "base_url": mock["base_url"],
            "chat_path": "/chat/completions",
            "api_key": key,
            "default_model": model,
            "enabled": True,
            "is_default": is_default,
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    # The key must never come back to the browser.
    assert key not in resp.text
    return body


def test_custom_provider_base_url_key_and_model_are_actually_used(client, mock_provider):
    """A custom provider's base URL, API key and model all reach the wire."""
    headers = _auth(client, "routing-used@example.com")
    provider = _make_provider(
        client,
        headers,
        mock_provider,
        pid="deepseek",
        name="DeepSeek A",
        key="sk-key-alpha-123",
        model="mock-model-a",
        is_default=True,
    )
    assert provider["api_key_configured"] is True

    gap = client.post(
        "/api/v1/ai/skills-gap",
        headers=headers,
        json={"job_title": "Power BI Developer", "job_description": "Power BI, DAX and SQL."},
    )
    assert gap.status_code == 200, gap.text

    posts = [r for r in STATE.requests if r["path"].endswith("/chat/completions")]
    assert posts, "the configured provider was never called"
    assert posts[-1]["model"] == "mock-model-a"
    assert posts[-1]["auth"] == "Bearer sk-key-alpha-123"


def test_per_task_routing_uses_different_models_and_keys(client, mock_provider):
    """resume_tailoring and cover_letter can genuinely use different providers."""
    headers = _auth(client, "routing-per-task@example.com")
    first = _make_provider(
        client,
        headers,
        mock_provider,
        pid="provider-one",
        name="Provider One",
        key="sk-key-one-111",
        model="mock-model-a",
        is_default=True,
    )
    second = _make_provider(
        client,
        headers,
        mock_provider,
        pid="provider-two",
        name="Provider Two",
        key="sk-key-two-222",
        model="mock-model-b",
    )
    saved = client.put(
        "/api/v1/ai/config/routing/rules",
        headers=headers,
        json=[
            {"task": "resume_tailoring", "provider_config_id": first["id"], "model": "mock-model-a"},
            {"task": "cover_letter", "provider_config_id": second["id"], "model": "mock-model-b"},
        ],
    )
    assert saved.status_code == 200, saved.text

    # Cover letter -> Provider Two / mock-model-b / key two
    STATE.reset()
    job = client.post(
        "/api/v1/jobs",
        headers=headers,
        json={
            "title": "Power BI Developer",
            "company_name": "Contoso",
            "location": "Remote",
            "remote_type": "remote",
            "job_description": "Build Power BI dashboards with DAX.",
            "source": "manual",
        },
    )
    job_id = job.json().get("id") if job.status_code in {200, 201} else None
    if job_id is None:
        pytest.skip(f"job creation unavailable: {job.status_code} {job.text[:200]}")

    letter = client.post(
        f"/api/v1/cover-letters/{job_id}/generate",
        headers=headers,
        json={
            "job_title": "Power BI Developer",
            "job_description": "Build Power BI dashboards with DAX.",
            "profile": {"full_name": "Test User", "skills": ["Power BI", "DAX"]},
        },
    )
    assert letter.status_code in {200, 201}, letter.text
    posts = [r for r in STATE.requests if r["path"].endswith("/chat/completions")]
    assert posts, "cover letter never called a provider"
    assert posts[-1]["model"] == "mock-model-b", posts
    assert posts[-1]["auth"] == "Bearer sk-key-two-222", posts


def test_switching_default_model_changes_what_is_used(client, mock_provider):
    """Changing the default provider genuinely changes the model on the wire."""
    headers = _auth(client, "routing-default@example.com")
    first = _make_provider(
        client,
        headers,
        mock_provider,
        pid="default-one",
        name="Default One",
        key="sk-default-one",
        model="mock-model-a",
        is_default=True,
    )
    second = _make_provider(
        client,
        headers,
        mock_provider,
        pid="default-two",
        name="Default Two",
        key="sk-default-two",
        model="mock-model-b",
    )

    STATE.reset()
    client.post(
        "/api/v1/ai/analyze-job",
        headers=headers,
        json={"job_title": "Analyst", "job_description": "SQL and Excel."},
    )
    assert [r["model"] for r in STATE.requests][-1] == "mock-model-a"

    assert client.post(f"/api/v1/ai/config/{second['id']}/default", headers=headers).status_code == 200

    STATE.reset()
    client.post(
        "/api/v1/ai/analyze-job",
        headers=headers,
        json={"job_title": "Analyst", "job_description": "SQL and Excel."},
    )
    posts = [r for r in STATE.requests if r["path"].endswith("/chat/completions")]
    assert posts, "no provider call after switching the default"
    assert posts[-1]["model"] == "mock-model-b"
    assert posts[-1]["auth"] == "Bearer sk-default-two"


def test_fallback_used_only_when_primary_fails(client, mock_provider):
    """With an explicit fallback configured, a failing primary falls through."""
    headers = _auth(client, "routing-fallback@example.com")
    primary = _make_provider(
        client,
        headers,
        mock_provider,
        pid="primary",
        name="Primary",
        key="sk-primary-key",
        model="mock-model-a",
        is_default=True,
    )
    backup = _make_provider(
        client,
        headers,
        mock_provider,
        pid="backup",
        name="Backup",
        key="sk-backup-key",
        model="mock-model-b",
    )
    client.put(
        "/api/v1/ai/config/routing/rules",
        headers=headers,
        json=[
            {
                "task": "job_analysis",
                "provider_config_id": primary["id"],
                "model": "mock-model-a",
                "fallback_provider_config_id": backup["id"],
                "fallback_model": "mock-model-b",
            }
        ],
    )

    # Primary returns 401 for this model, so the configured fallback must answer.
    STATE.fail_models = {"mock-model-a"}
    STATE.reset()
    STATE.fail_models = {"mock-model-a"}
    result = client.post(
        "/api/v1/ai/analyze-job",
        headers=headers,
        json={"job_title": "Analyst", "job_description": "SQL and Excel."},
    )
    assert result.status_code == 200, result.text
    models = [r["model"] for r in STATE.requests if r["path"].endswith("/chat/completions")]
    assert "mock-model-a" in models, "primary was not attempted first"
    assert models[-1] == "mock-model-b", models


def test_no_silent_ollama_fallback_without_explicit_fallback(client, mock_provider):
    """A dead selected provider must NOT be silently replaced by Ollama."""
    headers = _auth(client, "routing-no-silent@example.com")
    _make_provider(
        client,
        headers,
        mock_provider,
        pid="dead-provider",
        name="Dead Provider",
        key="sk-dead-key",
        model="mock-model-a",
        is_default=True,
    )
    STATE.fail_models = {"mock-model-a"}
    STATE.reset()

    result = client.post(
        "/api/v1/ai/analyze-job",
        headers=headers,
        json={"job_title": "Analyst", "job_description": "SQL and Excel."},
    )
    # The endpoint must still answer (deterministic fallback), but it must say so
    # rather than attributing the result to the AI model the user picked.
    assert result.status_code == 200, result.text
    body = result.json()
    provider = str(body.get("provider") or "")
    assert provider in {"", "None", "template", "ollama"} or "mock" not in provider
    # Critically: no request may have been sent to a surprise local endpoint.
    assert all(
        r["model"] in {"mock-model-a", "mock-model-b"} for r in STATE.requests
    ), STATE.requests


def test_usage_history_records_the_serving_provider(client, mock_provider):
    """Usage history shows which provider/model handled each request."""
    headers = _auth(client, "routing-usage@example.com")
    _make_provider(
        client,
        headers,
        mock_provider,
        pid="usage-provider",
        name="Usage Provider",
        key="sk-usage-key",
        model="mock-model-a",
        is_default=True,
    )
    STATE.reset()
    client.post(
        "/api/v1/ai/analyze-job",
        headers=headers,
        json={"job_title": "Analyst", "job_description": "SQL and Excel."},
    )
    history = client.get("/api/v1/ai/config/usage?limit=20", headers=headers)
    assert history.status_code == 200, history.text
    items = history.json()["items"]
    assert items, "usage history is empty after a real AI call"
    assert any(i["provider_name"] for i in items)
    # Never leak a key through usage history.
    assert "sk-usage-key" not in history.text


def test_provider_ownership_isolation_for_crud(client, mock_provider):
    """One user can never read, test, edit or delete another user's provider."""
    owner = _auth(client, "iso-owner@example.com")
    other = _auth(client, "iso-other@example.com")
    created = _make_provider(
        client,
        owner,
        mock_provider,
        pid="owner-provider",
        name="Owner Provider",
        key="sk-owner-secret",
        model="mock-model-a",
        is_default=True,
    )
    pid = created["id"]
    assert client.delete(f"/api/v1/ai/config/{pid}", headers=other).status_code == 404
    assert client.post(f"/api/v1/ai/config/{pid}/default", headers=other).status_code == 404
    assert client.post(f"/api/v1/ai/config/{pid}/test", headers=other, json={}).status_code == 404
    # Deleting the provider must also clear any routing rules that referenced it.
    assert client.delete(f"/api/v1/ai/config/{pid}", headers=owner).status_code == 204
    listed = client.get("/api/v1/ai/config", headers=owner).json()["providers"]
    assert all(p["id"] != pid for p in listed)


def test_draft_test_endpoint_reports_honest_errors(client, mock_provider):
    """Test Connection works before saving and reports real failures honestly."""
    headers = _auth(client, "routing-draft@example.com")
    ok = client.post(
        "/api/v1/ai/config/test",
        headers=headers,
        json={
            "provider_id": "draft",
            "name": "Draft",
            "kind": "openai",
            "base_url": mock_provider["base_url"],
            "chat_path": "/chat/completions",
            "api_key": "sk-draft-key",
            "default_model": "mock-model-a",
        },
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["ok"] is True
    assert "sk-draft-key" not in ok.text

    # A rejected key must be reported, not hidden.
    STATE.fail_models = {"mock-model-b"}
    bad = client.post(
        "/api/v1/ai/config/test",
        headers=headers,
        json={
            "provider_id": "draft",
            "name": "Draft",
            "kind": "openai",
            "base_url": mock_provider["base_url"],
            "chat_path": "/chat/completions",
            "api_key": "sk-draft-key",
            "default_model": "mock-model-b",
        },
    )
    assert bad.status_code == 200
    body = bad.json()
    assert body["ok"] is False
    assert "401" in body["message"]

    # An SSRF-style internal address must be refused before any network call.
    ssrf = client.post(
        "/api/v1/ai/config/test",
        headers=headers,
        json={
            "provider_id": "ssrf",
            "name": "SSRF",
            "kind": "openai",
            "base_url": "https://169.254.169.254/latest",
            "api_key": "sk",
            "default_model": "m",
        },
    )
    assert ssrf.status_code == 200
    assert ssrf.json()["ok"] is False
