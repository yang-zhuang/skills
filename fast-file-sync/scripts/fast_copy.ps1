<#
.SYNOPSIS
用 robocopy 多线程快速复制目录。支持 NAS / 本地磁盘 / U 盘三种场景。

.PARAMETER Source
源目录。可以是 UNC 路径（\\server\share\dir）或本地路径。

.PARAMETER Destination
目标目录。不存在时自动创建；已存在时只复制差异文件，不会删除目标端多余文件。

.PARAMETER Profile
nas  = 32 线程，适用于网络路径（默认）
local= 16 线程，适用于本地磁盘之间
usb  = 4 线程 + /FFT，适用于 U 盘（FAT32/exFAT）

.PARAMETER Threads
手动覆盖线程数（1-128）。为 0 时使用 Profile 的默认值。

.PARAMETER MarkerPath
复制完成后写入的标记文件路径，供 monitor_progress.ps1 判断何时停止。

.PARAMETER WhatIf
只打印将要执行的命令，不实际复制。

.EXAMPLE
powershell -ExecutionPolicy Bypass -File fast_copy.ps1 -Source '\\NAS\share\dir' -Destination 'D:\backup\dir' -Profile nas

.EXAMPLE
powershell -ExecutionPolicy Bypass -File fast_copy.ps1 -Source 'D:\data' -Destination 'E:\' -Profile usb -WhatIf
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Source,
    [Parameter(Mandatory = $true)][string]$Destination,
    [ValidateSet('nas', 'local', 'usb')][string]$Profile = 'nas',
    [int]$Threads = 0,
    [string]$MarkerPath = '',
    [switch]$WhatIf
)

$ErrorActionPreference = 'Stop'

$threadsByProfile = @{ nas = 32; local = 16; usb = 4 }
if ($Threads -le 0) { $Threads = $threadsByProfile[$Profile] }
if ($Threads -lt 1 -or $Threads -gt 128) { throw "线程数必须在 1-128 之间: $Threads" }

if (-not (Test-Path -LiteralPath $Source)) {
    throw "源路径不存在或不可访问: $Source"
}

$rbArgs = @($Source, $Destination, '/E', "/MT:$Threads", '/R:2', '/W:2', '/NFL', '/NDL', '/NP')
if ($Profile -eq 'usb') { $rbArgs += '/FFT' }

if ($WhatIf) {
    Write-Output "预览（未执行）: robocopy $($rbArgs -join ' ')"
    exit 0
}

New-Item -ItemType Directory -Force -Path $Destination | Out-Null

Write-Output "开始时间: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')"
Write-Output "源: $Source"
Write-Output "目标: $Destination"
Write-Output "配置: profile=$Profile /MT=$Threads"

$sw = [System.Diagnostics.Stopwatch]::StartNew()
& robocopy.exe @rbArgs
$code = $LASTEXITCODE
$sw.Stop()

Write-Output "结束时间: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')"
Write-Output "耗时: $([math]::Round($sw.Elapsed.TotalMinutes, 2)) 分钟"
Write-Output "robocopy 退出码: $code"

if ($MarkerPath) {
    Set-Content -LiteralPath $MarkerPath -Value "exit=$code elapsed=$([math]::Round($sw.Elapsed.TotalSeconds,0))s"
    Write-Output "完成标记: $MarkerPath"
}

# robocopy 退出码 0-7 都是成功，1 表示有文件被复制，属于正常情况。
if ($code -ge 8) {
    Write-Warning "复制失败（退出码 $code）。检查权限、路径和磁盘空间。"
    exit 1
}

Write-Output "复制成功。"
exit 0
