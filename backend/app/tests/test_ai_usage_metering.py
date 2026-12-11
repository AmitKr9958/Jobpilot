"""AI usage metering tests: status/error columns, degraded rows, fallback attribution.

Covers the schema added in revision c4a7e91b2d63 and the metering contract in
``backend.app.services.ai._log_usage``. No external network is used: the mock
provider binds an ephemeral 127.0.0.1 port.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List

import pytest

from backend.app import models
from backend.app.services import ai as ai_module
from backend.app.services import ai_config


# --------------------------------------------------------------------------- #
# Local mock provider
# --------------------------------------------------------------------------- #
class _MockState:
    def __init__(self) -> None:
        self.requests: List[Dict[str, Any]] = []
        self.fail_models: set[str] = set()
        self.reply = "Mock provider reply."
        self.lock = threading.Lock()

    def reset(self) -> None:
        with self.lock:
            self.requests = []
            self.fail_models = set()
            self.reply = "Mock provider reply."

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
        STATE.record({"path": self.path, "model": model})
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
    STATE.reset()
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield {"base_url": f"http://127.0.0.1:{server.server_address[1]}/v1"}
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _auth(client, email: str) -> Dict[str, str]:
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPass123", "full_name": "Meter User"},
    )
    assert resp.status_code == 201, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _make_provider(
    client,
    headers,
    mock,
    *,
    pid: str,
    name: str,
    key: str,
    model: str,
    is_default: bool = False,
) -> Dict[str, Any]:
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
    return resp.json()


def _rows(test_db) -> List[models.AIUsageLog]:
    with test_db() as session:
        return (
            session.query(models.AIUsageLog)
            .order_by(models.AIUsageLog.id)
            .all()
        )


def _clear_context() -> None:
    ai_config.reset_target()
    ai_module.reset_served_by()


# --------------------------------------------------------------------------- #
# Schema
# --------------------------------------------------------------------------- #
def test_model_has_status_and_error_columns():
    columns = {column.name: column for column in models.AIUsageLog.__table__.columns}
    assert "status" in columns and "error" in columns
    assert columns["status"].nullable is False
    assert "ok" in str(columns["status"].server_default.arg)
    assert columns["error"].nullable is True
    assert getattr(columns["error"].type, "length", None) == 500


def test_migration_revision_is_single_head_with_correct_parent():
    versions_dir = Path(ai_module.__file__).resolve().parents[1] / "db" / "migrations" / "versions"
    assert versions_dir.is_dir(), versions_dir

    modules = {}
    for path in sorted(versions_dir.glob("*.py")):
        if path.name.startswith("__"):
            continue
        spec = importlib.util.spec_from_file_location(f"_mig_{path.stem}", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)  # parses + imports the revision module
        modules[path.name] = module

    revisions = {module.revision for module in modules.values()}
    parents = {module.down_revision for module in modules.values() if module.down_revision}
    heads = revisions - parents
    assert len(heads) == 1, f"expected exactly one alembic head, got {sorted(heads)}"

    ours = modules["c4a7e91b2d63_add_ai_usage_status_and_error.py"]
    assert ours.revision == "c4a7e91b2d63"
    assert ours.down_revision == "a6d3f8c04e21"
    assert ours.down_revision in revisions
    # Later revisions may chain after ours (the preferences data cleanup does);
    # what matters is that ours is in the single linear chain, and that every
    # revision has at most one child so the history cannot fork.
    children: dict[str, list[str]] = {}
    for module in modules.values():
        if module.down_revision:
            children.setdefault(module.down_revision, []).append(module.revision)
    assert all(len(kids) == 1 for kids in children.values()), children
    # Walk from our revision to the head and make sure it is reachable.
    chain = {ours.revision}
    current = ours.revision
    while current in children:
        current = children[current][0]
        chain.add(current)
    assert heads <= chain, (heads, chain)
    # The revision must only add the two additive columns.
    import inspect

    upgrade_src = inspect.getsource(ours.upgrade)
    assert '"status"' in upgrade_src and '"error"' in upgrade_src
    downgrade_src = inspect.getsource(ours.downgrade)
    assert "status" in downgrade_src and "error" in downgrade_src


# --------------------------------------------------------------------------- #
# Rows written by real endpoints
# --------------------------------------------------------------------------- #
def test_successful_call_records_status_ok(client, test_db, mock_provider):
    headers = _auth(client, "meter-ok@example.com")
    _make_provider(
        client, headers, mock_provider,
        pid="meter-one", name="Meter One", key="sk-meter-one", model="mock-model-a",
        is_default=True,
    )
    _clear_context()
    result = client.post(
        "/api/v1/ai/analyze-job",
        headers=headers,
        json={"job_title": "Analyst", "job_description": "SQL and Excel."},
    )
    assert result.status_code == 200, result.text
    rows = _rows(test_db)
    assert len(rows) == 1, [r.usage_type for r in rows]
    row = rows[0]
    assert row.status == "ok"
    assert row.error is None
    assert row.usage_type == "job_analysis"
    assert row.model == "mock-model-a"
    assert row.provider == "Meter One"
    assert row.total_tokens == 18


def test_degraded_call_records_template_row_with_error(client, test_db, mock_provider):
    headers = _auth(client, "meter-template@example.com")
    _make_provider(
        client, headers, mock_provider,
        pid="meter-dead", name="Meter Dead", key="sk-dead", model="mock-model-a",
        is_default=True,
    )
    STATE.fail_models = {"mock-model-a"}
    _clear_context()
    result = client.post(
        "/api/v1/ai/analyze-job",
        headers=headers,
        json={"job_title": "Analyst", "job_description": "SQL and Excel."},
    )
    assert result.status_code == 200, result.text
    assert result.json()["provider"] == "deterministic"
    rows = _rows(test_db)
    assert len(rows) == 1, [r.usage_type for r in rows]
    row = rows[0]
    assert row.status == "template", row.status
    assert row.error and "401" in row.error, row.error
    assert row.model is None
    assert row.prompt_tokens == 0 and row.completion_tokens == 0
    assert row.total_tokens == 0


def test_fallback_call_is_attributed_as_fallback(client, test_db, mock_provider):
    headers = _auth(client, "meter-fallback@example.com")
    primary = _make_provider(
        client, headers, mock_provider,
        pid="meter-primary", name="Meter Primary", key="sk-primary", model="mock-model-a",
        is_default=True,
    )
    backup = _make_provider(
        client, headers, mock_provider,
        pid="meter-backup", name="Meter Backup", key="sk-backup", model="mock-model-b",
    )
    saved = client.put(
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
    assert saved.status_code == 200, saved.text
    STATE.fail_models = {"mock-model-a"}
    _clear_context()
    result = client.post(
        "/api/v1/ai/analyze-job",
        headers=headers,
        json={"job_title": "Analyst", "job_description": "SQL and Excel."},
    )
    assert result.status_code == 200, result.text
    rows = _rows(test_db)
    assert len(rows) == 1, "a successful fallback call must be logged exactly once"
    row = rows[0]
    assert row.status == "fallback", row.status
    assert row.error is None
    assert row.provider == "Meter Backup"
    assert row.model == "mock-model-b"


# --------------------------------------------------------------------------- #
# _log_usage contract (direct)
# --------------------------------------------------------------------------- #
def test_log_usage_truncates_model_and_error(test_db, monkeypatch):
    _clear_context()

    # request_db() must be unset so the dedicated session path is used.
    monkeypatch.setattr(ai_config, "request_db", lambda: None)
    monkeypatch.setattr(ai_module.db_session, "SessionLocal", test_db)

    asyncio.run(
        ai_module._log_usage(
            "job_analysis",
            model="m" * 300,
            prompt_tokens=0,
            completion_tokens=0,
            latency=0.1,
            cost_usd=0.0,
            input_text="",
            output_text="",
            user_id=42,
        )
    )
    asyncio.run(
        ai_module._log_usage(
            "job_analysis",
            model=None,
            prompt_tokens=0,
            completion_tokens=0,
            latency=0.2,
            cost_usd=0.0,
            input_text="",
            output_text="",
            user_id=42,
            status="template",
            error="boom " + "x" * 800,
        )
    )
    rows = _rows(test_db)
    assert len(rows) == 2
    ok, bad = rows
    assert ok.status == "ok"
    assert ok.model == "m" * 128  # truncated to the DB column width
    assert bad.status == "template"
    assert bad.model is None
    assert bad.error is not None and len(bad.error) == 500


def test_log_usage_without_user_writes_nothing(test_db, monkeypatch):
    _clear_context()
    monkeypatch.setattr(ai_config, "request_db", lambda: None)
    monkeypatch.setattr(ai_module.db_session, "SessionLocal", test_db)
    before = len(_rows(test_db))
    asyncio.run(
        ai_module._log_usage(
            "job_analysis",
            model="mock-model-a",
            prompt_tokens=0,
            completion_tokens=0,
            latency=0.0,
            cost_usd=None,
            input_text="",
            output_text="",
            user_id=None,
        )
    )
    assert len(_rows(test_db)) == before


# --------------------------------------------------------------------------- #
# chat_sync fallback (sync job-matching path)
# --------------------------------------------------------------------------- #
def test_chat_sync_uses_configured_fallback(mock_provider):
    _clear_context()
    base = mock_provider["base_url"]
    primary_target = {
        "config_id": 1,
        "provider_id": "meter-sync-primary",
        "provider_name": "Sync Primary",
        "kind": "openai",
        "base_url": base,
        "chat_path": "/chat/completions",
        "models_path": "/models",
        "model": "mock-model-a",
        "api_key": "sk-sync-primary",
    }
    fallback_target = {
        "config_id": 2,
        "provider_id": "meter-sync-backup",
        "provider_name": "Sync Backup",
        "kind": "openai",
        "base_url": base,
        "chat_path": "/chat/completions",
        "models_path": "/models",
        "model": "mock-model-b",
        "api_key": "sk-sync-backup",
    }
    target = {"user_id": 1, "task": "job_matching", **primary_target, "fallback": {"user_id": 1, "task": "job_matching", **fallback_target}}
    STATE.fail_models = {"mock-model-a"}
    token = ai_config._ACTIVE_TARGET.set(target)
    try:
        text = ai_module.chat_sync(
            [{"role": "user", "content": "match this"}], max_tokens=32
        )
    finally:
        ai_config._ACTIVE_TARGET.reset(token)
    try:
        assert text == "Mock provider reply."
        served = ai_module.served_by() or {}
        assert served.get("used_fallback") is True
        assert served.get("provider_name") == "Sync Backup"
        assert served.get("model") == "mock-model-b"
        models = [request["model"] for request in STATE.requests]
        assert models[0] == "mock-model-a", models
        assert models[-1] == "mock-model-b", models
    finally:
        _clear_context()


def test_chat_sync_without_fallback_raises_primary_error(mock_provider):
    _clear_context()
    target = {
        "user_id": 1,
        "task": "job_matching",
        "config_id": 1,
        "provider_id": "meter-sync-dead",
        "provider_name": "Sync Dead",
        "kind": "openai",
        "base_url": mock_provider["base_url"],
        "chat_path": "/chat/completions",
        "models_path": "/models",
        "model": "mock-model-a",
        "api_key": "sk-sync-dead",
    }
    STATE.fail_models = {"mock-model-a"}
    token = ai_config._ACTIVE_TARGET.set(target)
    try:
        with pytest.raises(ai_module.AIUnavailableError):
            ai_module.chat_sync([{"role": "user", "content": "match this"}], max_tokens=32)
    finally:
        ai_config._ACTIVE_TARGET.reset(token)
        _clear_context()
