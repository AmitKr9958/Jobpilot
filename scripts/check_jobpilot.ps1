<#
.SYNOPSIS
  Health check for the local JobPilot Pro stack.
.DESCRIPTION
  Verifies PostgreSQL, the backend API (health/readiness/version), the frontend,
  and the built Chrome extension. Exit code 0 only when the core stack is healthy.
#>
[CmdletBinding()]
param(
    [int]$BackendPort = 8000,
    [int]$FrontendPort = 3000,
    [switch]$IncludeOptional
)

$ErrorActionPreference = "Continue"
$Repo = Split-Path -Parent $PSScriptRoot
$ok = $true

function Write-Result([string]$Area, [string]$State, [string]$Detail) {
    $tag = "[FAIL]"
    if ($State -eq "OK") { $tag = "[ OK ]" }
    if ($State -eq "WARN") { $tag = "[WARN]" }
    Write-Host ("{0} {1,-14} {2}" -f $tag, $Area, $Detail)
}

# PostgreSQL
$svc = Get-Service -Name "postgresql*" -ErrorAction SilentlyContinue | Select-Object -First 1
if ($svc -and $svc.Status -eq "Running") {
    Write-Result "PostgreSQL" "OK" "$($svc.Name) running"
} else {
    Write-Result "PostgreSQL" "FAIL" "service not running"
    $ok = $false
}

# Backend
try {
    $h = Invoke-RestMethod -Uri "http://127.0.0.1:$BackendPort/api/v1/health" -TimeoutSec 5
    $ready = "unknown"
    try {
        $ready = (Invoke-RestMethod -Uri "http://127.0.0.1:$BackendPort/api/v1/ready" -TimeoutSec 5).status
    } catch {
        $ready = "unready"
    }
    if ($h.database -eq "ok" -and $h.schema -eq "ok" -and $ready -eq "ready") {
        Write-Result "Backend" "OK" "v$($h.version) db=$($h.database) schema=$($h.schema) readiness=$ready"
    } else {
        Write-Result "Backend" "FAIL" "v$($h.version) db=$($h.database) schema=$($h.schema) readiness=$ready"
        $ok = $false
    }
} catch {
    Write-Result "Backend" "FAIL" "no response on port $BackendPort"
    $ok = $false
}

# Frontend
try {
    $r = Invoke-WebRequest -Uri "http://127.0.0.1:$FrontendPort/login" -UseBasicParsing -TimeoutSec 5
    if ($r.StatusCode -eq 200) {
        Write-Result "Frontend" "OK" "HTTP 200 on port $FrontendPort"
    } else {
        Write-Result "Frontend" "FAIL" "HTTP $($r.StatusCode)"
        $ok = $false
    }
} catch {
    Write-Result "Frontend" "FAIL" "no response on port $FrontendPort"
    $ok = $false
}

# Chrome extension build
$manifestPath = Join-Path $Repo "apps\extension\dist\manifest.json"
if (Test-Path $manifestPath) {
    $manifest = Get-Content $manifestPath -Raw | ConvertFrom-Json
    $distDir = Split-Path $manifestPath -Parent
    $required = @("background.js", "content.js", "popup.html", "side_panel.html")
    $missing = @()
    foreach ($file in $required) {
        if (-not (Test-Path (Join-Path $distDir $file))) { $missing += $file }
    }
    if ($missing.Count -eq 0) {
        Write-Result "Extension" "OK" "MV$($manifest.manifest_version) v$($manifest.version) dist complete"
    } else {
        Write-Result "Extension" "FAIL" "missing: $($missing -join ', ')"
        $ok = $false
    }
} else {
    Write-Result "Extension" "FAIL" "dist missing - run: cd apps\extension; npm.cmd run build"
    $ok = $false
}

if ($IncludeOptional) {
    try {
        Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 3 | Out-Null
        Write-Result "Ollama" "OK" "reachable (optional)"
    } catch {
        Write-Result "Ollama" "WARN" "not running (optional; AI stays disabled)"
    }
    try {
        Invoke-WebRequest -Uri "http://127.0.0.1:8099/job.html" -UseBasicParsing -TimeoutSec 3 | Out-Null
        Write-Result "Mock site" "OK" "http://127.0.0.1:8099 (test only)"
    } catch {
        Write-Result "Mock site" "WARN" "not running (only needed for extension E2E)"
    }
}

Write-Host ""
Write-Host "URLs:      frontend http://127.0.0.1:$FrontendPort   backend http://127.0.0.1:$BackendPort"
Write-Host "Health:    http://127.0.0.1:$BackendPort/api/v1/health"
Write-Host "Readiness: http://127.0.0.1:$BackendPort/api/v1/ready"
Write-Host "Version:   http://127.0.0.1:$BackendPort/api/v1/version"
Write-Host "Logs:      $(Join-Path $Repo 'tmp\logs')"
Write-Host ""
if ($ok) {
    Write-Host "RESULT: HEALTHY"
} else {
    Write-Host "RESULT: UNHEALTHY"
    exit 1
}
