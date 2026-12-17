<#
.SYNOPSIS
Stops the JobPilot autonomous worker and optionally the API/browser service.

.DESCRIPTION
Stops only processes whose PID files were written by Start-JobPilot.ps1, so it
never touches unrelated Python/Node processes you may be running.

.PARAMETER All
Also stop the backend API and the Playwright browser service.

.PARAMETER Emergency
Set the per-user emergency stop in the database before stopping the worker, so
no submission can begin while it shuts down.

.EXAMPLE
  .\Stop-JobPilot.ps1
  .\Stop-JobPilot.ps1 -All -Emergency -UserId 1
#>
[CmdletBinding()]
param(
    [switch]$All,
    [switch]$Emergency,
    [int]$UserId = 0
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Backend = Join-Path $Root "backend"
$Python = Join-Path $Backend ".venv\Scripts\python.exe"
$RunDir = Join-Path $Backend "tmp\agent-worker"

function Write-Step($msg) { Write-Host "[JobPilot] $msg" -ForegroundColor Cyan }
function Stop-FromPidFile($name) {
    $pidFile = Join-Path $RunDir "$name.pid"
    if (-not (Test-Path $pidFile)) { return }
    $procId = Get-Content $pidFile -ErrorAction SilentlyContinue
    Remove-Item $pidFile -Force -ErrorAction SilentlyContinue
    if (-not $procId) { return }
    $proc = Get-Process -Id $procId -ErrorAction SilentlyContinue
    if ($null -eq $proc) { Write-Step "$name (pid $procId) was not running"; return }
    try {
        Stop-Process -Id $procId -Force -ErrorAction Stop
        Write-Step "$name stopped (pid $procId)"
    } catch {
        Write-Warning "Could not stop $name (pid $procId): $_"
    }
}

function Stop-ByPort($port, $label) {
    # Fallback for processes that were not started by Start-JobPilot.ps1 (or whose
    # PID file is stale): only kill a listener that belongs to THIS project.
    $conn = Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue |
        Where-Object { $_.LocalPort -eq $port } | Select-Object -First 1
    if (-not $conn) {
        Write-Step "$label not listening on :$port"
        return
    }
    $procId = $conn.OwningProcess
    $proc = Get-CimInstance Win32_Process -Filter "ProcessId = $procId" -ErrorAction SilentlyContinue
    $cmd = if ($proc) { [string]$proc.CommandLine } else { "" }
    if ($cmd -and ($cmd -match "jobpilot-pro" -or $cmd -match "agent\\browser-service" -or $cmd -match "agent/browser-service" -or $cmd -match "agent\\mock-ats-server" -or $cmd -match "agent/mock-ats-server" -or $cmd -match "uvicorn")) {
        try {
            Stop-Process -Id $procId -Force -ErrorAction Stop
            Write-Step "$label stopped (pid $procId on :$port)"
        } catch {
            Write-Warning "Could not stop $label (pid $procId): $_"
        }
    } else {
        Write-Warning "Port :$port is used by pid $procId which does not look like JobPilot; leaving it alone"
    }
}

if ($Emergency -and $UserId -gt 0) {
    Write-Step "Setting emergency stop for user $UserId"
    $probe = Join-Path $RunDir "emergency-stop.py"
    New-Item -ItemType Directory -Force -Path $RunDir | Out-Null
    $lines = @(
        'import sys'
        'sys.path.insert(0, r"__ROOT__")'
        'from backend.app.db.session import SessionLocal'
        'from backend.app.services.agent import worker'
        'with SessionLocal() as db:'
        '    worker.emergency_stop(db, __USER_ID__)'
        '    db.commit()'
        'print("emergency stop set")'
    )
    ($lines -join [Environment]::NewLine).Replace("__ROOT__", $Root.Replace("\", "\\")).Replace("__USER_ID__", [string]$UserId) |
        Set-Content -Path $probe -Encoding utf8
    Push-Location $Backend
    try { & $Python $probe } finally { Pop-Location }
    Remove-Item $probe -Force -ErrorAction SilentlyContinue
}

Stop-FromPidFile "worker"
if ($All) {
    Stop-FromPidFile "browser"
    Stop-FromPidFile "backend"
    Stop-ByPort 8791 "browser service"
    Stop-ByPort 8792 "mock ATS server"
    Stop-ByPort 8000 "backend API"
}
Write-Step "Stopped"
