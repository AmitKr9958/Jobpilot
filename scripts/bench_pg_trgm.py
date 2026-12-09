"""Benchmark pg_trgm indexes on a disposable database (local only)."""
from __future__ import annotations

import json
import os
import re
import statistics
import subprocess
import sys
import time
from pathlib import Path

import psycopg2
from psycopg2.extensions import ISOLATION_LEVEL_AUTOCOMMIT

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
VENV_PY = BACKEND / ".venv" / "Scripts" / "python.exe"
TEST_DB = "jobpilot_validation_trgm"


def base_url() -> str:
    for line in (BACKEND / ".env").read_text(encoding="utf-8").splitlines():
        if line.startswith("DATABASE_URL="):
            url = line.split("=", 1)[1].strip().strip('"')
            return re.sub(r"\+psycopg2", "", url)
    raise SystemExit("DATABASE_URL not found")


def url_for_db(url: str, db: str) -> str:
    return re.sub(r"/[^/?]+(\?.*)?$", f"/{db}", url)


def connect(url: str):
    conn = psycopg2.connect(url)
    conn.set_isolation_level(ISOLATION_LEVEL_AUTOCOMMIT)
    return conn


def alembic(url: str, *args: str) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["DATABASE_URL"] = url.replace("postgresql:", "postgresql+psycopg2:", 1)
    env["ENVIRONMENT"] = "development"
    return subprocess.run(
        [str(VENV_PY), "-m", "alembic", *args],
        cwd=str(BACKEND),
        env=env,
        capture_output=True,
        text=True,
    )


def seed(conn) -> None:
    with conn.cursor() as cur:
        cur.execute("TRUNCATE jobs RESTART IDENTITY CASCADE")
        cur.execute(
            """
            INSERT INTO jobs (source, title, url, company_id, location, job_description,
                              remote_allowed, job_status, source_reviewed, is_deleted, created_at, updated_at)
            SELECT
              'bench',
              CASE WHEN i % 7 = 0 THEN 'Senior Power BI Developer ' || i
                   ELSE 'Backend Engineer ' || i END,
              'https://bench.example.com/job/' || i,
              NULL,
              CASE WHEN i % 3 = 0 THEN 'Noida, India' ELSE 'Remote' END,
              CASE WHEN i % 7 = 0 THEN 'DAX SQL Power BI dashboard semantic model ' || i
                   ELSE 'Python API services database testing ' || i END,
              false, 'active', false, false, now(), now()
            FROM generate_series(1, 5000) AS s(i)
            """
        )
        conn.commit()


def bench(conn, loops: int = 20) -> dict:
    sql = "SELECT count(*) FROM jobs WHERE title ILIKE '%Power BI%'"
    times = []
    count = 0
    with conn.cursor() as cur:
        for _ in range(loops):
            t0 = time.perf_counter()
            cur.execute(sql)
            count = cur.fetchone()[0]
            times.append((time.perf_counter() - t0) * 1000)
        cur.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql)
        plan = cur.fetchone()[0][0]
    conn.commit()
    node = plan["Plan"]
    plan_type = node.get("Node Type")
    return {
        "count": count,
        "median_ms": round(statistics.median(times), 3),
        "p95_ms": round(sorted(times)[int(len(times) * 0.95) - 1], 3),
        "plan": plan_type,
        "index": node.get("Index Name"),
    }


def main() -> None:
    url = base_url()
    admin = connect(url_for_db(url, "postgres"))
    try:
        admin.cursor().execute(f'DROP DATABASE IF EXISTS "{TEST_DB}"')
        admin.cursor().execute(f'CREATE DATABASE "{TEST_DB}"')
    finally:
        admin.close()
    test_url = url_for_db(url, TEST_DB)

    results: dict = {"database": TEST_DB}
    r = alembic(test_url, "upgrade", "e3f7a9c1b204")
    results["upgrade_old_head"] = r.returncode == 0
    if r.returncode != 0:
        results["error"] = r.stderr[-800:]
        print(json.dumps(results, indent=2))
        return

    conn = connect(test_url)
    try:
        seed(conn)
        results["before"] = bench(conn)
    finally:
        conn.close()

    r = alembic(test_url, "upgrade", "head")
    results["upgrade_head"] = r.returncode == 0
    if r.returncode != 0:
        results["error"] = r.stderr[-800:]
        print(json.dumps(results, indent=2))
        return

    conn = connect(test_url)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT indexname FROM pg_indexes WHERE tablename='jobs' AND indexname LIKE '%trgm%'"
            )
            results["trgm_indexes"] = [row[0] for row in cur.fetchall()]
        results["after"] = bench(conn)
    finally:
        conn.close()

    r = alembic(test_url, "downgrade", "-1")
    results["downgrade"] = r.returncode == 0
    conn = connect(test_url)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM pg_indexes WHERE tablename IN ('jobs','companies') "
                "AND indexname LIKE '%trgm%'"
            )
            results["indexes_after_downgrade"] = cur.fetchone()[0]
    finally:
        conn.close()

    r = alembic(test_url, "upgrade", "head")
    results["reupgrade"] = r.returncode == 0

    before, after = results.get("before", {}), results.get("after", {})
    if before.get("median_ms") and after.get("median_ms"):
        results["median_speedup"] = round(before["median_ms"] / after["median_ms"], 2)
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
