# 06 · PowerShell 脚本中文导致解析失败

> 覆盖：Windows PowerShell 5.1 读取 UTF-8（无 BOM）的 `.ps1` 时中文乱码，引发「字符串缺少终止符」等语法错误。
>
> 这是本项目真实踩过的坑：`lan_forward.ps1` 第一版含中文提示，直接跑不起来。

---

## 1. 如何避免（事前）

**写 `.ps1` 给 Windows PowerShell 5.1 用时，只用 ASCII（英文）。**

如果必须用中文，文件必须存为 **UTF-8 with BOM**（`EF BB BF` 开头）。

判断当前文件有没有问题：

```powershell
$p = "脚本.ps1"
$bytes = [System.IO.File]::ReadAllBytes($p)
$hasBom = ($bytes[0] -eq 0xEF -and $bytes[1] -eq 0xBB -and $bytes[2] -eq 0xBF)
$nonAscii = ($bytes | Where-Object { $_ -gt 127 }).Count
Write-Host "BOM=$hasBom, non-ASCII bytes=$nonAscii"
```

**规则**：
- `nonAscii = 0` → 安全，任何编码都能读
- `nonAscii > 0` 且 `BOM=False` → **危险**，PowerShell 5.1 会按 GBK 解码，中文必乱

---

## 2. 症状

### 2.1 报「字符串缺少终止符」

```
所在位置 ...\lan_forward.ps1:69 字符: 92
+ ... ress -notmatch '^(127\.|169\.254\.|172\.(1[6-9]|2[0-9]|3[01])\.)' } |
+                                                                     ~~~~~
字符串缺少终止符: '。
所在位置 ...\lan_forward.ps1:20 字符: 87
+ ... l.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
+                                                                         ~
语句块或类型定义中缺少右“}”。
+ CategoryInfo          : ParserError: (:) [], ParentContainsErrorRecordException
    + FullyQualifiedErrorId : TerminatorExpectedAtEndOfString
```

**关键特征**：
- 报错行号**指向的位置看起来没问题**（引号是成对的）
- 同时报**两处不相关的错误**（第 69 行和第 20 行）
- 错误类型是 `ParserError` / `TerminatorExpectedAtEndOfString`

**为什么行号错乱**：中文被按 GBK 解码后变成乱码字节序列，其中某些字节恰好是引号或括号，
把字符串提前"闭合"了，导致解析器从那里开始错位，连累后面所有代码。

### 2.2 中文变问号或方块

```
[1/4] 获取 WSL IP ...        ← 正常应显示中文
[1/4] ?? WSL IP ...          ← 乱码
```

### 2.3 脚本"看起来没错"但就是不执行

有些情况下不报错，只是逻辑走偏（比如字符串比较失败），更难查。

---

## 3. 排查过程

### 步骤 1：确认是不是编码问题

```powershell
# 方式一：看字节
$bytes = [System.IO.File]::ReadAllBytes("脚本.ps1")
($bytes | Where-Object { $_ -gt 127 }).Count    # > 0 就有非 ASCII

# 方式二：看 PowerShell 版本（5.1 才有此问题）
$PSVersionTable.PSVersion
```

**判定**：
- `PSVersion` 主版本 = 5，且文件有非 ASCII 且无 BOM → **就是这个坑**
- PowerShell 7+（`pwsh`）默认按 UTF-8 读，不受影响

### 步骤 2：确认报错位置是否"无辜"

看报错行号对应代码，如果引号/括号明显是配对的，基本可以确定是编码错位而非逻辑错误。

### 步骤 3：用解析器验证语法（不执行）

```powershell
$errs = $null
[System.Management.Automation.PSParser]::Tokenize(
    (Get-Content -Raw "脚本.ps1"), [ref]$errs) | Out-Null
"parse errors = $($errs.Count)"
$errs | ForEach-Object { "line $($_.Token.StartLine): $($_.Message)" }
```

**注意**：这个检查本身也用同样的编码读取，所以**中文问题会在这里照样暴露**——
`parse errors` 不为 0 就是有问题。

---

## 4. 修复

### 方案 A（推荐）：改为纯 ASCII

把提示文字全改成英文，中文只留在注释里也建议去掉。

**本项目实际做法**：
```powershell
# 修改前（报错）
Write-Host "[1/4] 获取 WSL IP ..." -ForegroundColor Cyan

# 修改后（正常）
Write-Host "[1/4] Resolving WSL IP ..." -ForegroundColor Cyan
```

**验证**：
```bash
python -c "
from pathlib import Path
data = Path('脚本.ps1').read_bytes()
print('non-ascii bytes:', sum(1 for b in data if b > 127))
"
```
期望输出 `non-ascii bytes: 0`。

### 方案 B：加 UTF-8 BOM

如果必须保留中文：

```powershell
$content = Get-Content -Raw "脚本.ps1" -Encoding UTF8
$utf8Bom = New-Object System.Text.UTF8Encoding $true
[System.IO.File]::WriteAllText("脚本.ps1", $content, $utf8Bom)
```

或用 Python：
```python
from pathlib import Path
p = Path("脚本.ps1")
text = p.read_text(encoding="utf-8")
p.write_text(text, encoding="utf-8-sig")   # utf-8-sig 会写 BOM
```

**验证 BOM 存在**：
```powershell
$b = [System.IO.File]::ReadAllBytes("脚本.ps1")
"BOM: " + ($b[0] -eq 0xEF -and $b[1] -eq 0xBB -and $b[2] -eq 0xBF)
```

### 方案 C：改用 PowerShell 7

`pwsh`（PowerShell 7+）默认按 UTF-8 读取，没有这个问题。
但需要目标机器装了 PowerShell 7，不适合"给同事一键跑"的场景。

---

## 5. 验证

```powershell
# 1) 语法解析无错误
$errs = $null
[System.Management.Automation.PSParser]::Tokenize((Get-Content -Raw "脚本.ps1"), [ref]$errs) | Out-Null
if ($errs.Count -eq 0) { "SYNTAX OK" } else { $errs | ForEach-Object { $_.Message } }

# 2) 实际执行
powershell -ExecutionPolicy Bypass -File "脚本.ps1"
```

**本项目修复后实测**：
```
非 ASCII 字节: 0
PowerShell 解析器: 0 错误（359 tokens）— SYNTAX OK
```

---

## 6. 如果这步失败

| 症状 | 下一步 |
|---|---|
| 改成英文后仍报语法错 | 是真正语法错误，看报错行号 |
| 加了 BOM 还是乱码 | 检查是否用 `Get-Content`/`Set-Content` 中转导致 BOM 丢失 |
| 脚本能跑但中文显示成方块 | 控制台字体/代码页问题：`chcp 65001` 切 UTF-8 |
| `-ExecutionPolicy` 被组策略锁 | `Set-ExecutionPolicy -Scope Process Bypass` |

---

## 7. 推广：其他语言的同类问题

| 文件类型 | 同样风险 | 规避 |
|---|---|---|
| `.bat` / `.cmd` | cmd.exe 按 GBK 读，中文批处理必乱 | 纯 ASCII，或 `chcp 65001` + UTF-8 |
| `.ps1`（PS 5.1） | 本节所述 | 纯 ASCII 或带 BOM |
| `.sh`（Linux） | 无此问题（默认 UTF-8） | — |
| Python `.py` | 无此问题（PEP 263 默认 UTF-8） | — |

**通用原则**：跨平台/跨解释器的脚本，**提示信息用英文，中文只出现在数据里**。
