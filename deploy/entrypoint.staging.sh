#!/bin/sh
# PROPOSED staging startup wrapper — NOT WIRED INTO THE IMAGE, NOT EXECUTED.
#
# Purpose: make the container's automatic `alembic upgrade head` fail closed
# unless every staging guard passes. To adopt it, a future release would:
#   1. copy this file into the image (chmod +x),
#   2. change the Dockerfile CMD to run it instead of the inline alembic command,
#   3. add a unit test for the guard and an integration test against a
#      disposable PostgreSQL 17 database.
#
# It intentionally refuses to run unless ALLOW_AUTO_MIGRATIONS=true, so a
# deploy without an explicit opt-in fails before touching any database.

set -eu

log()  { printf '%s\n' "[staging-startup] $*" >&2; }
fail() { printf '%s\n' "[staging-startup] FAIL: $*" >&2; exit 1; }

[ "${ENVIRONMENT:-}" = "staging" ] || fail "ENVIRONMENT must be 'staging' (got '${ENVIRONMENT:-<unset>}')"
[ "${ALLOW_AUTO_MIGRATIONS:-}" = "true" ] || fail "ALLOW_AUTO_MIGRATIONS must be 'true' to migrate automatically"
[ -n "${DATABASE_URL:-}" ] || fail "DATABASE_URL is required"
[ -n "${EXPECTED_DB_HOST:-}" ] || fail "EXPECTED_DB_HOST is required"
[ -n "${EXPECTED_DB_NAME:-}" ] || fail "EXPECTED_DB_NAME is required"

log "validating database identity and migration state"
python - <<'PY'
import os
import sys
from urllib.parse import urlparse

def fail(msg):
    print(f"[staging-startup] FAIL: {msg}", file=sys.stderr)
    raise SystemExit(1)

url = os.environ["DATABASE_URL"].strip()
parsed = urlparse(url)
host = (parsed.hostname or "").lower()
db_name = (parsed.path or "").lstrip("/").split("?")[0]

expected_host = os.environ["EXPECTED_DB_HOST"].strip().lower()
expected_db = os.environ["EXPECTED_DB_NAME"].strip()
deny_hosts = {h.strip().lower() for h in os.environ.get("DENY_DB_HOSTS", "").split(",") if h.strip()}
production_host = os.environ.get("PRODUCTION_DB_HOST", "").strip().lower()

if not host:
    fail("DATABASE_URL has no hostname")
if host != expected_host:
    fail(f"database host mismatch: expected {expected_host!r}")
if db_name != expected_db:
    fail(f"database name mismatch: expected {expected_db!r}")
if host in deny_hosts:
    fail("database host is explicitly denied")
if production_host and host == production_host:
    fail("refusing to migrate a host marked as production")

from alembic.config import Config
from alembic.script import ScriptDirectory

cfg = Config("/app/alembic.ini")
heads = ScriptDirectory.from_config(cfg).get_heads()
if len(heads) != 1:
    fail(f"packaged migrations expose {len(heads)} heads; expected exactly one")
packaged_head = heads[0]
expected_rev = os.environ.get("EXPECTED_ALEMBIC_REVISION", "").strip()
if expected_rev and packaged_head != expected_rev:
    fail("packaged migration head does not match EXPECTED_ALEMBIC_REVISION")

from sqlalchemy import create_engine, text

engine = create_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": 10})
try:
    with engine.connect() as conn:
        current_db = conn.execute(text("SELECT current_database()")).scalar()
        if current_db != expected_db:
            fail(f"database identity mismatch: connected to {current_db!r}")
        revision = conn.execute(
            text("SELECT version_num FROM alembic_version")
        ).scalar() if conn.execute(
            text("SELECT to_regclass('public.alembic_version')")
        ).scalar() else None
        if revision and revision != packaged_head:
            fail(f"database revision {revision!r} is not the packaged head {packaged_head!r}")
finally:
    engine.dispose()

print(f"[staging-startup] guards passed: host={host} db={db_name} head={packaged_head}", file=sys.stderr)
PY

log "applying migrations"
alembic -c /app/alembic.ini upgrade head

log "verifying the applied revision"
python - <<'PY'
import os
import sys
from urllib.parse import urlparse

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text

head = ScriptDirectory.from_config(Config("/app/alembic.ini")).get_heads()[0]
engine = create_engine(os.environ["DATABASE_URL"], connect_args={"connect_timeout": 10})
try:
    with engine.connect() as conn:
        applied = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
finally:
    engine.dispose()
if applied != head:
    print(f"[staging-startup] FAIL: applied revision {applied!r} != head {head!r}", file=sys.stderr)
    raise SystemExit(1)
print(f"[staging-startup] migration verified at {applied}", file=sys.stderr)
PY

log "starting uvicorn"
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --timeout-keep-alive 30
