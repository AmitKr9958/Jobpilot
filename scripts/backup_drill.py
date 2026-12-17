"""Backup / restore drill for the local SQLite deployment.

Proves the documented recovery story instead of describing it:

1. start the backend on a disposable SQLite file and create real data (a user);
2. stop the backend and copy the database as a backup;
3. delete the live database (simulated loss);
4. restore the backup;
5. reopen the file with SQLite and verify the schema and the row survived.

Exit code 0 = drill passed. Artifacts stay under tmp/backup-drill/.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import time
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = ROOT / "backend" / ".venv" / "Scripts" / "python.exe"
WORK = ROOT / "tmp" / "backup-drill"
DB = ROOT / "backend" / "tmp" / "backup_drill.db"
BACKUP = WORK / "backup_drill.db.bak"


def wait(url: str, tries: int = 60) -> None:
    for _ in range(tries):
        try:
            urllib.request.urlopen(url, timeout=2).read()
            return
        except Exception:
            time.sleep(1)
    raise SystemExit("backend did not start")


def table_count(path: Path) -> tuple[int, int]:
    conn = sqlite3.connect(path)
    try:
        tables = conn.execute(
            "select count(*) from sqlite_master where type='table' and name not like 'sqlite_%'"
        ).fetchone()[0]
        users = conn.execute("select count(*) from users").fetchone()[0]
        return tables, users
    finally:
        conn.close()


def main() -> int:
    WORK.mkdir(parents=True, exist_ok=True)
    if DB.exists():
        DB.unlink()
    if BACKUP.exists():
        BACKUP.unlink()

    env = dict(os.environ)
    env.update(
        {
            "DATABASE_URL": "sqlite+aiosqlite:///./tmp/backup_drill.db",
            "CREATE_ALL_ON_START": "true",
            "ENVIRONMENT": "test",
            "SECRET_KEY": "backup-drill-local-secret-key-0123456789",
        }
    )
    backend = subprocess.Popen(
        [str(PY), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000"],
        cwd=ROOT / "backend",
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        wait("http://127.0.0.1:8000/api/v1/health")
        email = f"backup-{uuid.uuid4().hex[:8]}@example.com"
        request = urllib.request.Request(
            "http://127.0.0.1:8000/api/v1/auth/register",
            data=json.dumps({"email": email, "password": "StrongPass123", "full_name": "Backup Drill"}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        urllib.request.urlopen(request, timeout=15).read()
        print(f"  seeded user {email}")
    finally:
        backend.terminate()
        backend.wait(timeout=20)

    before = table_count(DB)
    shutil.copy2(DB, BACKUP)
    DB.unlink()
    restored = not DB.exists()
    shutil.copy2(BACKUP, DB)
    after = table_count(DB)

    ok = before == after and after[1] >= 1 and restored
    print(f"  tables/users before={before} after restore={after}")
    print(f"  backup={BACKUP} ({BACKUP.stat().st_size} bytes)")
    print("  RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
