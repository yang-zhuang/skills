# fast-file-sync

一句话：把 NAS、本地磁盘、U 盘上的大批文件快速搬到另一处，并且搬完能证明没丢没坏。

Windows 专用，核心是 robocopy 多线程。全程只用 Windows 自带的 PowerShell 和 robocopy，不需要安装任何东西。

## 目录结构

```
fast-file-sync/
├── SKILL.md                      入口：何时用、铁律、执行流程
├── README.md                     本文件：面向新手的用法说明
├── references/
│   ├── scenarios.md              四种复制方向的差异与参数选择依据
│   └── verify.md                 三层校验、robocopy 退出码、常见坑
└── scripts/
    ├── fast_copy.ps1             执行复制（多线程 robocopy 封装）
    ├── monitor_progress.ps1      独立进度监控（每 15 秒刷新）
    └── verify_copy.ps1           复制结果校验
```

## 先记住四句话

1. NAS → 本地：`/MT:32`
2. 本地 → NAS：`/MT:16~32`
3. 本地 → U 盘：`/MT:4~8`，加 `/FFT`
4. U 盘 → 本地：`/MT:8~16`，加 `/FFT`，复制完安全弹出再拔

详细原因看 `references/scenarios.md`。简单说：**网络端怕往返延迟，线程多点好；U 盘主控怕并发，线程少点好。**

## 三步用法

### 第一步：先看看命令长什么样

```powershell
powershell -ExecutionPolicy Bypass -File scripts/fast_copy.ps1 `
  -Source '\\NAS\share\设备证书' `
  -Destination 'D:\backup\设备证书' `
  -Profile nas -WhatIf
```

`-WhatIf` 只打印命令不执行。确认路径没写错再去掉它。

### 第二步：执行复制

```powershell
powershell -ExecutionPolicy Bypass -File scripts/fast_copy.ps1 `
  -Source '\\NAS\share\设备证书' `
  -Destination 'D:\backup\设备证书' `
  -Profile nas `
  -MarkerPath 'D:\backup\copy_done.flag'
```

`Profile` 三个取值：`nas`（32 线程）、`local`（16 线程）、`usb`（4 线程 + `/FFT`）。想手动指定线程数就加 `-Threads 24`。

**另开一个终端**看进度：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/monitor_progress.ps1 `
  -Destination 'D:\backup\设备证书' `
  -TotalBytes 22152553779 `
  -TotalFiles 16827 `
  -MarkerPath 'D:\backup\copy_done.flag'
```

`TotalBytes` 和 `TotalFiles` 从源目录统计得到，只是用来算百分比。完成标记写好后监控会自动退出。

### 第三步：校验

```powershell
powershell -ExecutionPolicy Bypass -File scripts/verify_copy.ps1 `
  -Source '\\NAS\share\设备证书' `
  -Destination 'D:\backup\设备证书'
```

输出示例：

```
源文件数=16827 字节=22152553779
目标文件数=16827 字节=22152553779
字节差=0
缺失=0 多余=0 大小不一致=0
SHA256 抽样: 20 个文件 / 404.1 MB, 不一致=0
校验结果: 通过
```

要连文件内容逐个哈希（很慢，20GB 大概十几分钟）：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/verify_copy.ps1 -Source '<源>' -Destination '<目标>' -FullHash
```

如果源数据在复制后又变了，校验会报出"缺失/多余"，这是正常提示。直接重跑第二步的复制命令即可增量补齐，不会重传没变的文件。

## 正例与反例

**正例**：目标写到专门的子目录，不动父目录里已有的东西。

```powershell
# 源是 \\NAS\share\A，目标是 D:\backup\A，A 下面才是本次数据
-Source '\\NAS\share\A' -Destination 'D:\backup\A'
```

**反例 1**：把目标写成父目录，数据会散落到别处，还可能和别的业务数据混在一起。

```powershell
-Source '\\NAS\share\A' -Destination 'D:\backup'    # 错
```

**正例**：增量同步直接重跑同一条命令。robocopy 会跳过已存在且相同的文件。

**反例 2**：为了"强制刷新"加 `/MIR`。它会删除目标端所有源端没有的文件，包括别人放进去的资料。

**反例 3**：把退出码 1 当失败。robocopy 的 1 表示"有文件被复制成功"，是正常的。≥8 才是失败。

## 常见坑

- **`/LOG:` 后面跟中文路径会报参数非法**。实测踩过。让输出走控制台，别写日志到中文路径。
- **`/Z` 断点续传模式会明显变慢**，别用。重跑同一条命令本身就是续传。
- **`/J` 和 `/MT` 互斥**。只有几个超大文件时才考虑 `/J`，批量小文件不要碰。
- **U 盘拔之前先安全弹出**，复制结束不代表缓存已刷盘。
- **FAT32 单文件不能超过 4GB**，拷之前先确认。
- **路径超过 260 字符**会让 Windows API 失败。先统计最长路径，太长就缩短目录层级。
- **PowerShell 脚本要保存成 UTF-8 with BOM**。Windows PowerShell 5.1 按 ANSI 读无 BOM 的 `.ps1`，中文会变乱码甚至破坏语法。本包脚本已带 BOM，重写时保留。
- **别用 Python 遍历网络目录**。实测同样 1.6 万个文件，Python 走 SMB 要 238 秒，PowerShell 只要 39 秒。

## 实测基线

2026-11-26 从 NAS 同步一批设备证书资料到本地：

| 指标 | 数值 |
|---|---|
| 文件数 / 大小 | 16827 个 / 20.63 GB |
| 参数 | `robocopy /E /MT:32 /R:2 /W:2` |
| 耗时 | 12 分 24 秒 |
| 平均速度 | 28.4 MB/s |
| 单线程枚举耗时 | 39.3 秒 |
| 失败 / 校验不符 | 0 / 0 |

千兆网理论上限约 115 MB/s，实测 28 MB/s 的瓶颈是大量中小文件的元数据往返加双方机械盘随机读写。这种情况下加线程到 64/128 收益很小。想再快只能升级链路或换 SSD。
