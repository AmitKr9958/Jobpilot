<#
.SYNOPSIS
Reports the live status of the JobPilot agent stack.

.DESCRIPTION
Checks the backend API, the Playwright browser service, the worker PID/heartbeat,
and the local queue counters. Read-only: it starts nothing and changes nothing.

.EXAMPLE
  .\Status-JobPilot.ps1
#>
[CmdletBinding()]
param([int]$UserId = 0)

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Backend = Join-Path $Root "backend"
$Python = Join-Path $Backend ".venv\Scripts\python.exe"
$RunDir = Join-Path $Backend "tmp\agent-worker"

function Write-Step($msg) { Write-Host "[JobPilot] $msg" -ForegroundColor Cyan }

Write-Step "Backend API"
try {
    $health = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/health" -TimeoutSec 3
    Write-Host ("  healthy={0} version={1} readiness={2}" -f $health.app_status, $health.version, $health.readiness)
} catch {
    Write-Host "  OFFLINE (start with .\Start-JobPilot.ps1)"
}

Write-Step "Browser service"
try {
    $browser = Invoke-RestMethod -Uri "http://127.0.0.1:8791/health" -TimeoutSec 3
    Write-Host ("  healthy={0} sessions={1} chrome={2}" -f $browser.healthy, $browser.sessions, $browser.chrome)
} catch {
    Write-Host "  OFFLINE (Playwright automation unavailable)"
}

Write-Step "Worker"
$workerPidFile = Join-Path $RunDir "worker.pid"
if (Test-Path $workerPidFile) {
    $procId = Get-Content $workerPidFile -ErrorAction SilentlyContinue
    $proc = Get-Process -Id $procId -ErrorAction SilentlyContinue
    if ($proc) { Write-Host "  process running (pid $procId)" }
    else { Write-Host "  pid file stale (worker not running)" }
} else {
    Write-Host "  no pid file (not started by Start-JobPilot.ps1)"
}

Write-Step "Queue / knowledge / submissions"
# The probe is written to a temp .py file instead of passed through `-c`: a
# multi-line here-string with quotes/f-strings is fragile across PowerShell
# versions and silently produced a SyntaxError.
$pyFile = Join-Path $RunDir "status-probe.py"
$probeLines = @(
    'import sys'
    'sys.path.insert(0, r"__ROOT__")'
    'from backend.app.db.session import SessionLocal'
    'from backend.app import models'
    'from backend.app.services.agent import queue, worker'
    'with SessionLocal() as db:'
    '    user_id = __USER_ID__'
    '    if not user_id:'
    '        user = db.query(models.User).filter(models.User.is_deleted != True).order_by(models.User.id).first()'
    '        user_id = user.id if user else 0'
    '    if not user_id:'
    '        print("  no users yet - register in the UI first")'
    '        raise SystemExit(0)'
    '    stats = queue.stats(db, user_id)'
    '    status = worker.worker_status(db, user_id)'
    '    facts = db.query(models.AgentKnowledgeFact).filter(models.AgentKnowledgeFact.user_id == user_id).count()'
    '    missing = db.query(models.AgentMissingInfo).filter(models.AgentMissingInfo.user_id == user_id, models.AgentMissingInfo.resolved == False).count()'
    '    st = queue.get_settings(db, user_id)'
    '    print("  user=" + str(user_id) + " worker_running=" + str(status["running"]) + " paused=" + str(status["paused"]) + " emergency=" + str(status["emergency_stop"]))'
    '    print("  heartbeat_age=" + str(status["heartbeat_age_seconds"]) + "s auto_submit=" + str(st.auto_submit) + " sheets=" + str(bool(st.sheets_spreadsheet_id)))'
    '    active = {k: v for k, v in stats.items() if v}'
    '    print("  queue: " + (", ".join(k + "=" + str(v) for k, v in active.items()) if active else "empty"))'
    '    print("  knowledge_facts=" + str(facts) + " unresolved_questions=" + str(missing))'
)
$probeText = $probeLines -join [Environment]::NewLine
$probeText = $probeText.Replace("__ROOT__", $Root.Replace("\", "\\")).Replace("__USER_ID__", [string]$UserId)
Set-Content -Path $pyFile -Value $probeText -Encoding utf8
Push-Location $Backend
try {
    & $Python $pyFile
} finally {
    Pop-Location
}
Remove-Item $pyFile -Force -ErrorAction SilentlyContinue

