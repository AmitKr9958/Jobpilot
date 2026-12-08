"""Hosted (public URL) acceptance probe for JobPilot Pro.

Runs against a deployed backend and records exact PASS/FAIL for each check.
No personal data: accounts are synthetic and disposable.
"""
from __future__ import annotations

import json
import os
import sys
import time
import uuid

import httpx

BASE = os.environ.get("HOSTED_API", "").rstrip("/")
OUT = os.environ.get("QA_OUT", "qa_hosted_results.json")
TIMEOUT = 45.0

results: list[dict] = []


def check(name: str, ok: bool, detail="", status=None):
    results.append({"check": name, "result": "PASS" if ok else "FAIL",
                    "status": status, "detail": str(detail)[:400]})
    print(f"{'PASS' if ok else 'FAIL'}  {name}  [{status}] {str(detail)[:180]}")
    return ok


def main() -> int:
    if not BASE:
        print("HOSTED_API not set")
        return 2
    tag = uuid.uuid4().hex[:10]
    email = f"qa.{tag}@example.com"
    pw = "Str0ng-QA-Pass-9x!"
    c = httpx.Client(base_url=BASE, timeout=TIMEOUT, follow_redirects=True)

    # 1. health
    r = c.get("/api/v1/health")
    body = {}
    try:
        body = r.json()
    except Exception:
        pass
    check("health 200 + database ok", r.status_code == 200 and body.get("database") == "ok",
          body, r.status_code)
    check("health reports production env", body.get("environment") == "production",
          body.get("environment"), r.status_code)

    # 2. register
    r = c.post("/api/v1/auth/register",
               json={"email": email, "password": pw, "full_name": "QA Synthetic"})
    reg = r.json() if r.content else {}
    token = reg.get("access_token", "")
    user = reg.get("user", {}) or {}
    uid = user.get("id")
    check("register 201 + token", r.status_code == 201 and bool(token), r.text[:200], r.status_code)

    # 3. duplicate register must be refused
    r = c.post("/api/v1/auth/register",
               json={"email": email, "password": pw, "full_name": "QA Synthetic"})
    check("duplicate register rejected (409)", r.status_code == 409, r.text[:200], r.status_code)

    # 4. wrong password
    r = c.post("/api/v1/auth/login", data={"username": email, "password": "wrong-pass"})
    check("wrong password 401", r.status_code == 401, r.text[:200], r.status_code)

    # 5. login (OAuth2 form)
    r = c.post("/api/v1/auth/login", data={"username": email, "password": pw})
    lg = r.json() if r.content else {}
    ltoken = lg.get("access_token", "")
    check("login 200 + token", r.status_code == 200 and bool(ltoken), r.text[:200], r.status_code)

    H = {"Authorization": f"Bearer {ltoken or token}"}

    # 6. unauthenticated access refused
    r = c.get("/api/v1/applications")
    check("unauthenticated /applications 401/403", r.status_code in (401, 403), r.text[:200], r.status_code)

    # 7. authenticated self read
    r = c.get(f"/api/v1/users/{uid}/me", headers=H)
    me = r.json() if r.content else {}
    check("authenticated /users/me 200", r.status_code == 200 and me.get("email") == email,
          me.get("email"), r.status_code)

    # 8. authenticated collection reads
    for path in ["/api/v1/applications", "/api/v1/resumes", "/api/v1/jobs?limit=5",
                 "/api/v1/ai-usage/usage-today", "/api/v1/search-history/stats"]:
        r = c.get(path, headers=H)
        ok = r.status_code == 200
        payload_ok = ok and r.content and not str(r.text[:80]).lstrip().startswith('{"detail"')
        check(f"GET {path} 200 + body", bool(ok and payload_ok), r.text[:160], r.status_code)

    # 9. account isolation: second synthetic user must not read first user's record
    email2 = f"qa.{tag}.b@example.com"
    r = c.post("/api/v1/auth/register",
               json={"email": email2, "password": pw, "full_name": "QA Synthetic B"})
    t2 = (r.json() if r.content else {}).get("access_token", "")
    r2 = c.get(f"/api/v1/users/{uid}/me", headers={"Authorization": f"Bearer {t2}"})
    check("cross-account read blocked", r2.status_code in (401, 403, 404),
          r2.text[:200], r2.status_code)

    # 10. token tampering
    r = c.get(f"/api/v1/users/{uid}/me", headers={"Authorization": "Bearer not.a.jwt"})
    check("tampered token rejected", r.status_code in (401, 403), r.text[:160], r.status_code)

    # 11. CORS: frontend origin allowed, unknown origin not
    r = c.options("/api/v1/health", headers={
        "Origin": "https://jobpilot-pro.vercel.app",
        "Access-Control-Request-Method": "GET"})
    allow = r.headers.get("access-control-allow-origin", "")
    check("CORS allows deployed frontend origin", allow in ("https://jobpilot-pro.vercel.app", "*"),
          allow, r.status_code)
    r = c.options("/api/v1/health", headers={
        "Origin": "https://evil.example.com", "Access-Control-Request-Method": "GET"})
    allow2 = r.headers.get("access-control-allow-origin", "")
    check("CORS rejects unknown origin", allow2 not in ("https://evil.example.com", "*"),
          allow2, r.status_code)

    # 12. AI status (does not generate unless configured)
    r = c.get("/api/v1/ai/models", headers=H)
    check("AI models endpoint reachable", r.status_code in (200, 404, 503), r.text[:200], r.status_code)

    passed = sum(1 for x in results if x["result"] == "PASS")
    failed = len(results) - passed
    summary = {"base": BASE, "email": email, "passed": passed, "failed": failed,
               "total": len(results), "results": results,
               "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    print(f"\n{passed} passed, {failed} failed, {len(results)} total -> {OUT}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
