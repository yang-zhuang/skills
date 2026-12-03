# 复制结果校验

robocopy 自己的汇总里写着 "0 mismatch"，但它只比较文件名、大小和时间戳，**不读文件内容**。要证明复制正确，必须独立校验。

## 三层校验

| 层级 | 检查内容 | 耗时 | 脚本对应 |
|---|---|---|---|
| 1. 总量 | 源文件数、目标文件数、总字节数 | 秒级（本地） | `verify_copy.py` 自动 |
| 2. 逐文件 | 按相对路径配对，比对每个文件大小，检查缺失/多余 | 分钟级（万级文件） | `verify_copy.py` 自动 |
| 3. 内容 | SHA256 抽样或全量 | 抽样分钟级，全量与数据量成正比 | `--hash-sample N` / `--full-hash` |

默认抽样策略：最大的 10 个文件 + 固定随机种子抽 10 个。最大文件优先，因为它们一旦损坏影响最大；固定种子保证结果可复现。

用户明确说"字节级/哈希级对比"时，加 `--full-hash` 做全量哈希。20GB 全量哈希在机械盘上通常要十几分钟，先告知用户。

## robocopy 退出码

| 退出码 | 含义 | 处理方式 |
|---|---|---|
| 0 | 无文件被复制 | 正常 |
| 1 | 文件已成功复制 | 正常，不是错误 |
| 2 | 目标端有额外文件被删除 | 用了 `/MIR` 才会出现，检查是否误删 |
| 3 | 有文件被复制且有额外文件被删除 | 同上 |
| 4~7 | 上述情况的组合 | 查看详细日志 |
| ≥8 | 复制失败 | 必须排查，通常是权限或路径问题 |

**常见错误**：把退出码 1 当成失败。PowerShell 里 robocopy 返回 1 时 `$LASTEXITCODE` 也是 1，`fast_copy.ps1` 已按 0–7 成功处理。

## 校验脚本用法

```powershell
# 默认：三层，SHA256 抽样 20 个
powershell -ExecutionPolicy Bypass -File scripts/verify_copy.ps1 -Source '<源目录>' -Destination '<目标目录>'

# 指定抽样数
powershell -ExecutionPolicy Bypass -File scripts/verify_copy.ps1 -Source '<源>' -Destination '<目标>' -HashSample 50

# 全量哈希（慢，但最彻底）
powershell -ExecutionPolicy Bypass -File scripts/verify_copy.ps1 -Source '<源>' -Destination '<目标>' -FullHash
```

退出码 0 = 全部通过，1 = 有不一致。

**为什么用 PowerShell 而不是 Python**：实测同一批 1.6 万个网络文件，Python `os.walk` + `getsize` 耗时 238 秒，`scandir` 递归同样 238 秒，PowerShell `Get-ChildItem` 只要 39 秒。Python 逐层走 SMB 的开销远大于原生枚举。

## 校验时的注意点

- **相对路径要按源/目标的根目录对齐**。如果源是 `\\NAS\share\A`、目标是 `D:\backup\A`，比对的是 `A` 下面的相对路径，不要把 `A` 本身算进去。
- **长路径**：Windows API 对超过 260 字符的路径会失败。侦察阶段发现最长路径接近 260 时，先建议用户缩短目录层级，或改用 `\\?\` 前缀。
- **复制中不要校验**：文件可能正在写入，大小处于中间状态。等 robocopy 退出后再校验。
- **权限**：源文件若不可读，`getsize` 或哈希会抛异常，脚本会计入"无法读取"并报出来，不要静默跳过。
