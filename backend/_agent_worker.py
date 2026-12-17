"""Detached JobPilot 4.0 autonomous agent worker.

Started by the API (``POST /api/v1/agent/worker/start``) or by
``Start-JobPilot.ps1``. It processes ONE application at a time, heartbeats into
``agent_worker_runs``, and exits when its run row is stopped or the emergency stop
is active.

Usage:
    python _agent_worker.py --user-id 1 --worker-id abc123 [--once] [--poll 10]
"""

from __future__ import annotations

import argparse
import logging
import os
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND_DIR.parent))  # repo root (``backend.app`` imports)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | agent-worker | %(message)s",
)
logger = logging.getLogger("jobpilot.agent.worker")

_stop_requested = False


def _handle_signal(signum, frame):  # noqa: ARG001
    global _stop_requested
    _stop_requested = True
    logger.info("Stop signal received (%s); finishing the current step", signum)


def _ensure_browser_service() -> bool:
    """Start the local Playwright service if it is not running."""
    from backend.app.services.agent.browser_client import BrowserClient

    client = BrowserClient()
    if client.health().get("healthy"):
        return True
    script = BACKEND_DIR.parent / "agent" / "browser-service.mjs"
    if not script.is_file():
        logger.warning("Browser service script not found at %s", script)
        return False
    log_dir = BACKEND_DIR / "tmp" / "agent-worker"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = open(log_dir / "browser-service.log", "ab", buffering=0)
    try:
        subprocess.Popen(  # noqa: S603 - fixed local script
            ["node", str(script)],
            cwd=str(BACKEND_DIR.parent),
            stdout=log_file,
            stderr=subprocess.STDOUT,
            creationflags=(
                subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
                if os.name == "nt"
                else 0
            ),
            close_fds=True,
        )
    except OSError as exc:
        logger.warning("Could not start browser service: %s", exc)
        return False
    for _ in range(40):
        time.sleep(0.5)
        if client.health().get("healthy"):
            logger.info("Browser service is up")
            return True
    logger.warning("Browser service did not become healthy")
    return False


def _ai_call():
    """Optional Ollama wrapper (never falls back to a paid provider)."""
    try:
        from backend.app.services.agent.aiclient import agent_ai_call, ollama_available

        if ollama_available():
            return agent_ai_call()
    except Exception as exc:  # noqa: BLE001 - deterministic path is fine
        logger.info("AI wrapper unavailable (%s); using deterministic answers", type(exc).__name__)
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="JobPilot autonomous agent worker")
    parser.add_argument("--user-id", type=int, required=True)
    parser.add_argument("--worker-id", default=None)
    parser.add_argument("--once", action="store_true", help="process at most one job, then exit")
    parser.add_argument("--poll", type=float, default=10.0, help="seconds between queue polls")
    args = parser.parse_args()

    signal.signal(signal.SIGINT, _handle_signal)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _handle_signal)

    from backend.app import models as app_models
    from backend.app.db.session import SessionLocal
    from backend.app.services.agent import queue, worker

    global _stop_requested
    run_id = None
    with SessionLocal() as db:
        run = worker.current_run(db, args.user_id)
        if run is None or run.status != "running":
            # Always register this process as the active run. A leftover stopped
            # run from a previous session must not make the new worker exit.
            run = worker.start_run(db, args.user_id, worker_id=args.worker_id)
        run_id = run.id
        db.commit()
        logger.info("Worker %s started for user %s (run %s)", run.worker_id, args.user_id, run.id)

    browser_ready = _ensure_browser_service()
    if not browser_ready:
        logger.warning("Continuing without the browser service; jobs will back off and retry")

    ai_call = _ai_call()
    idle_cycles = 0
    while not _stop_requested:
        with SessionLocal() as db:
            run = db.query(app_models.AgentWorkerRun).filter_by(id=run_id).first()
            if run is None or run.status != "running":
                logger.info("Run %s is no longer active; exiting", run_id)
                break
            settings_row = queue.get_settings(db, args.user_id)
            if settings_row.emergency_stop:
                logger.warning("Emergency stop active; worker exiting")
                run.status = "stopped"
                run.stopped_at = datetime.now(timezone.utc)
                db.commit()
                break
            if settings_row.paused:
                run.status = "paused"
                worker.heartbeat(db, run)
                db.commit()
                time.sleep(min(args.poll, 5.0))
                continue
            run.status = "running"
            worker.heartbeat(db, run)
            db.commit()
            try:
                result = queue.sync_from_sheets(db, args.user_id)
                db.commit()
                if result.get("imported") or result.get("updated"):
                    logger.info("Sheets sync: %s", {k: result.get(k) for k in ("imported", "updated", "skipped")})
            except Exception as exc:  # noqa: BLE001 - sheets optional
                db.rollback()
                logger.debug("Sheets sync skipped: %s", type(exc).__name__)
            try:
                outcome = worker.run_once(db, args.user_id, ai_call=ai_call)
            except Exception:  # noqa: BLE001 - the loop must survive
                logger.exception("run_once failed")
                db.rollback()
                outcome = {"processed": 0}
            processed = int(outcome.get("processed") or 0)

        if args.once:
            logger.info("--once requested; exiting after %s job(s)", processed)
            break
        if processed:
            idle_cycles = 0
            time.sleep(1.0)
            if not browser_ready:
                browser_ready = _ensure_browser_service()
        else:
            idle_cycles += 1
            if idle_cycles % 6 == 0 and not browser_ready:
                browser_ready = _ensure_browser_service()
            time.sleep(args.poll)

    with SessionLocal() as db:
        run = db.query(app_models.AgentWorkerRun).filter_by(id=run_id).first()
        if run is not None and run.status == "running":
            run.status = "stopped"
            run.stopped_at = datetime.now(timezone.utc)
            db.commit()
    logger.info("Worker exited")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
