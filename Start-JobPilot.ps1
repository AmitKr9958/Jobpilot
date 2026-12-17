<#
.SYNOPSIS
Starts JobPilot Pro locally: backend API, Playwright browser service, and the
autonomous application worker.

.DESCRIPTION
Idempotent: already-running components are left alone. PID/log files live under
backend\tmp\agent-worker. The worker runs in the background (no visible console)
and processes one application at a time.

.PARAMETER UserId
JobPilot user id the worker should act for. Defaults to the first user in the DB.

.PARAMETER NoWorker
Start only the API and browser service (useful when you want to press "Start" in
the dashboard instead).

.PARAMETER NoBrowser
Do not start the Playwright browser service.

.EXAMPLE
  .\Start-JobPilot.ps1
  .\Start-JobPilot.ps1 -UserId 1
#>
[CmdletBinding()]
param(
    [int]$UserId = 0,
    [switch]$NoWorker,
    [switch]$NoBrowser
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Backend = Join-Path $Root "backend"
$Python = Join-Path $Backend ".venv\Scripts\python.exe"
$RunDir = Join-Path $Backend "tmp\agent-worker"
New-Item -ItemType Directory -Force -Path $RunDir | Out-Null

function Write-Step($msg) { Write-Host "[JobPilot] $msg" -ForegroundColor Cyan }
function Test-Port($port) {
    try {
        return (Get-NetTCPConnection -State Listen -ErrorAction Stop | Where-Object { $_.LocalPort -eq $port }).Count -gt 0
    } catch { return $false }
}
function Save-Pid($name, $process) {
    if ($process) { Set-Content -Path (Join-Path $RunDir "$name.pid") -Value $process.Id }
}

# ---------------------------------------------------------------- backend ----
if (Test-Port 8000) {
    Write-Step "Backend already listening on :8000"
} else {
    Write-Step "Starting backend on http://127.0.0.1:8000"
    $backendLog = Join-Path $RunDir "backend.log"
    $proc = Start-Process -FilePath $Python `
        -ArgumentList "-m","uvicorn","app.main:app","--host","127.0.0.1","--port","8000","--log-level","warning" `
        -WorkingDirectory $Backend -WindowStyle Hidden -RedirectStandardOutput $backendLog `
        -RedirectStandardError (Join-Path $RunDir "backend.err.log") -PassThru
    Save-Pid "backend" $proc
    for ($i = 0; $i -lt 40; $i++) {
        Start-Sleep -Milliseconds 500
        try {
            $health = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/health" -TimeoutSec 2
            if ($health.app_status -eq "ok") { break }
        } catch { }
    }
    try {
        $null = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/health" -TimeoutSec 3
        Write-Step "Backend is healthy"
    } catch {
        Write-Warning "Backend did not become healthy; see $backendLog"
    }
}

# -------------------------------------------------------- browser service ----
if (-not $NoBrowser) {
    $browserHealthy = $false
    try {
        $browser = Invoke-RestMethod -Uri "http://127.0.0.1:8791/health" -TimeoutSec 2
        $browserHealthy = [bool]$browser.healthy
    } catch { }
    if ($browserHealthy) {
        Write-Step "Browser service already healthy on :8791"
    } else {
        $serviceScript = Join-Path $Root "agent\browser-service.mjs"
        if (Test-Path $serviceScript) {
            Write-Step "Starting browser service on :8791"
            $browserLog = Join-Path $RunDir "browser-service.log"
            $proc = Start-Process -FilePath "node" -ArgumentList $serviceScript `
                -WorkingDirectory $Root -WindowStyle Hidden -RedirectStandardOutput $browserLog `
                -RedirectStandardError (Join-Path $RunDir "browser-service.err.log") -PassThru
            Save-Pid "browser" $proc
            for ($i = 0; $i -lt 40; $i++) {
                Start-Sleep -Milliseconds 500
                try {
                    $browser = Invoke-RestMethod -Uri "http://127.0.0.1:8791/health" -TimeoutSec 2
                    if ($browser.healthy) { Write-Step "Browser service is healthy"; break }
                } catch { }
            }
        } else {
            Write-Warning "agent\browser-service.mjs not found; browser automation unavailable"
        }
    }
}

# ----------------------------------------------------------------- worker ----
if (-not $NoWorker) {
    $workerPidFile = Join-Path $RunDir "worker.pid"
    $already = $false
    if (Test-Path $workerPidFile) {
        $existingPid = Get-Content $workerPidFile -ErrorAction SilentlyContinue
        if ($existingPid) {
            $proc = Get-Process -Id $existingPid -ErrorAction SilentlyContinue
            if ($proc -and $proc.ProcessName -match "python") { $already = $true }
        }
    }
    if ($already) {
        Write-Step "Agent worker already running (pid $existingPid)"
    } else {
        Write-Step "Starting autonomous agent worker (hidden)"
        $workerArgs = @("_agent_worker.py")
        if ($UserId -gt 0) {
            $workerArgs += @("--user-id", $UserId)
        } else {
            # Resolve the first user so the worker has a queue owner.
            $resolve = @"
import sys
sys.path.insert(0, r'$($Root)')
from backend.app.db.session import SessionLocal
from backend.app import models
with SessionLocal() as db:
    user = db.query(models.User).filter(models.User.is_deleted != True).order_by(models.User.id).first()
    print(user.id if user else 0)
"@
            Push-Location $Backend
            try {
                $resolved = & $Python -c $resolve 2>$null
            } finally {
                Pop-Location
            }
            if ($resolved -and [int]$resolved -gt 0) {
                $workerArgs += @("--user-id", [int]$resolved)
                Write-Step "Worker will act for user id $resolved"
            } else {
                Write-Warning "No JobPilot user found. Register in the UI first, then rerun with -UserId."
                exit 1
            }
        }
        $workerLog = Join-Path $RunDir "worker-console.log"
        $proc = Start-Process -FilePath $Python -ArgumentList $workerArgs `
            -WorkingDirectory $Backend -WindowStyle Hidden -RedirectStandardOutput $workerLog `
            -RedirectStandardError (Join-Path $RunDir "worker-console.err.log") -PassThru
        Set-Content -Path $workerPidFile -Value $proc.Id
        Write-Step "Agent worker started (pid $($proc.Id))"
    }
}

Write-Step "Done. Dashboard: http://127.0.0.1:3000 (dev) or your production URL. API: http://127.0.0.1:8000/docs"
Write-Step "Status: .\Status-JobPilot.ps1   Stop: .\Stop-JobPilot.ps1"

