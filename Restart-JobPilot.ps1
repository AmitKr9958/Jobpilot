<#
.SYNOPSIS
Restarts the JobPilot agent worker (and optionally the whole stack).

.DESCRIPTION
Stops the tracked worker, optionally the API and browser service, then starts
everything again. Safe to run at any time.

.PARAMETER All
Restart the backend API and Playwright browser service too.

.EXAMPLE
  .\Restart-JobPilot.ps1
  .\Restart-JobPilot.ps1 -All -UserId 1
#>
[CmdletBinding()]
param(
    [switch]$All,
    [int]$UserId = 0,
    [switch]$NoWorker
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "[JobPilot] Restarting..." -ForegroundColor Cyan
if ($All) {
    & (Join-Path $Root "Stop-JobPilot.ps1") -All
} else {
    & (Join-Path $Root "Stop-JobPilot.ps1")
}
Start-Sleep -Seconds 2
# Splat a hashtable, not an array of strings: string splatting binds values
# positionally and fails on typed parameters.
$startParams = @{}
if ($NoWorker) { $startParams["NoWorker"] = $true }
if ($UserId -gt 0) { $startParams["UserId"] = $UserId }
& (Join-Path $Root "Start-JobPilot.ps1") @startParams
