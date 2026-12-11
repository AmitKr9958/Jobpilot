"""Live multi-provider AI config acceptance against the running backend (3.5.0)."""
from __future__ import annotations

import json
import time
import urllib.request
import urllib.error

BASE = "http://127.0.0.1:8010"


def call(method: str, path: str, body=None, token=None, timeout=30):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"{BASE}{path}", data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode() or "{}"
            return resp.status, json.loads(raw) if raw.strip().startswith(("{", "[")) else raw
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode() or "{}"
        try:
            return exc.code, json.loads(raw)
        except ValueError:
            return exc.code, raw


def main() -> None:
    results = []

    def check(name, ok, detail=""):
        results.append((name, ok, str(detail)[:300]))
        print(f"[{'PASS' if ok else 'FAIL'}] {name} :: {str(detail)[:200]}")

    email = f"cfg.{int(time.time()*1000)}@example.com"
    status, reg = call("POST", "/api/v1/auth/register", {"email": email, "password": "StrongPass123", "full_name": "Config User"})
    check("register", status == 201, status)
    token = reg["access_token"]

    status, prov = call("GET", "/api/v1/ai/config", token=token)
    check("default_ollama_provider", status == 200 and len(prov["providers"]) == 1, [p["provider_id"] for p in prov.get("providers", [])])

    status, ds = call("POST", "/api/v1/ai/config", {
        "provider_id": "deepseek", "name": "DeepSeek A", "kind": "openai",
        "base_url": "https://api.deepseek.com/v1", "api_key": "sk-deepseek-secret-AAA111",
        "default_model": "deepseek-chat",
    }, token)
    check("create_deepseek", status == 201 and ds.get("api_key_configured"), status)
    mask = ds.get("api_key_masked", "")
    check("key_masked", mask == "•" * 8 and "A111" not in mask, mask)

    status, orr = call("POST", "/api/v1/ai/config", {
        "provider_id": "openrouter", "name": "OpenRouter B", "kind": "openai",
        "base_url": "https://openrouter.ai/api/v1", "api_key": "sk-or-different-key-BBB222",
        "default_model": "google/gemma-2-9b-it:free",
    }, token)
    check("create_openrouter", status == 201, status)
    check(
        "independent_keys",
        ds["id"] != orr["id"]
        and ds.get("api_key_masked") == orr.get("api_key_masked") == "•" * 8
        and orr.get("api_key_configured") is True,
        f'{ds["api_key_masked"]} vs {orr["api_key_masked"]}',
    )

    status, rules = call("PUT", "/api/v1/ai/config/routing/rules", [
        {"task": "resume_tailoring", "provider_config_id": ds["id"], "model": "deepseek-chat"},
        {"task": "cover_letter", "provider_config_id": orr["id"], "model": "google/gemma-2-9b-it:free",
         "fallback_provider_config_id": ds["id"], "fallback_model": "deepseek-chat"},
    ], token)
    route_map = {r["task"]: r for r in rules.get("routes", [])} if status == 200 else {}
    check("per_task_routing", status == 200 and route_map.get("resume_tailoring", {}).get("model") == "deepseek-chat", route_map.get("resume_tailoring"))
    check("fallback_configured", route_map.get("cover_letter", {}).get("fallback_model") == "deepseek-chat", route_map.get("cover_letter"))

    status, listing = call("GET", "/api/v1/ai/config", token=token)
    blob = json.dumps(listing)
    check("no_key_leak", "sk-deepseek-secret-AAA111" not in blob and "sk-or-different-key-BBB222" not in blob, "secrets absent from API response")
    check("provider_count", len(listing["providers"]) == 3, len(listing["providers"]))

    status, dflt = call("POST", f'/api/v1/ai/config/{orr["id"]}/default', token=token)
    check("switch_default", status == 200 and dflt.get("is_default"), status)

    status, listing2 = call("GET", "/api/v1/ai/config", token=token)
    defaults = [p for p in listing2["providers"] if p["is_default"]]
    check("single_default", len(defaults) == 1 and defaults[0]["provider_id"] == "openrouter", [p["provider_id"] for p in defaults])

    status, bad = call("POST", "/api/v1/ai/config", {
        "provider_id": "evil", "name": "Evil", "kind": "openai",
        "base_url": "https://169.254.169.254/latest", "api_key": "x", "default_model": "m",
    }, token)
    check("ssrf_blocked", status == 422, f"{status} {bad}")

    status, bad2 = call("POST", "/api/v1/ai/config", {
        "provider_id": "evil2", "name": "Evil", "kind": "openai",
        "base_url": "http://api.example.com/v1", "api_key": "x", "default_model": "m",
    }, token)
    check("http_remote_blocked", status == 422, f"{status} {bad2}")

    # Ollama local connectivity test (free, no key)
    status, ollama_list = call("GET", "/api/v1/ai/config", token=token)
    ollama = next(p for p in ollama_list["providers"] if p["provider_id"] == "ollama")
    status, tested = call("POST", f'/api/v1/ai/config/{ollama["id"]}/test', {"prompt": "Reply with exactly: OK"}, token, timeout=360)
    check("ollama_connection_test", status == 200, f"{status} {str(tested)[:120]}")

    status, disc = call("POST", f'/api/v1/ai/config/{ollama["id"]}/discover', token=token, timeout=60)
    check("ollama_model_discovery", status == 200 and disc.get("ok"), str(disc)[:150])

    status, deletion = call("DELETE", f'/api/v1/ai/config/{orr["id"]}', token=token)
    check("delete_provider", status == 204, status)
    status, after = call("GET", "/api/v1/ai/config", token=token)
    status2, after_routes = call("GET", "/api/v1/ai/config/routing/rules", token=token)
    check("routes_cleaned", all(r["provider_config_id"] != orr["id"] for r in after_routes.get("routes", [])), f"providers={len(after['providers'])} routes={after_routes.get('routes')}")

    # Cross-user isolation
    email2 = f"cfg2.{int(time.time()*1000)}@example.com"
    _, reg2 = call("POST", "/api/v1/auth/register", {"email": email2, "password": "StrongPass123", "full_name": "Other"})
    status, _ = call("DELETE", f'/api/v1/ai/config/{ds["id"]}', token=reg2["access_token"])
    check("cross_user_delete_blocked", status == 404, status)

    failed = [r for r in results if not r[1]]
    print(f"\nSUMMARY passed={len(results)-len(failed)} failed={len(failed)} total={len(results)}")
    with open("tmp/ai-provider-live.json", "w", encoding="utf-8") as fh:
        json.dump([{"name": n, "ok": ok, "detail": d} for n, ok, d in results], fh, indent=2)


if __name__ == "__main__":
    main()
