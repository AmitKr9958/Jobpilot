"""Phase 2 AI Integration Tests - Live testing against running backend server.

These tests verify both AI communication paths:
1. Direct Ollama path (no session token) - extension calls Ollama directly
2. Backend AI gateway path (with session token) - extension uses authenticated proxy

Run with:  python -m pytest app/tests/test_ai_integration_live.py -v -s

The backend server must be running on port 8000 with test configuration:
  SECRET_KEY=test-only-secret-key-not-for-any-deployment-0123456789
"""
from __future__ import annotations

import asyncio
import json
import os
import time

import httpx
import pytest

BASE_URL = "http://127.0.0.1:8000"
OLLAMA_URL = "http://127.0.0.1:11434"

# Test user configuration
TEST_PASSWORD = "StrongIntegrationPass123!"

# Check if backend and Ollama are available
def _check_backend_available() -> bool:
    try:
        import httpx
        client = httpx.Client(timeout=2.0)
        resp = client.get(f"{BASE_URL}/health", timeout=2.0)
        client.close()
        return resp.status_code in [200, 404]
    except Exception:
        return False

def _check_ollama_available() -> bool:
    try:
        import httpx
        client = httpx.Client(timeout=2.0)
        resp = client.get(f"{OLLAMA_URL}/api/tags", timeout=2.0)
        client.close()
        return resp.status_code == 200
    except Exception:
        return False

BACKEND_AVAILABLE = _check_backend_available()
OLLAMA_AVAILABLE = _check_ollama_available()

pytestmark = pytest.mark.skipif(
    not (BACKEND_AVAILABLE or OLLAMA_AVAILABLE),
    reason="Live integration tests require running backend (port 8000) or Ollama (port 11434)",
)

# Helper to skip tests that require backend when it's unavailable
def skip_if_no_backend(reason="Backend not available"):
    return pytest.mark.skipif(not BACKEND_AVAILABLE, reason=reason)


@pytest.fixture
def auth_token() -> dict:
    """Register a test user and return auth headers."""
    import uuid
    unique_id = str(uuid.uuid4())[:8]
    email = f"integration-{unique_id}@example.com"
    client = httpx.Client()
    try:
        reg_resp = client.post(
            f"{BASE_URL}/api/v1/auth/register",
            json={
                "email": email,
                "password": TEST_PASSWORD,
                "full_name": "Integration Test User",
            },
            timeout=10.0,
        )
        assert reg_resp.status_code == 201, f"Registration failed: {reg_resp.text}"
        token = reg_resp.json()["access_token"]
        return {"Authorization": f"Bearer {token}"}
    finally:
        client.close()


@pytest.fixture
def unauthenticated_client():
    """HTTP client without authentication."""
    return httpx.Client(base_url=BASE_URL, timeout=30.0)


