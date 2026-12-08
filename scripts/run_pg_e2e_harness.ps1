<#
.SYNOPSIS
PostgreSQL 17 E2E persistence harness for JobPilot Pro.

Starts (or reuses) the FastAPI backend against the isolated jobpilot_e2e
database, runs the seed phase through the real HTTP API, restarts the backend,
then re-verifies every record through the API and directly in PostgreSQL.

All artifacts land in tmp/pg_verify/.
Exit code 0 only if both phases pass with zero failures.
#>
[CmdletBinding()]
param(
    [string]$BaseUrl = "http://127.0.0.1:8000",
    [string]$DbName  = "jobpilot_e2e",
    [string]$DbUser  = "jobpilot_test",
    [string]$DbPass  = "jobpilot_test",
    [switch]$SkipRestart,
    [switch]$SkipMigrate
)

$ErrorActionPreference = "Stop"
$Repo = Split-Path -Parent $PSScriptRoot
$Backend = Join-Path $Repo "backend"
$Py = Join-Path $Backend ".venv\Scripts\python.exe"
$LogDir = Join-Path $Repo "tmp\logs"
$ArtifactDir = Join-Path $Repo "tmp\pg_verify"
New-Item -ItemType Directory -Path $LogDir -Force | Out-Null
New-Item -ItemType Directory -Path $ArtifactDir -Force | Out-Null

$env:PGPASSWORD = $DbPass
$psql = "C:\Program Files\PostgreSQL\17\bin\psql.exe"

function Write-Step($msg) { Write-Host "==> $msg" -ForegroundColor Cyan }

function Test-Backend {
    try {
        $r = Invoke-RestMethod -Uri "$BaseUrl/api/v1/health" -TimeoutSec 5
        return ($r.database -eq "ok")
    } catch { return $false }
}

function Stop-Backend {
    $procs = Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
        Where-Object { $_.CommandLine -match 'uvicorn' -and $_.CommandLine -match 'app\.main:app' }
    foreach ($p in $procs) {
        try { Stop-Process -Id $p.ProcessId -Force -ErrorAction Stop; Write-Host "  stopped PID $($p.ProcessId)" } catch { }
    }
    $deadline = (Get-Date).AddSeconds(20)
    while ((Get-Date) -lt $deadline) {
        if (-not (Get-NetTCPConnection -State Listen -LocalPort 8000 -ErrorAction SilentlyContinue)) { return }
        Start-Sleep -Milliseconds 250
    }
    throw "Port 8000 did not free up after stopping the backend"
}

function Start-Backend {
    $env:ENVIRONMENT = "development"
    $env:ALLOW_INSECURE_LOCAL_API = "true"
    $out = Join-Path $LogDir "backend.out.log"
    $err = Join-Path $LogDir "backend.err.log"
    $proc = Start-Process -FilePath $Py `
        -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000" `
        -WorkingDirectory $Backend -RedirectStandardOutput $out -RedirectStandardError $err `
        -WindowStyle Hidden -PassThru
    $proc.Id | Set-Content (Join-Path $LogDir "backend.pid")
    Write-Host "  started backend PID $($proc.Id)"
    $deadline = (Get-Date).AddSeconds(60)
    while ((Get-Date) -lt $deadline) {
        if (Test-Backend) { return }
        Start-Sleep -Milliseconds 500
    }
    Write-Host "--- backend.err.log (tail) ---"
    Get-Content $err -Tail 40 -ErrorAction SilentlyContinue
    throw "Backend did not become healthy within 60s"
}

Write-Step "Verifying PostgreSQL 17 availability"
$ver = & $psql -U $DbUser -h 127.0.0.1 -d $DbName -tAc "select version();" 2>&1
if ($LASTEXITCODE -ne 0) { throw "Cannot connect to PostgreSQL as $DbUser/$DbName`: $ver" }
Write-Host "  $($ver.Substring(0, [Math]::Min(60, $ver.Length)))"

if (-not $SkipMigrate) {
    Write-Step "Ensuring alembic is at head on $DbName"
    Push-Location $Backend
    try { & $Py -m alembic upgrade head 2>&1 | ForEach-Object { Write-Host "  $_" } }
    finally { Pop-Location }
    $rev = & $psql -U $DbUser -h 127.0.0.1 -d $DbName -tAc "select version_num from alembic_version;"
    Write-Host "  alembic revision: $rev"
}

Write-Step "Ensuring backend is running against $DbName"
if (Test-Backend) {
    Write-Host "  reusing the already-running healthy backend"
} else {
    Stop-Backend
    Start-Backend
}

$dsn = "postgresql://${DbUser}:${DbPass}@127.0.0.1:5432/$DbName"

Write-Step "PHASE 1/2 - seed workflows through the real API"
& $Py (Join-Path $PSScriptRoot "pg_persistence_verify.py") --phase seed --base-url $BaseUrl --dsn $dsn
$seedExit = $LASTEXITCODE

if (-not $SkipRestart) {
    Write-Step "Restarting backend to prove durable persistence"
    Stop-Backend
    Start-Backend
} else {
    Write-Host "  -SkipRestart set: skipping backend restart"
}

Write-Step "PHASE 2/2 - verify every record after restart"
& $Py (Join-Path $PSScriptRoot "pg_persistence_verify.py") --phase verify --base-url $BaseUrl --dsn $dsn
$verifyExit = $LASTEXITCODE

Write-Step "Collecting results"
$seed = Get-Content (Join-Path $ArtifactDir "seed_report.json") -Raw | ConvertFrom-Json
$verify = Get-Content (Join-Path $ArtifactDir "verify_report.json") -Raw | ConvertFrom-Json
$summary = [ordered]@{
    generated_at = (Get-Date).ToUniversalTime().ToString("o")
    database     = $DbName
    postgres     = ($ver -split " on ")[0]
    alembic      = $rev
    seed         = $seed.counts
    verify       = $verify.counts
    seed_failed  = @($seed.checks | Where-Object { $_.status -ne "PASS" })
    verify_failed= @($verify.checks | Where-Object { $_.status -ne "PASS" })
    exit         = @{ seed = $seedExit; verify = $verifyExit }
}
$summary | ConvertTo-Json -Depth 8 | Set-Content (Join-Path $ArtifactDir "harness_summary.json")

Write-Host ""
Write-Host "SEED   : $($summary.seed.passed) passed / $($summary.seed.failed) failed / $($summary.seed.blocked) blocked"
Write-Host "VERIFY : $($summary.verify.passed) passed / $($summary.verify.failed) failed / $($summary.verify.blocked) blocked"
Write-Host "Artifacts: $ArtifactDir"

if ($seedExit -ne 0 -or $verifyExit -ne 0) { exit 1 }
exit 0
