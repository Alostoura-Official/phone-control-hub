# Phone Control Hub Agent v3 — Windows installer / service manager.
# Run from an elevated PowerShell inside the repo:
#   .\agent\scripts\install.ps1                # install + NSSM service
#   .\agent\scripts\install.ps1 -Open          # LAN-trust (no token)
#   .\agent\scripts\install.ps1 -Uninstall
param(
  [int]$Port = 8443,
  [switch]$Open,
  [switch]$Uninstall,
  [string]$InstallRoot = "C:\phone-control-hub"
)
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)   # repo root
$svc  = "PhoneControlHubAgent"

function Log($m) { Write-Host "[pch] $m" -ForegroundColor Cyan }
function Die($m) { Write-Host "[pch] error: $m" -ForegroundColor Red; exit 1 }

if ($Uninstall) {
  Log "stopping service…"
  & nssm stop $svc 2>$null; & nssm remove $svc confirm 2>$null
  if (Test-Path $InstallRoot) { Remove-Item -Recurse -Force $InstallRoot }
  Log "uninstalled."
  exit 0
}

Log "copying repo → $InstallRoot"
New-Item -ItemType Directory -Force -Path $InstallRoot | Out-Null
robocopy $repo $InstallRoot /MIR /NFL /NDL /NJ /NP /XD .git __pycache__ | Out-Null

# find python
$py = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $py) { $py = (Get-Command py -ErrorAction SilentlyContinue).Source }
if (-not $py) { Die "Python not found. Install Python 3.10+ first." }

$args_ = @("$InstallRoot\agent\agent_server.py", "--port", $Port)
if ($Open) { $args_ += "--open" }

if (Get-Command nssm -ErrorAction SilentlyContinue) {
  & nssm install $svc $py ($args_ -join ' ')
  & nssm set $svc AppDirectory $InstallRoot
  & nssm set $svc Start SERVICE_AUTO_START
  & nssm start $svc
  Log "service installed & started (nssm: $svc)"
} else {
  Log "NSSM not found — creating a Start-Menu startup shortcut instead."
  $ws = New-Object -ComObject WScript.Shell
  $start = "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Startup"
  $lnk = $ws.CreateShortcut("$start\PhoneControlHubAgent.lnk")
  $lnk.TargetPath = $py
  $lnk.Arguments = ($args_ -join ' ')
  $lnk.WorkingDirectory = $InstallRoot
  $lnk.Save()
  Log "startup shortcut created — the Agent starts with Windows."
}
Log "dashboard: http://127.0.0.1:$Port"
Log "LAN:       http://$((Get-NetIPAddress -AddressFamily IPv4 |
      Where-Object {$_.IPAddress -notlike '127.*'} |
      Select-Object -First 1).IPAddress):$Port"