@pytest.mark.integration
class TestDirectOllamaPath:
    """Test suite for Direct Ollama path (no session token).

    When the extension has no backend session token, it calls Ollama directly
    at http://127.0.0.1:11434/api/chat (Ollama native format).

    Request format:
    {
        "model": "qwen2.5:3b",
        "messages": [...],
        "temperature": 0.3,
        "num_predict": 4096,
        "stream": false
    }

    Response format (native):
    {
        "model": "qwen2.5:3b",
        "message": {"role": "assistant", "content": "..."},
        "prompt_eval_count": 10,
        "eval_count": 50,
        "done": true
    }
    """

    def test_ollama_health_endpoint(self):
        """Verify Ollama is running and accessible."""
        client = httpx.Client(timeout=10.0)
        try:
            resp = client.get(f"{OLLAMA_URL}/api/tags")
            assert resp.status_code == 200, f"Ollama not available: {resp.status_code}"
            data = resp.json()
            assert "models" in data or "data" in data, "Unexpected Ollama response"
        finally:
            client.close()

    def test_ollama_native_chat_success(self):
        """Test successful generation via direct Ollama native endpoint."""
        client = httpx.Client(timeout=300.0)
        try:
            # Use Ollama native API format
            resp = client.post(
                f"{OLLAMA_URL}/api/chat",
                json={
                    "model": "qwen2.5:3b",
                    "messages": [{"role": "user", "content": "Reply with exactly: PONG_DIRECT"}],
                    "temperature": 0,
                    "num_predict": 64,
                    "stream": False,
                },
            )
            assert resp.status_code == 200, f"Request failed: {resp.text}"

            # Parse native Ollama response
            data = resp.json()
            content = data.get("message", {}).get("content", "")
            assert "pong" in content.lower(), f"Unexpected response: {content}"
            assert "direct" in content.lower(), f"Expected 'DIRECT' in response: {content}"

            # Verify usage data exists
            assert "prompt_eval_count" in data or "eval_count" in data, \
                "Missing token usage in response"

        finally:
            client.close()

    def test_ollama_empty_response(self):
        """Test handling of empty response from Ollama."""
        client = httpx.Client(timeout=300.0)
        try:
            # Request with high num_predict but short max_tokens equivalent
            # Ollama may return empty for certain prompts
            resp = client.post(
                f"{OLLAMA_URL}/api/chat",
                json={
                    "model": "qwen2.5:3b",
                    "messages": [{"role": "user", "content": "   "}],  # Whitespace only
                    "temperature": 0,
                    "num_predict": 16,
                    "stream": False,
                },
            )
            assert resp.status_code == 200
            data = resp.json()
            content = data.get("message", {}).get("content", "")
            # The response might be empty or whitespace
            # Client should handle this gracefully
            assert isinstance(content, str), "Content should be a string"
        finally:
            client.close()

    def test_ollama_invalid_model_returns_error(self):
        """Test that invalid model returns appropriate error."""
        client = httpx.Client(timeout=10.0)
        try:
            resp = client.post(
                f"{OLLAMA_URL}/api/chat",
                json={
                    "model": "nonexistent-model-xyz",
                    "messages": [{"role": "user", "content": "Hello"}],
                    "temperature": 0.5,
                    "num_predict": 64,
                    "stream": False,
                },
            )
            # Ollama returns 400/404 for invalid model
            assert resp.status_code in [400, 404, 500], f"Expected error, got {resp.status_code}"
        finally:
            client.close()

    def test_ollama_unavailable_returns_connection_error(self):
        """Test handling when Ollama is not running."""
        # This test requires Ollama to be down, which is not typical
        # Instead, we test with a non-routable address
        client = httpx.Client(timeout=2.0)
        try:
            resp = client.post(
                "http://10.255.255.1:11434/api/chat",
                json={
                    "model": "qwen2.5:3b",
                    "messages": [{"role": "user", "content": "test"}],
                    "temperature": 0.5,
                    "num_predict": 64,
                },
            )
        except (httpx.ConnectError, httpx.TimeoutException):
            # Expected behavior when Ollama is unreachable
            pass
        finally:
            client.close()


