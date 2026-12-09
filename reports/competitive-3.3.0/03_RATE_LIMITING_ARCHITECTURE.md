# 03 — RATE LIMITING ARCHITECTURE

## Existing architecture (verified)

- `core/rate_limit.py`: Redis-backed when a reachable `REDIS_URL` exists; bounded in-memory fallback otherwise; `backend_mode()` reports the real backend and never claims distributed protection for memory mode.
- Sensitive scopes: login (per email+IP, per email, per IP) and registration; 300 s windows.
- Distributed behaviour requires Redis, which is **not** installed locally and is a paid/shared dependency requiring approval.

## Implemented in 3.3.0

- `assert_production_configuration()` called at startup for deployed environments only:
  - Redis reachable -> allowed.
  - Memory only -> startup **fails closed** unless `ALLOW_IN_MEMORY_RATE_LIMIT=true` is explicitly documented.
  - Local development -> memory fallback remains.
- Tests: fail-closed (no Redis), Redis allowed, documented single-worker override, plus the existing allowed/exceeded/window tests.

## Verification

| Case | Result |
|---|---|
| Deployed boot, no Redis, no override | **exit 1** with actionable error |
| Deployed boot with `ALLOW_IN_MEMORY_RATE_LIMIT=true` | boots; `/api/v1/health` 200 |
| Development boot | boots with memory fallback |
| Unit tests | 5/5 security tests + existing rate-limit tests pass |

## Limitation

Process-local limits are not global. Multi-worker deployments require Redis (or a single documented worker). No paid service was activated.

## Classification

**Implemented:** guard + tests. **Tested:** guard cases. **Not executed:** multi-worker Redis integration (no Redis). **Blocked:** shared-store deployment depends on approval/infrastructure.
