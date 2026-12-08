# 05 — POSTGRESQL STAGING VALIDATION

**Status: NOT EXECUTED — no Neon access and no staging database exists.**
The production Neon database was not read, branched, migrated or modified.

---

## 1. Discovery result

| Item | Result |
|---|---|
| Neon API key / project id in environment | **absent** |
| `neonctl` / `neon` CLI | not installed |
| Neon hostnames/project/branch ids in repo config and reports | **none found** (scan of `render.yaml`, workflows, README, 20 docs and all reports; any connection-shaped strings redacted) |
| Staging branch/database | **unknown / not verified** |
| Production database | untouched — no connection attempted |

## 2. Required staging database plan

| Requirement | Plan |
|---|---|
| Engine | PostgreSQL **17** (match the verified local engine) |
| Isolation | **dedicated staging database or Neon branch**, never `jobpilot-pro-production` |
| Data | empty; no production rows copied (avoids PII transfer) |
| Credentials | new staging-only role/password, stored only in Render secrets |
| TLS | `sslmode=require` in the staging connection string |
| Pool | application defaults: `pool_pre_ping=True`, `pool_recycle=3600`, `connect_timeout=10` |
| Backup | provider PITR/backups enabled before any data exists |
| Migrations | `alembic upgrade head` (auto-run by the container start command) → revision `e3f7a9c1b204` |
| Rollback | disposable branch: restore backup or delete/recreate; production unaffected |

## 3. Isolation checks to perform **before** migrating

```sql
SELECT current_database(), current_user, version();
SELECT count(*) FROM information_schema.tables WHERE table_schema='public';  -- expect 0 on a fresh DB
SELECT version_num FROM alembic_version;                                     -- expect no rows before migration
```

Plus: confirm the host is **not** the production host, and confirm the database name indicates staging.

## 4. Required validation once approved

| Check | Expected | Status |
|---|---|---|
| PostgreSQL 17 | server version 17.x | NOT EXECUTED |
| Database reachable from Render | connection succeeds | NOT EXECUTED |
| Migration from empty | 39 tables, revision `e3f7a9c1b204` | NOT EXECUTED |
| `/api/v1/ready` at head | 200 `schema=ok` | NOT EXECUTED |
| Readiness when behind head | 503 `schema_outdated` | NOT EXECUTED (local matrix proves code) |
| Readiness when DB down | 503 `database_unavailable` | NOT EXECUTED |
| Connection pool | no exhaustion under sequential load | NOT EXECUTED |
| Backup/restore | restore into scratch DB succeeds | NOT EXECUTED |
| User isolation | cross-user 404/empty | NOT EXECUTED |
| Persistence across backend restart | records survive | NOT EXECUTED |

## 5. Local evidence (not a hosted test)

The local PostgreSQL 17.12 verification stands: 12/12 integration, 8/8 schema matrix, 45 seed + 18 post-restart. It proves the application logic; it does not prove any hosted database.

This report remains **NOT EXECUTED** until a staging database is authorized and reachable.
