# 08 — JOB-ALERT SCHEDULER (P1)

## Status: NOT IMPLEMENTED this phase — design + existing-infrastructure audit

## Verified existing infrastructure

- `services/scheduler.py` uses APScheduler `BackgroundScheduler` backed by the `scheduled_jobs` table; supports cron validation, timezone, next-run computation, pause/resume, run history and graceful shutdown.
- Saved searches and notification preferences/records exist in the API/models.
- `SCHEDULER_ENABLED=false` in local development (verified at startup).

## Design for implementation

1. New `alert_digests` table keyed by `(user_id, digest_key)` for idempotency, storing status/attempts/last_error.
2. Digest job computes new jobs since the last successful digest per user using `posted_date`/`first_discovered` and saved-search filters.
3. Deterministic `digest_key = user_id + local_date + cadence`; unique constraint prevents duplicate sends after restart.
4. Delivery through the existing notification table; email only when an authorized integration exists (none configured).
5. Pause/resume from preferences; retry with backoff; failure recorded; no uncontrolled polling.

## Why not shipped

Safe implementation needs a schema migration, scheduler registration, idempotency tests, restart tests and notification delivery verification; this phase prioritised security and dedupe and ran out of verified scope. Shipping an untested scheduler risked duplicate notifications, which the task forbids.

## Classification

**Implemented:** none. **Inspected:** existing scheduler/notification infrastructure. **Blocked/Not executed:** digest scheduler. **Future:** as designed above (requires migration + tests).
