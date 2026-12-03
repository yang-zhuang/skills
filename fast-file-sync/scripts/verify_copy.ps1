<#
.SYNOPSIS
校验复制结果：文件数、总字节、逐文件路径+大小、SHA256 抽样或全量。

.PARAMETER Source
源目录。

.PARAMETER Destination
目标目录。

.PARAMETER HashSample
SHA256 抽样的文件数量，默认 20（优先取最大的文件，保证高风险文件被覆盖）。

.PARAMETER FullHash
对每个文件做 SHA256，最彻底但对 20GB 数据可能要十几分钟。

.PARAMETER ExcludePrefix
可选。比对时忽略的相对路径前缀列表，用于目标目录混有额外数据的情况。

.EXAMPLE
powershell -ExecutionPolicy Bypass -File verify_copy.ps1 -Source '\\NAS\share\dir' -Destination 'D:\backup\dir'

.EXAMPLE
powershell -ExecutionPolicy Bypass -File verify_copy.ps1 -Source '<源>' -Destination '<目标>' -HashSample 50

.EXAMPLE
powershell -ExecutionPolicy Bypass -File verify_copy.ps1 -Source '<源>' -Destination '<目标>' -FullHash
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Source,
    [Parameter(Mandatory = $true)][string]$Destination,
    [int]$HashSample = 20,
    [switch]$FullHash,
    [string[]]$ExcludePrefix = @()
)

$ErrorActionPreference = 'Continue'

if (-not (Test-Path -LiteralPath $Source)) { throw "源路径不存在: $Source" }
if (-not (Test-Path -LiteralPath $Destination)) { throw "目标路径不存在: $Destination" }

$src = @(Get-ChildItem -LiteralPath $Source -Recurse -File -Force -ErrorAction Stop)
$dst = @(Get-ChildItem -LiteralPath $Destination -Recurse -File -Force -ErrorAction Stop)

$srcBytes = [long](($src | Measure-Object Length -Sum).Sum)
$dstBytes = [long](($dst | Measure-Object Length -Sum).Sum)

Write-Output "源文件数=$($src.Count) 字节=$srcBytes"
Write-Output "目标文件数=$($dst.Count) 字节=$dstBytes"
Write-Output "字节差=$($srcBytes - $dstBytes)"

$srcMap = @{}
foreach ($f in $src) {
    $rel = $f.FullName.Substring($Source.Length + 1)
    if ($ExcludePrefix.Count -eq 0 -or -not ($ExcludePrefix | Where-Object { $rel.StartsWith($_) })) {
        $srcMap[$rel] = [long]$f.Length
    }
}
$dstMap = @{}
foreach ($f in $dst) {
    $rel = $f.FullName.Substring($Destination.Length + 1)
    if ($ExcludePrefix.Count -eq 0 -or -not ($ExcludePrefix | Where-Object { $rel.StartsWith($_) })) {
        $dstMap[$rel] = [long]$f.Length
    }
}

$missing = @($srcMap.Keys | Where-Object { -not $dstMap.ContainsKey($_) })
$extra = @($dstMap.Keys | Where-Object { -not $srcMap.ContainsKey($_) })
$sizeBad = @($srcMap.Keys | Where-Object { $dstMap.ContainsKey($_) -and $srcMap[$_] -ne $dstMap[$_] })

Write-Output "缺失=$($missing.Count) 多余=$($extra.Count) 大小不一致=$($sizeBad.Count)"
$groups = @(
    [pscustomobject]@{ Label = '缺失'; Items = $missing }
    [pscustomobject]@{ Label = '多余'; Items = $extra }
    [pscustomobject]@{ Label = '大小不一致'; Items = $sizeBad }
)
foreach ($group in $groups) {
    foreach ($rel in ($group.Items | Select-Object -First 5)) {
        Write-Output "  $($group.Label): $rel"
    }
}

if ($FullHash) {
    $targets = @($src | Sort-Object Length -Descending)
} else {
    $targets = @($src | Sort-Object Length -Descending | Select-Object -First $HashSample)
}

$hashBad = 0
$hashedBytes = [long]0
foreach ($f in $targets) {
    $rel = $f.FullName.Substring($Source.Length + 1)
    if (-not $dstMap.ContainsKey($rel)) { continue }
    $destPath = Join-Path -Path $Destination -ChildPath $rel
    try {
        $h1 = (Get-FileHash -LiteralPath $f.FullName -Algorithm SHA256).Hash
        $h2 = (Get-FileHash -LiteralPath $destPath -Algorithm SHA256).Hash
    } catch {
        Write-Output "  哈希读取失败: $rel ($($_.Exception.Message))"
        $hashBad++
        continue
    }
    $hashedBytes += $f.Length
    if ($h1 -ne $h2) {
        Write-Output "  哈希不一致: $rel"
        $hashBad++
    }
}

$mode = if ($FullHash) { '全量' } else { '抽样' }
Write-Output ("SHA256 {0}: {1} 个文件 / {2:N1} MB, 不一致={3}" -f $mode, $targets.Count, ($hashedBytes / 1MB), $hashBad)

$ok = ($srcBytes -eq $dstBytes -and $missing.Count -eq 0 -and
       $extra.Count -eq 0 -and $sizeBad.Count -eq 0 -and $hashBad -eq 0)
Write-Output "校验结果: $(if ($ok) { '通过' } else { '失败' })"
if ($ok) { exit 0 } else { exit 1 }
