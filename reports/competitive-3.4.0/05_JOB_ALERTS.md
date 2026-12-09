# 05 — JOB-ALERT SCHEDULER

## Verified existing implementation (3.3.0 code, re-tested in 3.4.0)

- `services/scheduler.py`: APScheduler background scheduler backed by `scheduled_jobs`; types include `send_job_alerts`, `refresh_saved_jobs`, `score_boost`, `cleanup_expired`; cron validation, timezone, next-run, pause/resume, run history, graceful shutdown.
- `system_services.job_alert_digest(user_id)`: creates **at most one in-app digest per user per calendar day**, deduplicated by notification title; scores ≥ threshold within 24 h; no email is sent.
- Scheduler is disabled by default locally (`SCHEDULER_ENABLED=false`), so no uncontrolled polling.

## Tests executed

`backend/app/tests/test_scheduler_tasks.py` — **passed**, including `TestAlertDigestIdempotency` (two runs → exactly one digest; best score in body).

## Remaining limitations

- Digest covers matched jobs, not arbitrary saved-search filters/cadence UI.
- No email delivery (no authorized SMTP/integration).
- Not enabled in local dev by default; production requires `SCHEDULER_ENABLED=true` plus shared rate limiting.

**Classification:** Implemented (pre-existing). Tested/Passed (idempotency + scheduler contract). Not executed: email delivery, hosted scheduling.
