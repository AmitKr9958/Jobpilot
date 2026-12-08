"""Targeted probes: profile read path, token validation, CORS on the hosted API."""
from __future__ import annotations

import json
import os
import uuid

import httpx

BASE = os.environ.get("HOSTED_API", "https://jobpilot-pro-api-staging.onrender.com").rstrip("/")
c = httpx.Client(base_url=BASE, timeout=45.0, follow_redirects=True)

tag = uuid.uuid4().hex[:8]
email = f"qa.pt.{tag}@example.com"
pw = "Str0ng-QA-Pass-9x!"
r = c.post("/api/v1/auth/register",
           json={"email": email, "password": pw, "full_name": "Probe User"})
print("register:", r.status_code, r.text[:300])
reg = r.json()
uid = reg["user"]["id"]
print("user id:", uid, "| full_name in response:", reg["user"].get("full_name"))
tok = reg["access_token"]
H = {"Authorization": f"Bearer {tok}"}

for path in [f"/api/v1/users/{uid}/me", f"/api/v1/users/me", f"/api/v1/users/{uid}",
             f"/api/v1/users/{uid}/me/profile", "/api/v1/users/me/profile",
             "/api/v1/analytics/dashboard", "/api/v1/ai/status", "/api/v1/ai/models"]:
    r = c.get(path, headers=H)
    print(f"GET {path:40s} -> {r.status_code} {r.text[:120]}")

print("\n--- token validation ---")
for label, hdr in [("tampered", "Bearer not.a.jwt"), ("empty", ""),
                   ("missing", None), ("other-user-id", None)]:
    headers = {"Authorization": hdr} if hdr is not None else {}
    path = f"/api/v1/users/{uid}/me" if label != "other-user-id" else "/api/v1/users/1/me"
    r = c.get(path, headers=headers)
    print(f"{label:14s} GET {path:26s} -> {r.status_code} {r.text[:100]}")

print("\n--- profile update (full_name persistence) ---")
r = c.patch(f"/api/v1/users/{uid}/me/profile", headers=H,
            json={"full_name": "Probe User Updated"})
print("PATCH profile:", r.status_code, r.text[:200])
r = c.get(f"/api/v1/users/{uid}/me/profile", headers=H)
print("GET profile:", r.status_code, r.text[:200])

print("\n--- CORS ---")
for origin in ["https://jobpilot-pro.vercel.app", "https://evil.example.com"]:
    r = c.get("/api/v1/health", headers={"Origin": origin})
    print(f"GET origin={origin:35s} -> {r.status_code} "
          f"ACAO={r.headers.get('access-control-allow-origin')!r} "
          f"ACAC={r.headers.get('access-control-allow-credentials')!r}")
    r = c.options("/api/v1/health", headers={"Origin": origin,
                                             "Access-Control-Request-Method": "GET"})
    print(f"OPTIONS same -> {r.status_code} ACAO={r.headers.get('access-control-allow-origin')!r}")
