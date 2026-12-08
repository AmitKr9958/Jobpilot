"""PostgreSQL 17 schema-readiness matrix (opt-in).

Requires ``RUN_POSTGRES_TESTS=1`` and uses only disposable databases whose names
end with ``_test``.  Every case creates a private database from a migrated
template (or empty), starts the real FastAPI app against it, and asserts the
actual HTTP status and safe reason code returned by ``/api/v1/ready``.

Cases: empty database, missing alembic_version, schema behind head, schema at
head, missing critical table, missing critical column, database unavailable,
and multiple recorded heads.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

import psycopg2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

_RUN = os.environ.get("RUN_POSTGRES_TESTS", "").strip().lower() in {"1", "true", "yes"}
if not _RUN:
    pytest.skip(
        "Schema-readiness matrix is opt-in: set RUN_POSTGRES_TESTS=1 with PostgreSQL 17 available.",
        allow_module_level=True,
    )

_ROOT = Path(__file__).resolve().parent.parent.parent.parent
_BACKEND = _ROOT / "backend"

ADMIN = os.environ.get("SCHEMA_TEST_ADMIN_URL", "postgresql://jobpilot_test:jobpilot_test@127.0.0.1:5432/postgres")
_parsed = urlparse(ADMIN)
PG = {
    "host": _parsed.hostname or "127.0.0.1",
    "port": _parsed.port or 5432,
    "user": _parsed.username or "jobpilot_test",
    "password": _parsed.password or "jobpilot_test",
}
BASE_DSN = f"postgresql+psycopg2://{PG['user']}:{PG['password']}@{PG['host']}:{PG['port']}"

TEMPLATE = "jobpilot_schema_tpl_test"


def _admin_conn():
    conn = psycopg2.connect(host=PG["host"], port=PG["port"], user=PG["user"], password=PG["password"], dbname="postgres")
    conn.autocommit = True
    return conn


def _terminate(dbname: str) -> None:
    conn = _admin_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname=%s AND pid<>pg_backend_pid()",
                (dbname,),
            )
    finally:
        conn.close()


def _drop(dbname: str) -> None:
    _terminate(dbname)
    conn = _admin_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(f'DROP DATABASE IF EXISTS "{dbname}"')
    finally:
        conn.close()


def _create(dbname: str, template: str | None = None) -> None:
    stmt = f'CREATE DATABASE "{dbname}"'
    if template:
        stmt += f' TEMPLATE "{template}"'
    conn = _admin_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(stmt)
    finally:
        conn.close()


def _app_client(factory: sessionmaker):
    from backend.app.main import app
    from backend.app.db import session as db_session

    def override_get_db():
        db = factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[db_session.get_db] = override_get_db
    return app, TestClient(app)


@pytest.fixture(scope="module")
def migrated_template():
    _drop(TEMPLATE)
    _create(TEMPLATE)
    env = os.environ.copy()
    env["DATABASE_URL"] = f"{BASE_DSN}/{TEMPLATE}"
    env["ENVIRONMENT"] = "development"
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(_BACKEND),
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, f"alembic upgrade failed: {result.stderr[-1500:]}"
    _terminate(TEMPLATE)
    yield TEMPLATE
    _drop(TEMPLATE)


@pytest.fixture()
def case_db(migrated_template):
    name = f"jobpilot_schema_{int(time.time()*1000)}_{os.getpid()}_test"
    _create(name, migrated_template)
    engine = create_engine(f"{BASE_DSN}/{name}", pool_pre_ping=True)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    try:
        yield name, engine, factory
    finally:
        engine.dispose()
        _drop(name)


def _ready(factory: sessionmaker):
    from backend.app.main import app

    app_obj, client = _app_client(factory)
    try:
        with client as c:
            return c.get("/api/v1/ready")
    finally:
        app_obj.dependency_overrides.clear()


def _previous_revision() -> str:
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    cfg = Config(str(_BACKEND / "alembic.ini"))
    script = ScriptDirectory.from_config(cfg)
    head = script.get_heads()[0]
    return script.get_revision(head).down_revision


def test_empty_database_is_not_ready():
    name = f"jobpilot_schema_empty_{int(time.time()*1000)}_test"
    _create(name)  # deliberately no template
    engine = create_engine(f"{BASE_DSN}/{name}")
    factory = sessionmaker(bind=engine)
    try:
        r = _ready(factory)
        assert r.status_code == 503, r.text
        assert r.json()["schema"] == "schema_missing"
        assert r.json()["status"] == "not_ready"
        # Liveness must still be 200.
        _, client = _app_client(factory)
        with client as c:
            assert c.get("/api/v1/health").status_code == 200
    finally:
        engine.dispose()
        _drop(name)


def test_missing_alembic_version_table(case_db):
    _, engine, factory = case_db
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE alembic_version"))
    r = _ready(factory)
    assert r.status_code == 503, r.text
    assert r.json()["schema"] == "schema_missing"


def test_schema_behind_head(case_db):
    _, engine, factory = case_db
    previous = _previous_revision()
    assert previous, "expected the head revision to have a parent"
    with engine.begin() as conn:
        conn.execute(text("UPDATE alembic_version SET version_num=:v"), {"v": previous})
    r = _ready(factory)
    assert r.status_code == 503, r.text
    assert r.json()["schema"] == "schema_outdated"


def test_schema_at_head_is_ready(case_db):
    _, _engine, factory = case_db
    r = _ready(factory)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "ready"
    assert body["database"] == "ok"
    assert body["schema"] == "ok"


def test_missing_critical_table(case_db):
    _, engine, factory = case_db
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE resume_sections CASCADE"))
    r = _ready(factory)
    assert r.status_code == 503, r.text
    assert r.json()["schema"] == "schema_incompatible"


def test_missing_critical_column(case_db):
    _, engine, factory = case_db
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE users DROP COLUMN token_version"))
    r = _ready(factory)
    assert r.status_code == 503, r.text
    assert r.json()["schema"] == "schema_incompatible"


def test_multiple_recorded_heads(case_db):
    _, engine, factory = case_db
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO alembic_version (version_num) VALUES ('unsupported_second_head')"))
    r = _ready(factory)
    assert r.status_code == 503, r.text
    assert r.json()["schema"] == "schema_multiple_heads"


def test_database_unavailable():
    engine = create_engine(
        f"postgresql+psycopg2://{PG['user']}:{PG['password']}@127.0.0.1:59999/does_not_exist",
        connect_args={"connect_timeout": 2},
    )
    factory = sessionmaker(bind=engine)
    try:
        r = _ready(factory)
        assert r.status_code == 503, r.text
        assert r.json()["database"] == "unavailable"
        assert r.json()["schema"] == "database_unavailable"
    finally:
        engine.dispose()