@pytest.mark.integration
@pytest.mark.skipif(not BACKEND_AVAILABLE, reason="Backend not running")
class TestBackendGatewayPath:
    """Test suite for Backend AI Gateway path (with session token).

    When the extension has a backend session token, it calls the authenticated
    proxy at http://localhost:8000/api/v1/ai/chat/completions

    Request format (OpenAI-compatible):
    {
        "model": "qwen2.5:3b",
        "messages": [...],
        "temperature": 0.3,
        "max_tokens": 4096,
        "stream": false
    }

    Response format (OpenAI-compatible):
    {
        "id": "chatcmpl-...",
        "choices": [{"message": {"content": "..."}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": N, "completion_tokens": M, "total_tokens": N+M}
    }
    """

    def test_proxy_requires_authentication(self):
        """Test that the proxy endpoint requires a valid bearer token."""
        client = httpx.Client(timeout=10.0)
        try:
            resp = client.post(
                f"{BASE_URL}/api/v1/ai/chat/completions",
                json={
                    "model": "qwen2.5:3b",
                    "messages": [{"role": "user", "content": "Reply with OK"}],
                    "temperature": 0,
                    "max_tokens": 32,
                    "stream": False,
                },
            )
            assert resp.status_code == 401, f"Expected 401, got {resp.status_code}"
            data = resp.json()
            assert "detail" in data, "Response should include error detail"
        finally:
            client.close()

    def test_proxy_rejects_invalid_token(self):
        """Test that invalid tokens are rejected."""
        client = httpx.Client(timeout=10.0)
        try:
            resp = client.post(
                f"{BASE_URL}/api/v1/ai/chat/completions",
                headers={"Authorization": "Bearer invalid-token-12345"},
                json={
                    "model": "qwen2.5:3b",
                    "messages": [{"role": "user", "content": "Reply with OK"}],
                    "temperature": 0,
                    "max_tokens": 32,
                    "stream": False,
                },
            )
            assert resp.status_code == 401, f"Expected 401, got {resp.status_code}"
        finally:
            client.close()

    def test_proxy_rejects_expired_token(self):
        """Test that expired tokens are rejected."""
        # Create an expired token with test SECRET_KEY
        import jwt
        from datetime import datetime, timedelta, timezone

        expired_token = jwt.encode(
            {
                "sub": "999",
                "type": "access",
                "iat": datetime.now(timezone.utc) - timedelta(minutes=35),
                "exp": datetime.now(timezone.utc) - timedelta(minutes=1),
                "jti": "expired-token-test",
                "tv": 1,
            },
            os.environ.get(
                "SECRET_KEY", "test-only-secret-key-not-for-any-deployment-0123456789"
            ),
            algorithm="HS256",
        )

        client = httpx.Client(timeout=10.0)
        try:
            resp = client.post(
                f"{BASE_URL}/api/v1/ai/chat/completions",
                headers={"Authorization": f"Bearer {expired_token}"},
                json={
                    "model": "qwen2.5:3b",
                    "messages": [{"role": "user", "content": "Reply with OK"}],
                    "temperature": 0,
                    "max_tokens": 32,
                    "stream": False,
                },
            )
            assert resp.status_code == 401, f"Expected 401 for expired token, got {resp.status_code}"
        finally:
            client.close()

    @skip_if_no_backend("Backend not running")
    def test_proxy_success_with_valid_token(self, auth_token):
        """Test successful generation via backend proxy with valid authentication."""
        client = httpx.Client(timeout=300.0)
        try:
            resp = client.post(
                f"{BASE_URL}/api/v1/ai/chat/completions",
                headers=auth_token,
                json={
                    "model": "qwen2.5:3b",
                    "messages": [{"role": "user", "content": "Reply with exactly: PONG_GATEWAY"}],
                    "temperature": 0,
                    "max_tokens": 64,
                    "stream": False,
                },
            )
            assert resp.status_code == 200, f"Request failed: {resp.status_code} - {resp.text}"

            # Parse OpenAI-compatible response
            data = resp.json()
            content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
            assert "pong" in content.lower(), f"Unexpected response: {content}"
            assert "gateway" in content.lower(), f"Expected 'GATEWAY' in response: {content}"

            # Verify usage data exists (OpenAI format)
            usage = data.get("usage", {})
            assert "prompt_tokens" in usage or "total_tokens" in usage, \
                "Missing token usage in OpenAI response"

        finally:
            client.close()

    def test_proxy_rejects_disabled_user(self, unauthenticated_client):
        """Test that disabled users cannot use the proxy."""
        # To test this, we'd need to disable a user in the database
        # For now, this is a placeholder for the test pattern
        pytest.skip("Requires database modification to disable a user")

    def test_proxy_rejects_untrusted_upstream_host(self, auth_token, monkeypatch):
        """Test that requests to untrusted hosts are rejected."""
        # This test requires monkeypatching settings.AI_BASE_URL
        # For live testing, we rely on the unit tests
        pytest.skip("Requires monkeypatching settings")

    def test_models_endpoint_requires_auth(self):
        """Test that /models endpoint requires authentication."""
        client = httpx.Client(timeout=10.0)
        try:
            resp = client.get(f"{BASE_URL}/api/v1/ai/models")
            assert resp.status_code == 401, f"Expected 401 for unauthenticated /models, got {resp.status_code}"
        finally:
            client.close()

    @skip_if_no_backend("Backend not running")
    def test_models_endpoint_with_auth(self, auth_token):
        """Test that /models endpoint returns models when authenticated."""
        client = httpx.Client(timeout=10.0)
        try:
            resp = client.get(
                f"{BASE_URL}/api/v1/ai/models",
                headers=auth_token,
            )
            assert resp.status_code == 200, f"Request failed: {resp.status_code} - {resp.text}"
            data = resp.json()
            assert "provider" in data, "Response should include provider"
            assert "models" in data, "Response should include models list"
        finally:
            client.close()

    def test_status_endpoint_requires_auth(self):
        """Test that /status endpoint requires authentication."""
        client = httpx.Client(timeout=10.0)
        try:
            resp = client.get(f"{BASE_URL}/api/v1/ai/status")
            assert resp.status_code == 401, f"Expected 401, got {resp.status_code}"
        finally:
            client.close()

    @skip_if_no_backend("Backend not running")
    def test_status_endpoint_with_auth(self, auth_token):
        """Test that /status endpoint returns status when authenticated."""
        client = httpx.Client(timeout=10.0)
        try:
            resp = client.get(
                f"{BASE_URL}/api/v1/ai/status",
                headers=auth_token,
            )
            assert resp.status_code == 200, f"Request failed: {resp.status_code}"
            data = resp.json()
            assert "configured" in data, "Response should include configured status"
        finally:
            client.close()


