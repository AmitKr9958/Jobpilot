"""Deployment configuration must not silently default to a paid AI provider."""

from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]


def test_render_blueprint_defaults_ai_to_off_without_paid_provider_key():
    text = (ROOT / "render.yaml").read_text(encoding="utf-8")
    assert 'key: AI_PROVIDER\n        value: "off"' in text
    lowered = text.lower()
    for forbidden in ("groq", "ai_api_key", "api.groq.com", "openrouter", "deepseek"):
        assert forbidden not in lowered, (
            f"render.yaml must not silently configure {forbidden}; hosted AI "
            "must be an explicit, consented user/operator configuration"
        )


def test_local_default_remains_local_ollama():
    env_example = (ROOT / "backend" / ".env.example").read_text(encoding="utf-8")
    assert "AI_PROVIDER=ollama" in env_example
    assert "AI_BASE_URL=http://127.0.0.1:11434/v1" in env_example
