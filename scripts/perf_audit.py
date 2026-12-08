"""Read-only performance probe for JobPilot Pro.

Measures request latency for the critical API surface, PostgreSQL query timing
for the hot read paths, and the shipped frontend bundle size.  No data is
mutated beyond creating one throwaway measurement account.
"""

from __future__ import annotations

import json
import os
import statistics
import time
from pathlib import Path

import psycopg2
import requests

BASE = os.environ.get("JOBPILOT_PERF_BASE", "http://127.0.0.1:8000").rstrip("/")
ROOT = Path(__file__).resolve().parent.parent
DSN = "postgresql://jobpilot_test:jobpilot_test@127.0.0.1:5432/jobpilot_e2e"
SAMPLES = 15
OUT = ROOT / "tmp" / "audit"

email = f"perf.{int(time.time() * 1000)}@example.com"
password = "PerfPass!2026x"


def timed(fn):
    t0 = time.perf_counter()
    value = fn()
    return (time.perf_counter() - t0) * 1000.0, value


def summarize(name: str, samples: list[float]) -> dict:
    samples = sorted(samples)
    n = len(samples)
    return {
        "endpoint": name,
        "samples": n,
        "mean_ms": round(statistics.mean(samples), 2),
        "p50_ms": round(samples[n // 2], 2),
        "p95_ms": round(samples[min(n - 1, int(n * 0.95))], 2),
        "max_ms": round(samples[-1], 2),
    }


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    results: list[dict] = []

    reg = requests.post(
        f"{BASE}/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": "Perf Probe"},
        timeout=30,
    )
    reg.raise_for_status()
    token = reg.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    jobs = requests.get(f"{BASE}/api/v1/jobs?page=1&page_size=25", headers=headers, timeout=30).json()
    job_ids = [j["id"] for j in jobs["items"][:10]]
    job_id = job_ids[0] if job_ids else 1

    endpoints = [
        ("GET /api/v1/health", lambda: requests.get(f"{BASE}/api/v1/health", timeout=30)),
        ("GET /api/v1/jobs", lambda: requests.get(f"{BASE}/api/v1/jobs?page=1&page_size=25", headers=headers, timeout=30)),
        ("POST /api/v1/jobs/search", lambda: requests.post(f"{BASE}/api/v1/jobs/search", headers=headers, json={"keywords": "Engineer"}, timeout=30)),
        ("POST /api/v1/jobs/match/batch", lambda: requests.post(f"{BASE}/api/v1/jobs/match/batch", headers=headers, json={"job_ids": job_ids, "recompute": False}, timeout=30)),
        ("GET /api/v1/applications", lambda: requests.get(f"{BASE}/api/v1/applications?page=1&page_size=50", headers=headers, timeout=30)),
        ("GET /api/v1/saved-jobs", lambda: requests.get(f"{BASE}/api/v1/saved-jobs", headers=headers, timeout=30)),
        ("GET /api/v1/resumes", lambda: requests.get(f"{BASE}/api/v1/resumes?is_master=true", headers=headers, timeout=30)),
        ("GET /api/v1/analytics/dashboard", lambda: requests.get(f"{BASE}/api/v1/analytics/dashboard", headers=headers, timeout=30)),
        ("GET /api/v1/users/me/preferences", lambda: requests.get(f"{BASE}/api/v1/users/me/preferences", headers=headers, timeout=30)),
    ]

    # Warm-up so the first request's TLS/pool setup does not skew the samples.
    for _, call in endpoints:
        try:
            call()
        except Exception:  # noqa: BLE001
            pass

    for name, call in endpoints:
        samples: list[float] = []
        for _ in range(SAMPLES):
            ms, resp = timed(call)
            samples.append(ms)
            if getattr(resp, "status_code", 500) >= 500:
                raise SystemExit(f"{name} returned HTTP {resp.status_code}")
        results.append(summarize(name, samples))

    # PostgreSQL hot-path query timing (server-side)
    db_timings = []
    queries = {
        "jobs_list_page25": "SELECT * FROM jobs WHERE is_deleted IS NOT TRUE ORDER BY id DESC LIMIT 25",
        "application_by_user": "SELECT * FROM applications WHERE user_id=(SELECT max(id) FROM users) LIMIT 50",
        "saved_jobs_join": "SELECT s.* FROM saved_jobs s JOIN jobs j ON j.id=s.job_id LIMIT 100",
        "match_scores_by_user": "SELECT * FROM job_match_scores WHERE user_id=(SELECT max(id) FROM users) LIMIT 50",
    }
    with psycopg2.connect(DSN) as conn, conn.cursor() as cur:
        for label, sql in queries.items():
            cur.execute("EXPLAIN ANALYZE " + sql)
            plan = "\n".join(row[0] for row in cur.fetchall())
            exec_ms = None
            for line in plan.splitlines():
                if line.startswith("Execution Time:"):
                    exec_ms = float(line.split(":")[1].strip().split(" ")[0])
            db_timings.append({"query": label, "execution_ms": exec_ms})

        cur.execute("SELECT count(*) FROM jobs")
        job_count = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM users")
        user_count = cur.fetchone()[0]

    # Frontend bundle size
    static_dir = ROOT / "frontend" / ".next" / "static"
    total = 0
    js_total = 0
    for file in static_dir.rglob("*"):
        if file.is_file():
            size = file.stat().st_size
            total += size
            if file.suffix == ".js":
                js_total += size

    report = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "api_latency": results,
        "postgres_hot_path": db_timings,
        "dataset": {"jobs": job_count, "users": user_count},
        "frontend_bundle_bytes": {"all_static": total, "javascript": js_total},
        "acks": {
            "rate_limit_backend": requests.get(f"{BASE}/api/v1/health", timeout=10).json().get("rate_limit_backend"),
        },
    }
    (OUT / "perf_audit.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(f"{'endpoint':42s} {'mean':>8s} {'p50':>8s} {'p95':>8s} {'max':>8s}")
    for row in results:
        print(f"{row['endpoint']:42s} {row['mean_ms']:8.2f} {row['p50_ms']:8.2f} {row['p95_ms']:8.2f} {row['max_ms']:8.2f}")
    print("\nPostgreSQL hot paths:")
    for row in db_timings:
        print(f"  {row['query']:26s} {row['execution_ms']} ms")
    print(f"\nFrontend JS bundle: {js_total/1024:.1f} KB (all static {total/1024:.1f} KB)")
    print(f"Dataset: {job_count} jobs, {user_count} users")
    print(f"wrote {OUT / 'perf_audit.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
