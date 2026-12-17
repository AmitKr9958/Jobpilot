<#
.SYNOPSIS
Removes JobPilot Pro logon autostart (both the scheduled task and the
Startup-folder fallback).

.DESCRIPTION
Deletes the "JobPilotPro-Agent" task if present and removes the Startup-folder
entry. It does not stop running processes - use Stop-JobPilot.ps1 -All for that.

.EXAMPLE
  .\Uninstall-JobPilotTask.ps1
#>
[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$TaskName = "JobPilotPro-Agent"

Write-Host "[JobPilot] Removing logon autostart '$TaskName'" -ForegroundColor Cyan

$previousPreference = $ErrorActionPreference
$ErrorActionPreference = "Continue"
schtasks.exe /Query /TN $TaskName 2>&1 | Out-Null
$exists = $LASTEXITCODE -eq 0
if ($exists) {
    schtasks.exe /Delete /TN $TaskName /F 2>&1 | Out-Null
    if ($LASTEXITCODE -eq 0) { Write-Host "[JobPilot] Scheduled task removed." }
    else { Write-Host "[JobPilot] Scheduled task could not be removed (elevation required for a system task)." }
} else {
    Write-Host "[JobPilot] No scheduled task installed."
}
$ErrorActionPreference = $previousPreference

$startup = [Environment]::GetFolderPath("Startup")
$startupFile = Join-Path $startup "JobPilotPro-Agent.cmd"
if (Test-Path $startupFile) {
    Remove-Item $startupFile -Force
    Write-Host "[JobPilot] Startup-folder entry removed."
} else {
    Write-Host "[JobPilot] No Startup-folder entry."
}

Write-Host "[JobPilot] Done."
