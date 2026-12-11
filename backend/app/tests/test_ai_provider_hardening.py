"""Security + routing hardening regression tests for per-user AI providers (3.5.0).

Each test here maps to a defect confirmed by an adversarial audit of the shipped
feature:

* SSRF: literal/private/link-local/metadata/IPv6-mapped destinations, hostnames
  that resolve to private space, and non-HTTPS remote endpoints are refused.
* ``kind``/URL consistency and ``chat_path`` traversal are rejected.
* The masked key never reveals any character of the secret.
* Provider ids stay unique on update and a soft-deleted id can be reused.
* A user with no enabled provider gets an actionable 409, not an opaque 500.
* A route pointing at a disabled provider fails loudly instead of silently
  sending that route's model to a different provider.
* The screening-answers endpoint (a real AI feature) uses the routed provider
  and its key instead of the server-wide env provider.

A real in-process HTTP mock provider records the model + auth header of every
outbound call, so "the setting is used" is proven at the wire.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List

import pytest

from backend.app.services import ai_config


class _State:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.requests: List[Dict[str, Any]] = []
        self.fail_models: set[str] = set()
        self.redirect: bool = False
        self.lock = threading.Lock()

    def record(self, item: Dict[str, Any]) -> None:
        with self.lock:
            self.requests.append(item)


STATE = _State()


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # noqa: D102
        return

    def _json(self, code: int, payload: Dict[str, Any], headers: Dict[str, str] | None = None) -> None:
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        for key, value in (headers or {}).items():
            self.send_header(key, value)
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
        if STATE.redirect:
            self._json(302, {"error": "moved"}, {"Location": "https://example.invalid/redirected"})
            return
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
                        "message": {"role": "assistant", "content": "Mock provider reply."},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18},
            },
        )


@pytest.fixture()
def mock_provider():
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


@pytest.fixture(autouse=True)
def _reset_probe_limiter():
    ai_config.reset_probe_rate_limit()
    yield
    ai_config.reset_probe_rate_limit()


def _auth(client, email: str) -> Dict[str, str]:
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPass123", "full_name": "Hardening User"},
    )
    assert resp.status_code == 201, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _provider(client, headers, mock, *, pid="mock-a", key="sk-hardening-a", model="mock-model-a", **overrides):
    payload = {
        "provider_id": pid,
        "name": f"Mock {pid}",
        "kind": "openai",
        "base_url": mock["base_url"],
        "chat_path": "/chat/completions",
        "api_key": key,
        "default_model": model,
        "enabled": True,
        "is_default": True,
    }
    payload.update(overrides)
    resp = client.post("/api/v1/ai/config", headers=headers, json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()


# ---------------------------------------------------------------------------
# SSRF / URL validation (unit level)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "url",
    [
        "http://10.0.0.5/v1",
        "http://192.168.1.10/v1",
        "http://169.254.169.254/latest",
        "http://127.0.0.1:11434/v1",  # loopback: only allowed where policy allows
        "https://[::ffff:10.0.0.1]/v1",
        "https://[fd00::1]/v1",
        "https://metadata.google.internal./v1",
        "https://0x7f000001/v1",
        "http://api.example.com/v1",  # remote plain HTTP
    ],
)
def test_ssrf_destinations_are_refused(url, monkeypatch):
    # Simulate a deployed, multi-tenant instance: loopback is not allowed and DNS
    # answers are not trusted either.
    monkeypatch.setattr(ai_config, "is_non_production", lambda *_: False)
    with pytest.raises(ai_config.ProviderValidationError):
        ai_config.validate_base_url(url)


def test_private_hostname_resolution_is_refused(monkeypatch):
    """A public-looking hostname that resolves to a private IP must be blocked."""
    import ipaddress

    monkeypatch.setattr(ai_config, "is_non_production", lambda *_: False)
    monkeypatch.setattr(
        ai_config,
        "_resolve_host_ips",
        lambda host: [ipaddress.ip_address("10.1.2.3")],
    )
    with pytest.raises(ai_config.ProviderValidationError):
        ai_config.validate_base_url("https://internal-admin.example/v1")


def test_public_https_provider_is_allowed(monkeypatch):
    import ipaddress

    monkeypatch.setattr(ai_config, "is_non_production", lambda *_: False)
    monkeypatch.setattr(
        ai_config,
        "_resolve_host_ips",
        lambda host: [ipaddress.ip_address("93.184.216.34")],
    )
    assert (
        ai_config.validate_base_url("https://api.deepseek.com/v1")
        == "https://api.deepseek.com/v1"
    )


def test_local_kind_requires_loopback():
    with pytest.raises(ai_config.ProviderValidationError):
        ai_config.validate_base_url("https://api.openai.com/v1", kind="local")
    assert (
        ai_config.validate_base_url("http://127.0.0.1:11434/v1", kind="local")
        == "http://127.0.0.1:11434/v1"
    )


@pytest.mark.parametrize(
    "path",
    ["/../../admin", "/chat/completions?x=1", "/chat#frag", "//evil", "/a\\b"],
)
def test_chat_path_traversal_is_rejected(path):
    with pytest.raises(ai_config.ProviderValidationError):
        ai_config.validate_config_payload(
            {
                "provider_id": "custom",
                "name": "Custom",
                "kind": "openai",
                "base_url": "https://api.example.com/v1",
                "chat_path": path,
            },
            require_id=True,
        )


def test_mask_never_reveals_part_of_the_secret():
    masked = ai_config.mask_api_key("sk-live-secret-4321")
    assert masked == "•" * 8
    assert "4321" not in masked
    assert "sk-" not in masked
    assert ai_config.mask_api_key(None) == ""


# ---------------------------------------------------------------------------
# Provider id uniqueness / tombstone reuse
# ---------------------------------------------------------------------------
def test_provider_id_is_unique_on_update(client, mock_provider):
    headers = _auth(client, "unique-update@example.com")
    _provider(client, headers, mock_provider, pid="alpha")
    _provider(client, headers, mock_provider, pid="beta", is_default=False)

    resp = client.put(
        f"/api/v1/ai/config/{client.get('/api/v1/ai/config', headers=headers).json()['providers'][1]['id']}",
        headers=headers,
        json={
            "provider_id": "alpha",
            "name": "Beta renamed",
            "kind": "openai",
            "base_url": mock_provider["base_url"],
            "chat_path": "/chat/completions",
            "default_model": "mock-model-b",
            "enabled": True,
            "is_default": False,
        },
    )
    assert resp.status_code == 409, resp.text


def test_soft_deleted_provider_id_can_be_reused(client, mock_provider):
    headers = _auth(client, "reuse-id@example.com")
    created = _provider(client, headers, mock_provider, pid="reusable")
    assert client.delete(f"/api/v1/ai/config/{created['id']}", headers=headers).status_code == 204

    reused = client.post(
        "/api/v1/ai/config",
        headers=headers,
        json={
            "provider_id": "reusable",
            "name": "Reusable again",
            "kind": "openai",
            "base_url": mock_provider["base_url"],
            "chat_path": "/chat/completions",
            "api_key": "sk-reused",
            "default_model": "mock-model-a",
            "enabled": True,
            "is_default": True,
        },
    )
    assert reused.status_code == 201, reused.text
    assert reused.json()["name"] == "Reusable again"
    assert reused.json()["api_key_configured"] is True


# ---------------------------------------------------------------------------
# User-understandable errors instead of HTTP 500
# ---------------------------------------------------------------------------
def test_no_enabled_provider_returns_actionable_409(client, mock_provider):
    headers = _auth(client, "no-provider@example.com")
    created = _provider(client, headers, mock_provider)
    client.delete(f"/api/v1/ai/config/{created['id']}", headers=headers)

    resp = client.post(
        "/api/v1/ai/analyze-job",
        headers=headers,
        json={"job_title": "Analyst", "job_description": "SQL", "hosted_consent": True},
    )
    assert resp.status_code == 409, resp.text
    detail = resp.json()["detail"]
    assert "AI provider" in detail and "AI Settings" in detail


def test_disabled_route_provider_fails_loudly_without_cross_provider_call(client, mock_provider):
    headers = _auth(client, "disabled-route@example.com")
    provider_a = _provider(client, headers, mock_provider, pid="aaa", key="k-one", model="model-a")
    provider_b = _provider(client, headers, mock_provider, pid="bbb", key="k-two", model="model-b", is_default=False)

    routed = client.put(
        "/api/v1/ai/config/routing/rules",
        headers=headers,
        json=[
            {
                "task": "job_analysis",
                "provider_config_id": provider_b["id"],
                "model": "model-b",
            }
        ],
    )
    assert routed.status_code == 200, routed.text

    # Disable provider B exactly as the UI "Disable" control does.
    disable = client.put(
        f"/api/v1/ai/config/{provider_b['id']}",
        headers=headers,
        json={
            "provider_id": "bbb",
            "name": "Mock bbb",
            "kind": "openai",
            "base_url": mock_provider["base_url"],
            "chat_path": "/chat/completions",
            "default_model": "model-b",
            "enabled": False,
            "is_default": False,
        },
    )
    assert disable.status_code == 200, disable.text

    STATE.requests.clear()
    resp = client.post(
        "/api/v1/ai/analyze-job",
        headers=headers,
        json={"job_title": "Analyst", "job_description": "SQL", "hosted_consent": True},
    )
    assert resp.status_code == 409, resp.text
    assert "disabled" in resp.json()["detail"].lower()
    # Nothing was sent to the other provider with provider B's model id.
    assert STATE.requests == []


# ---------------------------------------------------------------------------
# Screening answers use the routed provider (not the env/Ollama default)
# ---------------------------------------------------------------------------
def _seed_job(test_db) -> int:
    from backend.app import models

    session = test_db()
    try:
        job = models.Job(
            source="career_portal",
            title="Senior Power BI Developer",
            url="https://example.test/jobs/screening-001",
            location="Noida, India",
            job_description="Power BI, DAX and SQL required.",
            job_status="active",
        )
        session.add(job)
        session.commit()
        session.refresh(job)
        return job.id
    finally:
        session.close()


def test_screening_answers_use_the_routed_provider(client, test_db, mock_provider):
    headers = _auth(client, "screening-route@example.com")
    provider = _provider(
        client, headers, mock_provider, pid="screen-a", key="sk-screen-key", model="screen-model-1"
    )
    client.put(
        "/api/v1/ai/config/routing/rules",
        headers=headers,
        json=[
            {
                "task": "screening_answers",
                "provider_config_id": provider["id"],
                "model": "screen-model-1",
            }
        ],
    )
    job_id = _seed_job(test_db)
    STATE.requests.clear()

    resp = client.post(
        f"/api/v1/screening/{job_id}/draft-answers",
        headers=headers,
        json={
            "job_title": "Senior Power BI Developer",
            "job_description": "Power BI, DAX and SQL required.",
            "questions": ["Do you have Power BI experience?"],
            "hosted_consent": True,
        },
    )
    assert resp.status_code == 200, resp.text
    assert STATE.requests, "the routed provider must have been called"
    call = STATE.requests[-1]
    assert call["model"] == "screen-model-1"
    assert call["auth"] == "Bearer sk-screen-key"


def test_screening_consent_gate_uses_the_routed_provider(client, test_db, mock_provider, monkeypatch):
    """With no consent, a hosted routed provider must be refused (no data egress)."""
    headers = _auth(client, "screening-consent@example.com")
    provider = _provider(client, headers, mock_provider, pid="screen-b")
    client.put(
        "/api/v1/ai/config/routing/rules",
        headers=headers,
        json=[
            {
                "task": "screening_answers",
                "provider_config_id": provider["id"],
                "model": "mock-model-a",
            }
        ],
    )
    # Pretend the routed endpoint is remote so the consent gate applies.
    monkeypatch.setattr(
        "backend.app.services.ai_providers.is_loopback_provider", lambda base_url=None: False
    )
    job_id = _seed_job(test_db)
    STATE.requests.clear()

    resp = client.post(
        f"/api/v1/screening/{job_id}/draft-answers",
        headers=headers,
        json={
            "job_title": "Senior Power BI Developer",
            "job_description": "Power BI",
            "questions": ["Q?"],
            "hosted_consent": False,
        },
    )
    assert resp.status_code == 403, resp.text
    assert STATE.requests == []


# ---------------------------------------------------------------------------
# Test Connection fidelity
# ---------------------------------------------------------------------------
def test_connection_test_reports_redirects_as_failure(client, mock_provider):
    headers = _auth(client, "redirect-test@example.com")
    STATE.redirect = True
    resp = client.post(
        "/api/v1/ai/config/test",
        headers=headers,
        json={
            "kind": "openai",
            "base_url": mock_provider["base_url"],
            "chat_path": "/chat/completions",
            "api_key": "sk-redirect",
            "default_model": "mock-model-a",
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ok"] is False
    assert "redirect" in body["message"].lower()
    assert "Connected" not in body["message"]


def test_probe_rate_limit_is_enforced(client, mock_provider):
    headers = _auth(client, "rate-limit-probe@example.com")
    payload = {
        "kind": "openai",
        "base_url": mock_provider["base_url"],
        "chat_path": "/chat/completions",
        "api_key": "sk-rate",
        "default_model": "mock-model-a",
    }
    statuses = [
        client.post("/api/v1/ai/config/test", headers=headers, json=payload).status_code
        for _ in range(ai_config._PROBE_MAX_CALLS + 1)
    ]
    assert statuses[-1] == 429
    assert statuses[0] == 200


def test_usage_history_exposes_status_and_summary(client, mock_provider):
    headers = _auth(client, "usage-status@example.com")
    _provider(client, headers, mock_provider)
    client.post(
        "/api/v1/ai/analyze-job",
        headers=headers,
        json={"job_title": "Analyst", "job_description": "Power BI", "hosted_consent": True},
    )
    resp = client.get("/api/v1/ai/config/usage", headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert isinstance(body["items"], list)
    assert "summary" in body
    for item in body["items"]:
        assert "status" in item
