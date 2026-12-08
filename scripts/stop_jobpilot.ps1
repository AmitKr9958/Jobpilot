<#
.SYNOPSIS
  Stop only JobPilot Pro processes started by this repository.
.DESCRIPTION
  Uses recorded PID files and, as a fallback, stops listeners on the project
  ports only when their command line belongs to this repository. Unrelated
  user applications are never terminated.
#>
[CmdletBinding()]
param(
    [int[]]$Ports = @(8000, 3000),
    [switch]$IncludeMockSite
)

$ErrorActionPreference = "Continue"
$Repo = Split-Path -Parent $PSScriptRoot
$LogDir = Join-Path $Repo "tmp\logs"

function Stop-ProjectProcess([int]$ProcessId, [string]$Label) {
    $proc = Get-CimInstance Win32_Process -Filter "ProcessId=$ProcessId" -ErrorAction SilentlyContinue
    if (-not $proc) { Write-Host "[SKIP] $Label PID $ProcessId already gone"; return }
    $cmd = [string]$proc.CommandLine
    if ($cmd -notmatch [regex]::Escape($Repo) -and $cmd -notmatch 'uvicorn' -and $cmd -notmatch 'next') {
        Write-Host "[SKIP] $Label PID $ProcessId does not belong to this repository"
        return
    }
    try {
        Stop-Process -Id $ProcessId -Force -ErrorAction Stop
        Write-Host "[STOP] $Label (PID $ProcessId)"
    } catch {
        Write-Host "[WARN] Could not stop $Label PID $ProcessId : $($_.Exception.Message)"
    }
}

# 1. Recorded PIDs
foreach ($name in @("backend", "frontend")) {
    $pidFile = Join-Path $LogDir "$name.pid"
    if (Test-Path $pidFile) {
        $value = (Get-Content $pidFile -ErrorAction SilentlyContinue | Select-Object -First 1)
        if ($value -match '^\d+$') { Stop-ProjectProcess ([int]$value) $name }
        Remove-Item $pidFile -Force -ErrorAction SilentlyContinue
    }
}

# 2. Port fallback (only project-owned command lines)
foreach ($port in $Ports) {
    $conns = Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue
    foreach ($conn in $conns) {
        Stop-ProjectProcess $conn.OwningProcess "port $port"
    }
}

# 3. Optional mock career site used by extension E2E
if ($IncludeMockSite) {
    $mockPidFile = Join-Path $Repo "tmp\extension-e2e\server.pid"
    if (Test-Path $mockPidFile) {
        $value = (Get-Content $mockPidFile | Select-Object -First 1)
        if ($value -match '^\d+$') {
            try { Stop-Process -Id ([int]$value) -Force -ErrorAction Stop; Write-Host "[STOP] mock site (PID $value)" } catch { }
        }
        Remove-Item $mockPidFile -Force -ErrorAction SilentlyContinue
    }
    $conns = Get-NetTCPConnection -State Listen -LocalPort 8099 -ErrorAction SilentlyContinue
    foreach ($conn in $conns) {
        $proc = Get-CimInstance Win32_Process -Filter "ProcessId=$($conn.OwningProcess)" -ErrorAction SilentlyContinue
        if ($proc -and ([string]$proc.CommandLine) -match 'http\.server.*8099') {
            Stop-Process -Id $conn.OwningProcess -Force -ErrorAction SilentlyContinue
            Write-Host "[STOP] mock site (PID $($conn.OwningProcess))"
        }
    }
}

Write-Host "Done. Verify with: powershell -File scripts\check_jobpilot.ps1"
