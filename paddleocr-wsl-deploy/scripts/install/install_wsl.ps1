# Requires running as Administrator.
# Installs WSL2 + Ubuntu, verifies, and prints next steps.
# Usage: right-click -> Run with PowerShell (as Administrator)

$ErrorActionPreference = "Continue"

Write-Host "=== 1. Check administrator privilege ==="
$id = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-Object Security.Principal.WindowsPrincipal($id)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Host "[FAIL] Not running as Administrator."
    Write-Host "Right-click this file -> 'Run with PowerShell' -> approve UAC."
    exit 1
}
Write-Host "[OK] Administrator confirmed"

Write-Host ""
Write-Host "=== 2. Enable WSL + VirtualMachinePlatform features ==="
dism.exe /online /enable-feature /featurename:Microsoft-Windows-Subsystem-Linux /all /norestart
dism.exe /online /enable-feature /featurename:VirtualMachinePlatform /all /norestart
Write-Host "[INFO] Features enable requested. A reboot is REQUIRED after this script finishes."

Write-Host ""
Write-Host "=== 3. Check proxy (7897) ==="
$proxy = Get-ItemProperty "HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings"
"ProxyEnable: $($proxy.ProxyEnable)  ProxyServer: $($proxy.ProxyServer)"

Write-Host ""
Write-Host "=== 4. Install WSL2 with Ubuntu ==="
# --web-download forces download of the latest WSL kernel from the internet,
# bypassing the Microsoft Store. The user's proxy 7897 is assumed to be running.
wsl --install -d Ubuntu --web-download
if ($LASTEXITCODE -ne 0) {
    Write-Host "[WARN] wsl --install returned $LASTEXITCODE"
    Write-Host "If this is a network error: confirm your proxy on port 7897 is active,"
    Write-Host "then re-run: wsl --install -d Ubuntu --web-download"
} else {
    Write-Host "[OK] wsl --install completed"
}

Write-Host ""
Write-Host "=== 5. Status after install ==="
wsl --status
wsl -l -v

Write-Host ""
Write-Host "=== NEXT STEPS ==="
Write-Host "1. REBOOT the computer (required for features to take effect)."
Write-Host "2. After reboot, open PowerShell and run: wsl"
Write-Host "3. Set your Linux username and password."
Write-Host "4. Send the output of 'wsl -l -v' back for the next deployment step."
