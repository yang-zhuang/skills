<#
.SYNOPSIS
    Forward Windows port 8200 to the WSL OCR service, and allow it through the firewall.

.DESCRIPTION
    WSL2 uses NAT by default, so other LAN machines cannot reach the WSL IP.
    This script does two things:
      1) netsh portproxy: Windows:8200  ->  WSL_IP:8200
      2) add an inbound firewall rule for TCP 8200

    Run this in an ADMIN PowerShell.
    The WSL IP changes after "wsl --shutdown" or a reboot; run this again then.
    The script deletes the previous rule first, so re-running is safe.
    NOTE: kept pure ASCII on purpose - Windows PowerShell 5.1 reads .ps1 as ANSI
    and mis-parses UTF-8 Chinese text.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\serve\lan_forward.ps1
#>

$ErrorActionPreference = "Stop"

# ---- admin check ----------------------------------------------------------
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-Object Security.Principal.WindowsPrincipal($identity)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Host "[FAIL] Administrator privileges required. Right-click PowerShell -> Run as administrator." -ForegroundColor Red
    exit 1
}

$ListenPort = 8200
$RuleName = "PaddleOCR-WSL-$ListenPort"

# ---- step 1: WSL IP -------------------------------------------------------
Write-Host "[1/4] Resolving WSL IP ..." -ForegroundColor Cyan
$wslOut = wsl -d Ubuntu -u yz -- hostname -I 2>$null
$wslIp = ($wslOut -split "\s+") | Where-Object { $_ -match "^\d+\.\d+\.\d+\.\d+$" } | Select-Object -First 1
if (-not $wslIp) {
    Write-Host "[FAIL] Cannot get WSL IP. Is WSL running? Try: wsl -l -v" -ForegroundColor Red
    exit 1
}
Write-Host "      WSL IP = $wslIp" -ForegroundColor Green

# ---- step 2: service alive? ----------------------------------------------
Write-Host "[2/4] Checking if the OCR service listens on $ListenPort inside WSL ..." -ForegroundColor Cyan
$health = wsl -d Ubuntu -u yz -- bash -lc "curl -s -m 3 http://127.0.0.1:$ListenPort/api/health" 2>$null
if ($health) {
    Write-Host "      Service is up." -ForegroundColor Green
} else {
    Write-Host "      [warn] No response. Start it inside WSL first:" -ForegroundColor Yellow
    Write-Host "             python scripts/serve/ocr_server.py --host 0.0.0.0 --port $ListenPort" -ForegroundColor Yellow
}

# ---- step 3: portproxy ----------------------------------------------------
Write-Host "[3/4] Adding portproxy $ListenPort -> ${wslIp}:$ListenPort ..." -ForegroundColor Cyan
netsh interface portproxy delete v4tov4 listenport=$ListenPort listenaddress=0.0.0.0 2>$null | Out-Null
netsh interface portproxy add v4tov4 listenport=$ListenPort listenaddress=0.0.0.0 connectport=$ListenPort connectaddress=$wslIp | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Host "[FAIL] portproxy add failed with code $LASTEXITCODE" -ForegroundColor Red
    exit 1
}
Write-Host "      OK" -ForegroundColor Green

# ---- step 4: firewall -----------------------------------------------------
Write-Host "[4/4] Adding firewall rule $RuleName ..." -ForegroundColor Cyan
Get-NetFirewallRule -DisplayName $RuleName -ErrorAction SilentlyContinue | Remove-NetFirewallRule -ErrorAction SilentlyContinue
New-NetFirewallRule -DisplayName $RuleName -Direction Inbound -LocalPort $ListenPort -Protocol TCP -Action Allow -Profile Any | Out-Null
Write-Host "      OK" -ForegroundColor Green

# ---- summary --------------------------------------------------------------
Write-Host ""
Write-Host "=== Current portproxy rules ===" -ForegroundColor Cyan
netsh interface portproxy show v4tov4

$lanIp = (Get-NetIPConfiguration |
    Where-Object { $_.IPv4DefaultGateway -ne $null -and $_.NetAdapter.Status -eq "Up" } |
    Select-Object -First 1).IPv4Address.IPAddress

Write-Host ""
Write-Host "=== Address for colleagues ===" -ForegroundColor Green
if ($lanIp) {
    Write-Host "  Web : http://${lanIp}:$ListenPort" -ForegroundColor Green
    Write-Host "  API : http://${lanIp}:$ListenPort/api/ocr" -ForegroundColor Green
} else {
    Write-Host "  Could not detect LAN IP; run ipconfig to find it." -ForegroundColor Yellow
}
Write-Host ""
Write-Host "Note: re-run this script after WSL restarts (its IP changes)." -ForegroundColor Yellow
