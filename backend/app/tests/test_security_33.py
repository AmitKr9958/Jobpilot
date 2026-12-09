"""Security hardening tests for 3.3.0: docs gating + fail-closed rate limiting."""

from __future__ import annotations

import os

import pytest

from backend.app import config
from backend.app.core import rate_limit


def test_public_docs_enabled_only_locally():
    for env in ("development", "dev", "test", "testing", "local", "DEV"):
        assert config.public_docs_enabled(env) is True, env
    for env in ("production", "staging", "prod", ""):
        assert config.public_docs_enabled(env) is False, env


def test_openapi_available_in_development(client):
    # The test process runs with ENVIRONMENT=test, where docs stay available.
    assert client.get("/openapi.json").status_code == 200
    assert client.get("/docs").status_code == 200


def test_rate_limit_guard_fails_closed_without_redis(monkeypatch):
    monkeypatch.delenv("ALLOW_IN_MEMORY_RATE_LIMIT", raising=False)
    monkeypatch.setattr(rate_limit, "backend_mode", lambda: "memory")
    with pytest.raises(RuntimeError, match="shared rate limiting"):
        rate_limit.assert_production_configuration("production")
    with pytest.raises(RuntimeError):
        rate_limit.assert_production_configuration("staging")
    # Local development keeps the memory fallback.
    rate_limit.assert_production_configuration("development")


def test_rate_limit_guard_allows_redis(monkeypatch):
    monkeypatch.delenv("ALLOW_IN_MEMORY_RATE_LIMIT", raising=False)
    monkeypatch.setattr(rate_limit, "backend_mode", lambda: "redis")
    rate_limit.assert_production_configuration("production")


def test_rate_limit_guard_allows_documented_single_worker(monkeypatch):
    monkeypatch.setenv("ALLOW_IN_MEMORY_RATE_LIMIT", "true")
    monkeypatch.setattr(rate_limit, "backend_mode", lambda: "memory")
    rate_limit.assert_production_configuration("production")
    monkeypatch.delenv("ALLOW_IN_MEMORY_RATE_LIMIT", raising=False)
