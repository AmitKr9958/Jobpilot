<#
.SYNOPSIS
  Idempotent local startup for JobPilot Pro (PostgreSQL + backend + frontend).
.DESCRIPTION
  Detects already-running services and does not start duplicates. Verifies the
  database-backed health/readiness endpoints before reporting success.
  Never builds automatically unless -Build is passed.
#>
[CmdletBinding()]
param(
    [int]$BackendPort = 8000,
    [int]$FrontendPort = 3000,
    [switch]$Build
)

$ErrorActionPreference = "Stop"
$Repo = Split-Path -Parent $PSScriptRoot
$LogDir = Join-Path $Repo "tmp\logs"
New-Item -ItemType Directory -Path $LogDir -Force | Out-Null
$BackendDir = Join-Path $Repo "backend"
$FrontendDir = Join-Path $Repo "frontend"
$Python = Join-Path $BackendDir ".venv\Scripts\python.exe"

function Test-Health {
    try {
        $h = Invoke-RestMethod -Uri "http://127.0.0.1:$BackendPort/api/v1/health" -TimeoutSec 3
        return ($h.database -eq "ok" -and $h.schema -eq "ok")
    } catch { return $false }
}

function Test-Frontend {
    try { return ((Invoke-WebRequest -Uri "http://127.0.0.1:$FrontendPort/login" -UseBasicParsing -TimeoutSec 3).StatusCode -eq 200) }
    catch { return $false }
}

function Wait-For([scriptblock]$Probe, [int]$Seconds, [string]$Label) {
    $deadline = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $deadline) {
        if (& $Probe) { return $true }
        Start-Sleep -Milliseconds 500
    }
    throw "$Label did not become healthy within $Seconds seconds (see $LogDir)"
}

Write-Host "=== JobPilot Pro local startup ==="

# 1. PostgreSQL
$svc = Get-Service -Name "postgresql*" -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $svc -or $svc.Status -ne "Running") {
    throw "PostgreSQL service is not running. Start it (services.msc) and retry."
}
Write-Host "[OK] PostgreSQL: $($svc.Name) running"

# 2. Backend
if (Test-Health) {
    Write-Host "[SKIP] Backend already healthy on :$BackendPort (no duplicate started)"
} else {
    if (Get-NetTCPConnection -State Listen -LocalPort $BackendPort -ErrorAction SilentlyContinue) {
        throw "Port $BackendPort is in use but the backend is not healthy. Run scripts\stop_jobpilot.ps1 or inspect the process."
    }
    if ($Build) {
        Write-Host "[BUILD] Frontend production build..."
        Push-Location $FrontendDir
        try { & npm.cmd run build | Out-Host } finally { Pop-Location }
    }
    Write-Host "[START] Backend on :$BackendPort"
    $env:ENVIRONMENT = "development"
    $env:ALLOW_INSECURE_LOCAL_API = "true"
    $backend = Start-Process -FilePath $Python `
        -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "$BackendPort" `
        -WorkingDirectory $BackendDir `
        -RedirectStandardOutput (Join-Path $LogDir "backend.out.log") `
        -RedirectStandardError (Join-Path $LogDir "backend.err.log") `
        -WindowStyle Hidden -PassThru
    $backend.Id | Set-Content (Join-Path $LogDir "backend.pid")
    Wait-For { Test-Health } 90 "Backend" | Out-Null
    Write-Host "[OK] Backend healthy"
}

# 3. Frontend
if (Test-Frontend) {
    Write-Host "[SKIP] Frontend already serving on :$FrontendPort (no duplicate started)"
} else {
    if (Get-NetTCPConnection -State Listen -LocalPort $FrontendPort -ErrorAction SilentlyContinue) {
        throw "Port $FrontendPort is in use but the frontend is not responding. Run scripts\stop_jobpilot.ps1."
    }
    if (-not (Test-Path (Join-Path $FrontendDir ".next\BUILD_ID"))) {
        throw "Frontend production build missing. Re-run with -Build or run: cd frontend; npm.cmd run build"
    }
    Write-Host "[START] Frontend on :$FrontendPort"
    $frontend = Start-Process -FilePath "npm.cmd" `
        -ArgumentList "run", "start", "--", "--port", "$FrontendPort", "--hostname", "127.0.0.1" `
        -WorkingDirectory $FrontendDir `
        -RedirectStandardOutput (Join-Path $LogDir "frontend.out.log") `
        -RedirectStandardError (Join-Path $LogDir "frontend.err.log") `
        -WindowStyle Hidden -PassThru
    $frontend.Id | Set-Content (Join-Path $LogDir "frontend.pid")
    Wait-For { Test-Frontend } 90 "Frontend" | Out-Null
    Write-Host "[OK] Frontend healthy"
}

# 4. Extension build presence
$manifest = Join-Path $Repo "apps\extension\dist\manifest.json"
if (Test-Path $manifest) {
    $v = (Get-Content $manifest -Raw | ConvertFrom-Json).version
    Write-Host "[OK] Chrome extension build present (v$v)"
} else {
    Write-Warning "Extension dist missing. Run: cd apps\extension; npm.cmd run build"
}

# 5. Summary
$h = Invoke-RestMethod -Uri "http://127.0.0.1:$BackendPort/api/v1/health" -TimeoutSec 5
Write-Host ""
Write-Host "Frontend : http://127.0.0.1:$FrontendPort"
Write-Host "Backend  : http://127.0.0.1:$BackendPort  (v$($h.version), db=$($h.database), schema=$($h.schema))"
Write-Host "Logs     : $LogDir"
Write-Host "Chrome   : chrome://extensions -> Developer mode -> Load unpacked -> $((Join-Path $Repo 'apps\extension\dist'))"
