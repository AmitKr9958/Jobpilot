"""Frontend ↔ backend integration audit for JobPilot Pro.

Statistically compares every API path referenced by the frontend source against
the live backend OpenAPI contract, then probes representative endpoints for
authentication behaviour.  Read-only: no data is mutated.

Output: tmp/audit/integration_audit.json (+ console summary).
Exit code 0 when no frontend call references a missing backend route.
"""

from __future__ import annotations

import json
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FRONTEND_SRC = ROOT / "frontend" / "src"
API = "http://127.0.0.1:8000"
OUT = ROOT / "tmp" / "audit"
OUT.mkdir(parents=True, exist_ok=True)

CALL_RE = re.compile(r"""["'`](/api/v1/[^"'`\s]*)["'`]""")
TEMPLATE_RE = re.compile(r"\$\{[^}]+\}")


def normalize(path: str) -> str:
    path = TEMPLATE_RE.sub("{}", path)
    path = re.sub(r"\?.*$", "", path)
    path = re.sub(r"\{[^}]+\}", "{}", path)
    return path.rstrip("/") or "/"


def main() -> int:
    with urllib.request.urlopen(f"{API}/openapi.json", timeout=30) as fh:
        doc = json.load(fh)
    backend_paths = {normalize(p): p for p in doc["paths"]}

    calls: dict[str, list[str]] = {}
    for file in FRONTEND_SRC.rglob("*"):
        if file.suffix not in {".ts", ".tsx"} or not file.is_file():
            continue
        text = file.read_text(encoding="utf-8", errors="ignore")
        for raw in CALL_RE.findall(text):
            calls.setdefault(normalize(raw), []).append(str(file.relative_to(ROOT)))

    missing = sorted(p for p in calls if p not in backend_paths)
    used = sorted(p for p in calls if p in backend_paths)
    unused = sorted(p for p in backend_paths if p not in calls)

    # Authentication probes (read-only endpoints only)
    probes = {}
    for path in ["/api/v1/users/me", "/api/v1/jobs", "/api/v1/applications", "/api/v1/saved-jobs", "/api/v1/analytics/dashboard"]:
        req = urllib.request.Request(f"{API}{path}", method="GET")
        try:
            urllib.request.urlopen(req, timeout=10)
            probes[path] = "unexpected 2xx without auth"
        except urllib.error.HTTPError as exc:
            probes[path] = exc.code
        except Exception as exc:  # noqa: BLE001
            probes[path] = f"error: {exc}"

    health = {}
    for path in ["/api/v1/health", "/api/v1/ready", "/health"]:
        try:
            with urllib.request.urlopen(f"{API}{path}", timeout=10) as resp:
                health[path] = resp.status
        except urllib.error.HTTPError as exc:
            health[path] = exc.code
        except Exception as exc:  # noqa: BLE001
            health[path] = f"error: {exc}"

    report = {
        "backend_path_count": len(backend_paths),
        "frontend_referenced_path_count": len(calls),
        "missing_backend_routes": missing,
        "missing_detail": {p: sorted(set(files)) for p, files in ((p, calls[p]) for p in missing)},
        "unauthenticated_probe_status": probes,
        "health_contract": health,
        "backend_routes_not_referenced_by_web_ui": unused,
    }
    (OUT / "integration_audit.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(f"backend routes: {len(backend_paths)}")
    print(f"frontend-referenced routes: {len(calls)} matched={len(used)} missing={len(missing)}")
    if missing:
        print("MISSING BACKEND ROUTES:")
        for p in missing:
            print("  -", p, "referenced by", sorted(set(calls[p]))[:3])
    print("unauthenticated probes:", probes)
    print("health contract:", health)
    print(f"wrote {OUT / 'integration_audit.json'}")
    return 0 if not missing else 1


if __name__ == "__main__":
    sys.exit(main())