@pytest.mark.integration
@pytest.mark.skipif(not BACKEND_AVAILABLE, reason="Backend not running")
class TestAIResponseFormats:
    """Test suite for verifying correct response format parsing."""

    def test_ollama_native_response_parsing(self):
        """Verify Ollama native response structure."""
        client = httpx.Client(timeout=300.0)
        try:
            resp = client.post(
                f"{OLLAMA_URL}/api/chat",
                json={
                    "model": "qwen2.5:3b",
                    "messages": [{"role": "user", "content": "Test response format"}],
                    "temperature": 0,
                    "num_predict": 32,
                    "stream": False,
                },
            )
            assert resp.status_code == 200
            data = resp.json()

            # Native Ollama format
            assert "message" in data, "Missing 'message' in native response"
            assert "role" in data["message"], "Missing 'role' in message"
            assert "content" in data["message"], "Missing 'content' in message"

            # Usage indicators
            prompt_count = data.get("prompt_eval_count", 0)
            eval_count = data.get("eval_count", 0)
            total = data.get("total_duration", 0)
            assert isinstance(prompt_count, int), "prompt_eval_count should be int"
            assert isinstance(eval_count, int), "eval_count should be int"

        finally:
            client.close()

    def test_openai_compatible_response_parsing(self, auth_token):
        """Verify OpenAI-compatible response from backend proxy."""
        client = httpx.Client(timeout=300.0)
        try:
            resp = client.post(
                f"{BASE_URL}/api/v1/ai/chat/completions",
                headers=auth_token,
                json={
                    "model": "qwen2.5:3b",
                    "messages": [{"role": "user", "content": "Test response format"}],
                    "temperature": 0,
                    "max_tokens": 32,
                    "stream": False,
                },
            )
            assert resp.status_code == 200
            data = resp.json()

            # OpenAI format
            assert "choices" in data, "Missing 'choices' in OpenAI response"
            assert len(data["choices"]) > 0, "choices should not be empty"

            choice = data["choices"][0]
            assert "message" in choice, "Missing 'message' in choice"
            assert "content" in choice["message"], "Missing 'content' in message"
            assert "finish_reason" in choice, "Missing 'finish_reason'"

            # Usage data
            usage = data.get("usage", {})
            assert "prompt_tokens" in usage, "Missing 'prompt_tokens' in usage"
            assert "completion_tokens" in usage, "Missing 'completion_tokens' in usage"
            assert "total_tokens" in usage, "Missing 'total_tokens' in usage"

        finally:
            client.close()


