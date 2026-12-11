"""AI provider configuration tests: CRUD, isolation, encryption, routing, SSRF."""

from __future__ import annotations

import pytest


def _auth(client, email="providers@example.com"):
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPass123", "full_name": "Provider User"},
    )
    assert resp.status_code == 201, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_provider_crud_masks_and_preserves_key(client, test_db):
    headers = _auth(client)
    created = client.post(
        "/api/v1/ai/config",
        headers=headers,
        json={
            "provider_id": "deepseek",
            "name": "DeepSeek A",
            "kind": "openai",
            "base_url": "https://api.deepseek.com/v1",
            "api_key": "sk-test-deepseek-secret-1234",
            "default_model": "deepseek-chat",
        },
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["api_key_configured"] is True
    # Hardened 3.5.0: the mask is a fixed run of bullets. It must not leak even
    # the last four characters of a live secret into a screenshot/support ticket.
    assert body["api_key_masked"] == "•" * 8
    assert "1234" not in body["api_key_masked"]
    assert "sk-test-deepseek-secret-1234" not in created.text

    listed = client.get("/api/v1/ai/config", headers=headers)
    assert listed.status_code == 200
    assert listed.text.find("sk-test-deepseek-secret-1234") == -1
    assert any(p["provider_id"] == "deepseek" for p in listed.json()["providers"])

    # Key can be omitted on update to keep it.
    updated = client.put(
        f"/api/v1/ai/config/{body['id']}",
        headers=headers,
        json={
            "provider_id": "deepseek",
            "name": "DeepSeek renamed",
            "kind": "openai",
            "base_url": "https://api.deepseek.com/v1",
            "default_model": "deepseek-chat",
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["api_key_configured"] is True


def test_second_provider_independent_key(client):
    headers = _auth(client, "providers2@example.com")
    for provider_id, name, key in [
        ("deepseek", "DeepSeek A", "sk-deepseek-key"),
        ("openrouter", "OpenRouter B", "sk-openrouter-key"),
    ]:
        resp = client.post(
            "/api/v1/ai/config",
            headers=headers,
            json={
                "provider_id": provider_id,
                "name": name,
                "kind": "openai",
                "base_url": "https://api.example.com/v1" if provider_id == "deepseek" else "https://openrouter.ai/api/v1",
                "api_key": key,
                "default_model": "model-x",
            },
        )
        assert resp.status_code == 201, resp.text
    listed = client.get("/api/v1/ai/config", headers=headers).json()["providers"]
    assert len([p for p in listed if p["api_key_configured"]]) >= 2


def test_ssrf_and_http_validation(client):
    headers = _auth(client, "providers3@example.com")
    for base_url in [
        "http://api.example.com/v1",
        "https://169.254.169.254/latest",
        "https://192.168.1.50/v1",
        "https://user:pass@example.com/v1",
        "ftp://example.com/v1",
    ]:
        resp = client.post(
            "/api/v1/ai/config",
            headers=headers,
            json={
                "provider_id": "bad",
                "name": "Bad",
                "kind": "openai",
                "base_url": base_url,
                "api_key": "k",
                "default_model": "m",
            },
        )
        assert resp.status_code == 422, (base_url, resp.status_code, resp.text)


def test_provider_ownership_isolation(client):
    first = _auth(client, "owner-a@example.com")
    second = _auth(client, "owner-b@example.com")
    created = client.post(
        "/api/v1/ai/config",
        headers=first,
        json={
            "provider_id": "deepseek",
            "name": "A",
            "kind": "openai",
            "base_url": "https://api.deepseek.com/v1",
            "api_key": "secret-a",
            "default_model": "m",
        },
    ).json()
    assert client.get(f"/api/v1/ai/config/{created['id']}", headers=second).status_code in {404, 405}
    assert client.delete(f"/api/v1/ai/config/{created['id']}", headers=second).status_code in {404, 405}


def test_task_routing_validation_and_persistence(client):
    headers = _auth(client, "routing@example.com")
    ids = []
    for pid, name, key, model in [
        ("deepseek", "DeepSeek", "k1", "deepseek-chat"),
        ("openrouter", "OpenRouter", "k2", "openrouter/model"),
    ]:
        resp = client.post(
            "/api/v1/ai/config",
            headers=headers,
            json={
                "provider_id": pid,
                "name": name,
                "kind": "openai",
                "base_url": "https://api.deepseek.com/v1" if pid == "deepseek" else "https://openrouter.ai/api/v1",
                "api_key": key,
                "default_model": model,
            },
        )
        ids.append(resp.json()["id"])

    saved = client.put(
        "/api/v1/ai/config/routing/rules",
        headers=headers,
        json=[
            {"task": "resume_tailoring", "provider_config_id": ids[0], "model": "deepseek-chat"},
            {"task": "cover_letter", "provider_config_id": ids[1], "model": "openrouter/model", "fallback_provider_config_id": ids[0], "fallback_model": "deepseek-chat"},
        ],
    )
    assert saved.status_code == 200, saved.text
    routes = {r["task"]: r for r in saved.json()["routes"]}
    assert routes["resume_tailoring"]["model"] == "deepseek-chat"
    assert routes["cover_letter"]["fallback_model"] == "deepseek-chat"

    bad = client.put(
        "/api/v1/ai/config/routing/rules",
        headers=headers,
        json=[{"task": "unknown_task", "provider_config_id": ids[0]}],
    )
    assert bad.status_code == 422


def test_default_provider_switch(client):
    headers = _auth(client, "default@example.com")
    created = client.post(
        "/api/v1/ai/config",
        headers=headers,
        json={
            "provider_id": "openrouter",
            "name": "OR",
            "kind": "openai",
            "base_url": "https://openrouter.ai/api/v1",
            "api_key": "key-b",
            "default_model": "model-b",
        },
    ).json()
    resp = client.post(f"/api/v1/ai/config/{created['id']}/default", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["is_default"] is True
    providers = client.get("/api/v1/ai/config", headers=headers).json()["providers"]
    defaults = [p for p in providers if p["is_default"]]
    assert len(defaults) == 1 and defaults[0]["provider_id"] == "openrouter"

