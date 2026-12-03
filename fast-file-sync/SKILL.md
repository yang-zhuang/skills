---
name: fast-file-sync
description: 在 Windows 上把 NAS、本地磁盘、U 盘之间的大量文件快速复制或增量同步，按介质选并发数，并在复制后做文件数、逐文件大小、SHA256 抽样三层校验。This skill should be used when 用户要求"把 NAS 数据同步到本地 / 复制到 NAS / 本地拷到 U 盘 / U 盘导入到本地 / 大量小文件复制太慢 / robocopy 怎么用 / 复制完怎么校验"。关键词：NAS 同步、robocopy、多线程复制、批量复制、U 盘复制、增量同步、文件校验、SHA256、断点续传。
agent_created: true
---

# 快速文件同步（Windows）

用 robocopy 多线程把大批量文件在 NAS、本地磁盘、U 盘之间搬过去，并且能拿出证据证明没丢没坏。

## 何时用本 skill

- 用户要把一个目录（尤其含几百到几万个文件）从一个位置搬到另一个位置；
- 用户说"复制太慢""同步 NAS""拷到 U 盘""怎么校验复制结果"；
- 用户要定期增量同步，不希望每次全量重传。

**不用**的场景：单个超大文件的简单拷贝（直接复制即可）、需要双向冲突合并（那是同步软件的事）、跨系统 rsync 场景。

## 四个方向的一句话结论

| 方向 | 同理吗 | 推荐并发 | 关键差别 |
|---|---|---|---|
| NAS → 本地 | 基准场景 | `/MT:32` | 瓶颈是网络往返 + NAS 元数据，32 线程已够 |
| 本地 → NAS | 基本同理 | `/MT:16~32` | 瓶颈变成 NAS 端的写入，线程过多反而拖慢 |
| 本地 → U 盘 | **不同理** | `/MT:4~8` | 无网络延迟，瓶颈是 U 盘主控随机写；加 `/FFT` |
| U 盘 → 本地 | **部分同理** | `/MT:8~16` | 读比写快；同样加 `/FFT`，复制完先安全弹出再拔 |

详细原因与实测数据见 `references/scenarios.md`。

## 铁律（不可违背）

1. **只用 robocopy**，不用资源管理器拖拽、`cp`、`Copy-Item`。后三者单线程，一万个文件光元数据就要多花几十秒。
2. **禁止 `/MIR`**。它会删除目标端多出来的文件，用户没要求删除就必须用 `/E`。
3. **必须写 `/R:2 /W:2`**。robocopy 默认重试 100 万次、每次等 30 秒，一次读错就能挂几个小时。
4. **正确解读退出码**：0–7 都是成功（1 = 有文件被复制，属于正常），≥8 才是失败。不要把 1 当错误。
5. **复制完必须校验**：文件数、总字节、逐文件路径+大小、SHA256 抽样。robocopy 自己的 "0 mismatch" 只比大小和时间戳，不等于内容一致。
6. **U 盘场景必须加 `/FFT`**：U 盘常见 FAT32/exFAT，时间戳只有 2 秒精度，不加会误判导致下次重复复制。
7. **不在脚本里写死本机路径**：路径一律通过参数传入，例子只放占位符。
8. **不清理目标目录的已有数据**：目标往往是父目录，里面可能有别的业务数据，只往指定子目录写。

## 执行流程

### 1. 侦察（每次开始先做）

- 确认源、目标路径可访问（`Test-Path -LiteralPath`），目标盘剩余空间大于源数据；
- 统计源文件数、总字节、大小分布、最长路径字符数；
- 最长路径超过 260 字符时先提醒用户，必要时改用 `\\?\` 长路径前缀；
- 判断介质类型（网络路径 = NAS，可移动盘符 = U 盘，普通本地盘 = 本地）。

### 2. 选参数

按上表选 `/MT` 数值。默认参数组合：

```
robocopy <源> <目标> /E /MT:<n> /R:2 /W:2 /NFL /NDL /NP
```

U 盘相关再加 `/FFT`。**不要**用 `/LOG:` 指向含中文的路径——实测会触发 robocopy 参数解析失败；让输出直接走控制台即可。

### 3. 执行复制

用 `scripts/fast_copy.ps1`。它负责建目标目录、拼 robocopy 参数、检查退出码、可选写完成标记。

### 4. 报告进度

长任务要实时反馈。在另一个终端/任务里跑 `scripts/monitor_progress.ps1`，每 15 秒输出已完成文件数、字节数、瞬时速度和预计剩余时间，靠完成标记自动停止。

在 WorkBuddy 里不要用 `Start-Job` 或 `Start-Process` 派生后台进程——安全策略会拦截。改成两个独立的后台任务：一个跑复制并写标记，一个跑监控并等标记。

### 5. 校验

用 `scripts/verify_copy.ps1`。默认做三层校验；用户要求"字节级/哈希级验证"时加 `-FullHash` 做全量哈希。校验细节见 `references/verify.md`。

## 脚本速查

| 脚本 | 用途 | 典型调用 |
|---|---|---|
| `scripts/fast_copy.ps1` | 多线程复制 | `powershell -ExecutionPolicy Bypass -File scripts/fast_copy.ps1 -Source '<源>' -Destination '<目标>' -Profile nas` |
| `scripts/monitor_progress.ps1` | 独立进度监控 | `powershell -ExecutionPolicy Bypass -File scripts/monitor_progress.ps1 -Destination '<目标>' -TotalBytes <字节数> -MarkerPath '<标记文件>'` |
| `scripts/verify_copy.ps1` | 三层校验 | `powershell -ExecutionPolicy Bypass -File scripts/verify_copy.ps1 -Source '<源>' -Destination '<目标>'` |

## 已知坑（来自实战）

- **单线程枚举本身就慢**：1.6 万个文件的网络目录，单线程枚举耗时约 39 秒。robocopy `/MT` 会并行枚举，这部分收益已经包含在内。
- **32 线程跑满但速度只有 28 MB/s**：千兆网理论上限约 115 MB/s。这是因为大量中小文件的元数据往返 + 双方机械盘随机读写。此时瓶颈不在线程数，加到 64/128 几乎无收益；要再快只能升级链路（万兆 / SMB 多通道）或换 SSD。
- **`/Z` 断点续传模式会明显变慢**：不要用。robocopy 重跑同一条命令时会自动跳过已复制且相同的文件，天然可续传。
- **`/J` 与 `/MT` 互斥**：`/J` 只适合单个大文件顺序读写的场景，批量小文件不要碰。
- **U 盘拔之前必须安全弹出**：复制结束不等于缓存已刷盘，尤其大文件写完立刻拔容易丢数据。
- **PowerShell 脚本必须保存为 UTF-8 with BOM**：Windows PowerShell 5.1 按 ANSI 读取无 BOM 的 `.ps1`，中文会解码成乱码并破坏引号语法。本包的三个 `.ps1` 已带 BOM，重写时务必保留。
- **不要用 Python 遍历网络目录**：实测 `os.walk` + `getsize` 走 SMB 要 238 秒，`scandir` 递归也要 238 秒，而 PowerShell `Get-ChildItem` 只要 39 秒。校验脚本所以用 PowerShell。