@pytest.mark.integration
@pytest.mark.skipif(not BACKEND_AVAILABLE, reason="Backend not running")
class TestEdgeCases:
    """Test suite for edge cases and error handling."""

    def test_proxy_timeout_handling(self, auth_token):
        """Test that timeouts are handled gracefully."""
        # This test uses a large message set that might timeout
        client = httpx.Client(timeout=5.0)
        try:
            long_prompt = "x" * 65000  # Exceeds max body size
            resp = client.post(
                f"{BASE_URL}/api/v1/ai/chat/completions",
                headers=auth_token,
                json={
                    "model": "qwen2.5:3b",
                    "messages": [{"role": "user", "content": long_prompt}],
                    "temperature": 0.5,
                    "max_tokens": 128,
                    "stream": False,
                },
            )
            # Should reject oversized request
            assert resp.status_code in [400, 413, 422], \
                f"Expected error for oversized body, got {resp.status_code}"
        except (httpx.TimeoutException, httpx.ConnectError):
            # Timeout is acceptable behavior
            pass
        finally:
            client.close()

    def test_proxy_malformed_request(self, auth_token):
        """Test handling of malformed request body."""
        client = httpx.Client(timeout=10.0)
        try:
            resp = client.post(
                f"{BASE_URL}/api/v1/ai/chat/completions",
                content="not valid json",
                headers={**auth_token, "Content-Type": "application/json"},
            )
            assert resp.status_code in [400, 422], "Malformed JSON should return 400/422"
        finally:
            client.close()

    def test_proxy_missing_required_fields(self, auth_token):
        """Test that missing required fields are rejected."""
        client = httpx.Client(timeout=10.0)
        try:
            # Missing 'model' field
            resp = client.post(
                f"{BASE_URL}/api/v1/ai/chat/completions",
                headers=auth_token,
                json={
                    "messages": [{"role": "user", "content": "Hello"}],
                    "temperature": 0.5,
                },
            )
            assert resp.status_code in [400, 422], \
                f"Missing model should return error, got {resp.status_code}"
        finally:
            client.close()


@pytest.mark.integration
@skip_if_no_backend("Backend not running")
def test_full_flow_integration(auth_token):
    """End-to-end test of the complete AI flow.

    This test verifies:
    1. User registration and token generation works
    2. Backend proxy authenticates and forwards requests
    3. Response is in the correct format
    4. Token usage is tracked
    """
    results = {"passed": 0, "failed": 0, "errors": []}

    # Test 1: Direct Ollama call
    try:
        client = httpx.Client(timeout=300.0)
        resp = client.post(
            f"{OLLAMA_URL}/api/chat",
            json={
                "model": "qwen2.5:3b",
                "messages": [{"role": "user", "content": "Reply with INTEGRATION_TEST_PASS"}],
                "temperature": 0,
                "num_predict": 64,
                "stream": False,
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        content = data.get("message", {}).get("content", "")
        assert "integration_test_pass" in content.lower(), \
            f"Direct Ollama: unexpected response '{content}'"
        results["passed"] += 1
        client.close()
    except Exception as e:
        results["failed"] += 1
        results["errors"].append(f"Direct Ollama: {e}")

    # Test 2: Backend proxy call with token
    try:
        client = httpx.Client(timeout=300.0)
        resp = client.post(
            f"{BASE_URL}/api/v1/ai/chat/completions",
            headers=auth_token,
            json={
                "model": "qwen2.5:3b",
                "messages": [{"role": "user", "content": "Reply with INTEGRATION_TEST_GATEWAY"}],
                "temperature": 0,
                "max_tokens": 64,
                "stream": False,
            },
        )
        assert resp.status_code == 200, f"Proxy request failed: {resp.status_code}"
        data = resp.json()
        content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
        assert "integration_test_gateway" in content.lower(), \
            f"Gateway: unexpected response '{content}'"
        usage = data.get("usage", {})
        assert usage.get("total_tokens", 0) > 0, "Missing token usage"
        results["passed"] += 1
        client.close()
    except Exception as e:
        results["failed"] += 1
        results["errors"].append(f"Backend Gateway: {e}")

    # Test 3: Models endpoint
    try:
        client = httpx.Client(timeout=10.0)
        resp = client.get(f"{BASE_URL}/api/v1/ai/models", headers=auth_token)
        assert resp.status_code == 200
        data = resp.json()
        assert "models" in data
        results["passed"] += 1
        client.close()
    except Exception as e:
        results["failed"] += 1
        results["errors"].append(f"Models endpoint: {e}")

    assert results["failed"] == 0, \
        f"Integration test failures: {results['errors']}"