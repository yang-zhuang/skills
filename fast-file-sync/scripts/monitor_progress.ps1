<#
.SYNOPSIS
在独立终端/任务里监控复制进度，每 15 秒输出一次，直到看到完成标记。

.PARAMETER Destination
监控的目标目录。必须指向本次复制的具体目标子目录，不要指向包含其他数据的父目录。

.PARAMETER TotalBytes
源数据总字节数，用于计算百分比和预计剩余时间。

.PARAMETER TotalFiles
源文件总数，仅用于展示。

.PARAMETER MarkerPath
fast_copy.ps1 写出的完成标记文件。检测到它后输出最终结果并退出。

.PARAMETER IntervalSec
刷新间隔，默认 15 秒。

.EXAMPLE
powershell -ExecutionPolicy Bypass -File monitor_progress.ps1 -Destination 'D:\backup\dir' -TotalBytes 22152553779 -TotalFiles 16827 -MarkerPath 'D:\backup\copy_done.flag'
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Destination,
    [Parameter(Mandatory = $true)][double]$TotalBytes,
    [int]$TotalFiles = 0,
    [string]$MarkerPath = '',
    [int]$IntervalSec = 15,
    [int]$MaxMinutes = 180
)

$ErrorActionPreference = 'Continue'

if ($MarkerPath -and (Test-Path -LiteralPath $MarkerPath)) {
    Write-Output "完成标记已存在，无需监控: $MarkerPath"
    exit 0
}

$sw = [System.Diagnostics.Stopwatch]::StartNew()
$prevBytes = 0.0
$prevT = 0.0

while ($true) {
    if ($MarkerPath -and (Test-Path -LiteralPath $MarkerPath)) { break }
    if ($sw.Elapsed.TotalMinutes -gt $MaxMinutes) {
        Write-Output "监控超过 $MaxMinutes 分钟，自动停止。"
        break
    }

    if (Test-Path -LiteralPath $Destination) {
        $files = @(Get-ChildItem -LiteralPath $Destination -Recurse -File -Force -ErrorAction SilentlyContinue)
        $count = $files.Count
        $bytes = 0.0
        foreach ($f in $files) { $bytes += $f.Length }
    } else {
        $count = 0
        $bytes = 0.0
    }

    $elapsed = $sw.Elapsed.TotalSeconds
    $pct = if ($TotalBytes -gt 0) { [math]::Min(100, [math]::Round(100 * $bytes / $TotalBytes, 1)) } else { 0 }
    $avg = if ($elapsed -gt 2) { $bytes / 1MB / $elapsed } else { 0 }
    $inst = if ($elapsed - $prevT -gt 5) { ($bytes - $prevBytes) / 1MB / ($elapsed - $prevT) } else { 0 }
    $eta = if ($inst -gt 0.1) { [math]::Round(($TotalBytes - $bytes) / 1MB / $inst / 60, 1) } else { '-' }

    $fileText = if ($TotalFiles -gt 0) { "$count/$TotalFiles" } else { "$count" }
    Write-Output ("[{0}s] {1} 个文件 | {2:N2}/{3:N2} GB ({4}%) | 瞬时 {5:N1} MB/s | 平均 {6:N1} MB/s | 预计剩余 {7} 分钟" -f `
        [math]::Round($elapsed), $fileText, ($bytes / 1GB), ($TotalBytes / 1GB), $pct, $inst, $avg, $eta)

    $prevBytes = $bytes
    $prevT = $elapsed
    Start-Sleep -Seconds $IntervalSec
}

if (Test-Path -LiteralPath $Destination) {
    $files = @(Get-ChildItem -LiteralPath $Destination -Recurse -File -Force -ErrorAction SilentlyContinue)
    $bytes = 0.0
    foreach ($f in $files) { $bytes += $f.Length }
    Write-Output ("最终: {0} 个文件, {1:N2} GB, 监控耗时 {2:N1} 分钟" -f $files.Count, ($bytes / 1GB), $sw.Elapsed.TotalMinutes)
}
