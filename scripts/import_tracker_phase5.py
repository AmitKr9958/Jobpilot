"""Import the real job-tracker workbook into the human-assisted (Phase 5) queue.

Reads the tracker read-only (stdlib zipfile; no openpyxl needed), selects the
30/22/61/9/11 split by match score, imports it idempotently for one JobPilot user,
seeds the Phase 5 candidate facts + knowledge base from the real profile, and
prints a reconciliation report.

Usage (from the repo root, with DATABASE_URL pointing at your database):
    backend/.venv/Scripts/python.exe scripts/import_tracker_phase5.py --user-id 107
    backend/.venv/Scripts/python.exe scripts/import_tracker_phase5.py --user-id 107 --reconcile-only
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
os.chdir(REPO / "backend")


def main() -> int:
    parser = argparse.ArgumentParser(description="Import the Phase 5 tracker queue")
    parser.add_argument(
        "--tracker",
        default=r"C:\Users\amitk\Downloads\New Job Post (4).xlsx",
        help="Path to the job-tracker workbook",
    )
    parser.add_argument("--user-id", type=int, required=True, help="JobPilot user id")
    parser.add_argument("--dry-run", action="store_true", help="Show the plan without writing")
    parser.add_argument("--reconcile-only", action="store_true", help="Only print reconciliation")
    parser.add_argument("--skip-knowledge", action="store_true", help="Do not seed knowledge facts")
    args = parser.parse_args()

    from backend.app.db.session import SessionLocal
    from backend.app.services.agent import assisted, knowledge
    from backend.app.services.agent import tracker_import as ti

    tracker = Path(args.tracker)
    records = ti.read_tracker_workbook(tracker)
    plan = ti.build_queue_plan(records)
    print(f"Tracker: {tracker}")
    print(json.dumps(ti.summarize(records), indent=2))
    print("Plan:", {bucket: len(rows) for bucket, rows in plan.items()})
    print("Reconciliation:", json.dumps(ti.reconcile_plan(plan), indent=2))

    with SessionLocal() as db:
        if args.reconcile_only:
            print(json.dumps(ti.reconcile_tracker(db, args.user_id, records, plan), indent=2))
            return 0

        if not args.skip_knowledge:
            facts = assisted.seed_candidate_facts(db, args.user_id)
            db.commit()
            print("Candidate facts seeded:", facts)
            try:
                seeded = knowledge.seed_from_profile_and_resume(db, args.user_id)
                baseline = knowledge.ensure_baseline_facts(db, args.user_id)
                db.commit()
                print(f"Knowledge seeded: {seeded} (baseline {baseline})")
            except Exception as exc:  # noqa: BLE001 - knowledge is best-effort
                db.rollback()
                print(f"Knowledge seed skipped: {type(exc).__name__}: {exc}")

        before = len(assisted.list_items(db, args.user_id, limit=5000))
        result = ti.import_plan(db, args.user_id, plan, dry_run=args.dry_run)
        if not args.dry_run:
            db.commit()
        after = len(assisted.list_items(db, args.user_id, limit=5000))
        print(
            "Import:",
            json.dumps(
                {key: value for key, value in result.items() if key != "errors"},
                indent=2,
            ),
        )
        if result["errors"]:
            print("Errors:", result["errors"][:10])
        print(f"Queue items: before={before} after={after}")
        print("Counts:", json.dumps(assisted.counts(db, args.user_id), indent=2))
        if not args.dry_run:
            print("Reconcile:", json.dumps(ti.reconcile_tracker(db, args.user_id, records, plan), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
