# JobPilot Pro 4.0 — Rollback Guide

Everything 4.0 adds is **additive**: 12 new `agent_*` tables, new files, new API
routes, one new dashboard page and one nav entry. Rolling back to 3.5.0 therefore
does not require data repair of existing features.

---

## 0. Before upgrading (do this once)

1. Stop everything:

```powershell
.\Stop-JobPilot.ps1 -All
```

2. Back up the database **and** the encryption keys. Without the keys, encrypted
   résumés and OAuth tokens cannot be recovered.

```powershell
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$backup = "C:\Users\amitk\jobpilot-pro-backups\upgrade-$stamp"
New-Item -ItemType Directory -Force -Path $backup | Out-Null
Copy-Item C:\Users\amitk\jobpilot-pro\backend\.env "$backup\backend.env.bak" -Force -ErrorAction SilentlyContinue
Copy-Item C:\Users\amitk\jobpilot-pro\dev.db "$backup\dev.db.bak" -Force -ErrorAction SilentlyContinue
Get-ChildItem C:\Users\amitk\jobpilot-pro\backend\data -File -ErrorAction SilentlyContinue |
    Copy-Item -Destination $backup -Force
git -C C:\Users\amitk\jobpilot-pro rev-parse HEAD | Out-File "$backup\HEAD.txt"
```

For PostgreSQL:

```powershell
pg_dump --format=custom --file="$backup\jobpilot.dump" $env:DATABASE_URL
```

3. Note the pre-upgrade commit (must be `fa3afec` or later for 3.5.0):

```powershell
git -C C:\Users\amitk\jobpilot-pro log --oneline -1
```

---

## 1. Apply 4.0 migrations

```powershell
cd C:\Users\amitk\jobpilot-pro\backend
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m alembic upgrade head     # -> f2b3c4d5e6f7
```

If the schema is newer than the code (downgrade path) use the revision below.

---

## 2. Roll back the code (keep the data)

```powershell
cd C:\Users\amitk\jobpilot-pro
git status                     # expect a clean tree or review your own changes
git log --oneline -3
```

- **Keep** 4.0 tables but run 3.5.0 code: check out the 3.5.0 commit on a new
  branch (never reset/force-push):

```powershell
git switch -c rollback/back-to-3.5.0 fa3afec
```

- The 3.5.0 app simply ignores `agent_*` tables, so no data loss occurs.

---

## 3. Roll back the schema (only if you want the tables gone)

```powershell
cd backend
.\.venv\Scripts\python.exe -m alembic downgrade e1a2b3c4d5e6
```

This **drops the 12 `agent_*` tables** and therefore the agent's queue, attempts,
knowledge facts and submission history. Existing JobPilot data (profile, résumés,
jobs, applications, AI providers) is untouched. To restore the agent later, run
`alembic upgrade head` again — but the dropped rows cannot be recovered without
the backup from step 0.

---

## 4. Restore from backup

**SQLite (default local install):**

```powershell
.\Stop-JobPilot.ps1 -All
Copy-Item "$backup\dev.db.bak" C:\Users\amitk\jobpilot-pro\dev.db -Force
Copy-Item "$backup\backend.env.bak" C:\Users\amitk\jobpilot-pro\backend\.env -Force
.\Start-JobPilot.ps1
```

If you used `backend/data/*.db`, restore those files instead (same procedure).

**PostgreSQL:**

```powershell
pg_restore --clean --if-exists --dbname $env:DATABASE_URL "$backup\jobpilot.dump"
```

---

## 5. Roll back scheduled tasks / workers

```powershell
.\Uninstall-JobPilotTask.ps1        # removes the logon task
.\Stop-JobPilot.ps1 -All -Emergency # sets emergency stop and stops processes
```

Agent PIDs/logs live in `backend\tmp\agent-worker\`; deleting that folder only
removes operational logs, never database rows.

---

## 6. Post-rollback verification (3.5.0)

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest app/tests -q -p no:cacheprovider
# Expected for 3.5.0 code: 320 passed, 6 skipped
```

Then open the app, sign in, and verify: Profile loads, Résumé Studio lists the
résumé, AI Settings lists providers, Discover Jobs lists jobs. No `agent_*` route
is registered in 3.5.0, so `/agent` will 404 — that is expected.

---

## 7. What cannot be rolled back

- Data written **only** by 4.0 (agent queue/attempts/knowledge/evidence) is lost
  if you drop the tables or restore an older database.
- Real applications already submitted to employers cannot be un-submitted by any
  rollback. The agent records references and evidence precisely so you can follow
  up manually.
- Google OAuth tokens are revocable at
  <https://myaccount.google.com/permissions>; disconnecting in-app also deletes
  the stored token rows for your account.
