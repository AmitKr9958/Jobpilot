# JobPilot Pro 4.0 — Operations Guide

How to run, monitor, stop and troubleshoot the autonomous agent. **Windows only**
(Chrome + PowerShell). The machine must stay powered on, awake and online; this is
not cloud availability.

---

## 1. Prerequisites

| Requirement | Check |
|---|---|
| Python venv | `backend\.venv\Scripts\python.exe --version` |
| Node + Playwright | `node -e "require('playwright')"` must not throw |
| Google Chrome | `"C:\Program Files\Google\Chrome\Application\chrome.exe" --version` (158 verified) |
| Local Ollama (optional) | `curl http://127.0.0.1:11434/api/tags` |
| Database migrated | `cd backend; .\.venv\Scripts\python.exe -m alembic upgrade head` |

Alembic head for 4.0 is `f2b3c4d5e6f7`.

---

## 2. Start / stop / status

```powershell
cd C:\Users\amitk\jobpilot-pro

.\Start-JobPilot.ps1 -UserId 1     # backend :8000 + browser service :8791 + worker
.\Status-JobPilot.ps1 -UserId 1    # health, heartbeat, queue counters, facts
.\Stop-JobPilot.ps1                # worker only
.\Stop-JobPilot.ps1 -All           # worker + browser service + backend
.\Stop-JobPilot.ps1 -All -Emergency -UserId 1   # emergency stop, then stop
.\Restart-JobPilot.ps1 -All -UserId 1
```

The dashboard (frontend) is separate: `cd frontend; npm run dev` (:3000) or the
production build (`node server.js` with `PORT=3002`). The dashboard does not start
the worker; use its **Start worker** button or the scripts.

### First-run order

1. Migrate the database (see above).
2. Start the backend.
3. Open the dashboard, register, complete **My Profile** and upload a résumé.
4. **Application Agent → Rebuild from profile + résumé**; approve consequential
   facts (salary, notice period, work authorization, availability, skill years).
5. Connect Google Sheets (`JOBPILOT_4_0_GOOGLE_SHEETS_SETUP.md`) and **Sync now**.
6. `.\Start-JobPilot.ps1 -UserId <id>` (or dashboard **Start worker**).

---

## 3. Logon autostart

```powershell
.\Install-JobPilotTask.ps1 -UserId 1          # Task Scheduler, or Startup-folder fallback
.\Uninstall-JobPilotTask.ps1
```

- Task Scheduler creation needs an **elevated** PowerShell. Without elevation the
  installer writes a Startup-folder entry
  (`%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\JobPilotPro-Agent.cmd`),
  which needs no admin rights and starts the stack at logon.
- Keep the PC awake: Settings → System → Power → Screen and sleep → **Never** (or
  set a wake/unlock policy). The agent does not run while the PC sleeps.

---

## 4. Day-to-day use

- Add rows to the Google Sheet (columns in the setup guide) → the worker's periodic
  sync (or **Sync now**) queues them.
- Watch **Application Agent → Job queue** and **Applications**. Each submitted
  application shows its confirmation reference and an **evidence** download
  (screenshot + JSON).
- When something is missing, the job becomes **awaiting_input** and appears in
  **Missing information**. Answer it; tick “save as approved fact” (the dashboard
  does this by default) so the same question is answered next time.
- **Pause** stops new work but keeps state; **Emergency stop** additionally blocks
  every submit until you **Resume**.
- Nothing is submitted unless: the job is eligible, not a duplicate, every
  required answer is approved, consequential answers are approved, no CAPTCHA or
  login wall is present, the daily limit is not reached, auto-submit is on, and the
  run is not paused/stopped.

---

## 5. Monitoring

- `Status-JobPilot.ps1` prints backend/browser health, worker heartbeat, queue
  counters, fact count and unresolved questions.
- Dashboard auto-refreshes every 15 s; all numbers come from the database.
- Logs: `backend\tmp\agent-worker\` (`backend.log`, `browser-service.log`,
  `worker-console.log`, `worker-<id>.log`).
- Evidence: `tmp\agent-browser\evidence\<session>\` and the dashboard download.

---

## 6. Scheduled operation

The Windows Task/Startup entry starts the stack at logon; the worker then polls the
queue continuously (default poll 10 s) while the machine is on. There is no cloud
scheduler and no guarantee during sleep/shutdown. For a nightly-only schedule,
create your own Task Scheduler trigger that runs `Start-JobPilot.ps1` and another
that runs `Stop-JobPilot.ps1`.

---

## 7. Maintenance

| Task | Command |
|---|---|
| Backup DB + keys | see `JOBPILOT_4_0_ROLLBACK_GUIDE.md` §0 |
| Migrate | `cd backend; .\.venv\Scripts\python.exe -m alembic upgrade head` |
| Rebuild knowledge | dashboard button or `POST /api/v1/agent/knowledge/seed` |
| Clear old evidence | delete `tmp\agent-browser\evidence\*` (DB rows keep references) |
| Rotate Google tokens | **Disconnect**, then reconnect in the dashboard |
| Rotate AI provider keys | AI Settings (existing 3.5.0 flow) |

---

## 8. Troubleshooting

| Symptom | Fix |
|---|---|
| `browser service offline` | `node agent\browser-service.mjs` (or Start script); check Chrome is installed |
| Worker stops immediately | Check `worker-*.log`; a run may already be active — `Stop-JobPilot.ps1` then start again |
| Jobs stay `pending` | auto-submit paused/emergency? daily limit? `next_attempt_at` in the future (backoff)? |
| Job `awaiting_input` | answer in the Missing-information inbox; required facts may need approval |
| `submission_unconfirmed` | the click happened but no confirmation evidence. **Do not resubmit blindly** — check the employer site and mark manually |
| Sheet sync imports 0 | rows already terminal, `Job_URL` empty, or OAuth expired → reconnect |
| `redirect_uri_mismatch` | Google Cloud redirect URI must equal `GOOGLE_OAUTH_REDIRECT_URI` |
| Task install “Access is denied” | expected without elevation; the Startup-folder fallback is used |
| Port already in use | `.\Stop-JobPilot.ps1 -All` (only stops this project's processes) |

---

## 9. Exact commands for the handover

```powershell
# one-time
cd C:\Users\amitk\jobpilot-pro\backend
.\.venv\Scripts\python.exe -m alembic upgrade head

# run
cd C:\Users\amitk\jobpilot-pro
.\Start-JobPilot.ps1 -UserId 1

# monitor
.\Status-JobPilot.ps1 -UserId 1

# stop / emergency
.\Stop-JobPilot.ps1 -All -Emergency -UserId 1

# autostart
.\Install-JobPilotTask.ps1 -UserId 1
```
