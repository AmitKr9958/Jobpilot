"""Live ATS compatibility matrix.

Boots a disposable local stack (SQLite backend + Node browser service), queues one
public posting per source, and opens each through the same API the agent uses.
Records what the browser actually saw: title, CAPTCHA/login wall, field count.

Nothing is filled and nothing is submitted. Results: tmp/ats-matrix/results.json

Usage:
    backend\\.venv\\Scripts\\python.exe scripts\\ats_matrix.py
"""

from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = ROOT / "backend" / ".venv" / "Scripts" / "python.exe"
OUT_DIR = ROOT / "tmp" / "ats-matrix"

URLS = [
    # only public postings; no login, no scraping, no submission
    "https://jobs.ashbyhq.com/techtorch/dfe148dd-a5c9-4588-9ddf-2302865c729c/application",
    "https://job-boards.greenhouse.io/godaddy/jobs/8035969003",
    "https://boards.greenhouse.io/gitlab/jobs/7451697",
]


def wait(url: str, label: str, tries: int = 90) -> None:
    for _ in range(tries):
        try:
            urllib.request.urlopen(url, timeout=2).read()
            print(f"  {label} up")
            return
        except Exception:
            time.sleep(1)
    raise SystemExit(f"{label} did not start")


def call(method: str, path: str, token: str, payload: dict | None = None) -> dict:
    data = json.dumps(payload).encode() if payload is not None else (b"{}" if method == "POST" else None)
    request = urllib.request.Request(f"http://127.0.0.1:8000{path}", data=data, method=method)
    request.add_header("Content-Type", "application/json")
    request.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(request, timeout=180) as response:
        return json.loads(response.read().decode() or "{}")


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    db = ROOT / "backend" / "tmp" / "ats_matrix.db"
    if db.exists():
        db.unlink()

    env = dict(os.environ)
    env.update(
        {
            "DATABASE_URL": "sqlite+aiosqlite:///./tmp/ats_matrix.db",
            "CREATE_ALL_ON_START": "true",
            "ENVIRONMENT": "test",
            "SECRET_KEY": "ats-matrix-local-secret-key-0123456789",
            "JOBPILOT_BROWSER_URL": "http://127.0.0.1:8791",
        }
    )
    browser = subprocess.Popen(
        ["node", "agent/browser-service.mjs"],
        cwd=ROOT,
        env={**os.environ, "PORT": "8791", "HEADLESS": "true"},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    backend = subprocess.Popen(
        [str(PY), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000"],
        cwd=ROOT / "backend",
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    rows = []
    try:
        wait("http://127.0.0.1:8791/health", "browser service")
        wait("http://127.0.0.1:8000/api/v1/health", "backend")

        email = f"ats-{uuid.uuid4().hex[:8]}@example.com"
        request = urllib.request.Request(
            "http://127.0.0.1:8000/api/v1/auth/register",
            data=json.dumps({"email": email, "password": "StrongPass123", "full_name": "ATS Matrix"}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        token = json.loads(urllib.request.urlopen(request, timeout=15).read())["access_token"]

        for url in URLS:
            row: dict = {"url": url}
            try:
                queued = call("POST", "/api/v1/links/queue", token, {"text": url})
                row["portal"] = next(iter(queued.get("by_portal") or {}), "unknown")
                items = call("GET", "/api/v1/agent/assisted/queue", token)["items"]
                item = next((i for i in items if url.split("?")[0] in i["url"]), items[-1])
                opened = call("POST", f"/api/v1/agent/assisted/items/{item['id']}/open", token)
                page = opened.get("page") or {}
                row.update(
                    reachable=True,
                    title=(page.get("title") or "")[:80],
                    captcha=bool(page.get("captcha_detected")),
                    login=bool(page.get("login_required")),
                    fields=len(page.get("fields") or []),
                    status=opened.get("status") or opened.get("item", {}).get("status"),
                )
            except Exception as exc:  # noqa: BLE001 - a matrix row must record failures
                row.update(reachable=False, error=f"{type(exc).__name__}: {exc}"[:200])
            rows.append(row)
            print(f"  {row.get('portal', '?'):12} {row.get('title', row.get('error', ''))[:48]:48} "
                  f"reachable={row.get('reachable')} "
                  f"fields={row.get('fields', 0)} captcha={row.get('captcha')} login={row.get('login')}")

        (OUT_DIR / "results.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
        print(f"\nwrote {OUT_DIR / 'results.json'}")
        return 0 if any(r.get("reachable") for r in rows) else 1
    finally:
        for proc in (backend, browser):
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except Exception:
                proc.kill()


if __name__ == "__main__":
    raise SystemExit(main())
