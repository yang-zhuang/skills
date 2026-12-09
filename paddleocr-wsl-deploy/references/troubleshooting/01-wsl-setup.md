# 01 · WSL 安装与访问

> 覆盖：`wsl.exe` 被沙箱黑名单拦截、`wsl --list` 打出 usage、`0x80070005`、首次启动必须手动。

---

## 1. 如何避免（事前）

**先确认一件事：本机的智能体沙箱把 `wsl.exe` 列入程序黑名单了吗？**

```bash
# 在 WorkBuddy / 智能体环境里执行
wsl.exe --list
```

**预期**：正常输出发行版列表。
**若返回**：
```
PROGRAM BLOCKED BY SECURITY POLICY - The sandbox prevented a program on the configured
Program Blacklist from starting: - wsl.exe (C:\WINDOWS\system32\wsl.exe)
```
→ **这个环境里所有 `wsl.exe` 调用都会被拒，包括 Bash 和 PowerShell 两个通道。**
Bash 会返回 `Command rejected by command safety deny rule`，PowerShell 返回
`程序"wsl.exe"无法运行: 拒绝访问`，错误码 `0x80070005`。

**规避方式**：WSL 的安装和首次启动**必须由用户在普通 PowerShell 里手动做**。不要尝试用子进程、`cmd /c start`、计划任务等方式绕——沙箱在进程创建层拦截，绕不过。

---

## 2. 症状

### 症状 1：`wsl.exe` 拒绝访问

```
程序"wsl.exe"无法运行: 拒绝访问。所在位置 行:1 字符:1
+ wsl -d Ubuntu -u yz -- bash -lc "..."
    + CategoryInfo          : ResourceUnavailable: (:) [], ApplicationFailedException
    + FullyQualifiedErrorId : NativeCommandFailed

PROGRAM BLOCKED BY SECURITY POLICY - ... wsl.exe ...
```

**判定**：沙箱黑名单。不是你命令写错了，也不是 WSL 没装。

### 症状 2：`wsl --list` 打出 usage 而不是列表

```
用法: wsl.exe [参数] [命令] ...
```

**判定**：两种可能
- 网络/代理不通（`--list --online` 也失败）
- 旧版 Windows 自带的 inbox `wsl.exe` 行为异常

**区分办法**：
```powershell
wsl --list --online     # 能列出可安装发行版 → 网络通，问题是版本
wsl --status            # 看默认版本和内核版本
```

### 症状 3：`0x80070005`（拒绝访问）在 `wsl --install` 时

**判定**：没用管理员权限，或者被安全软件拦。

---

## 3. 排查过程

### 步骤 1：确认 Windows 版本与虚拟化

```powershell
winver                          # 需要 Windows 10 2004+ 或 Windows 11
systeminfo | Select-String "Hyper-V"
```

**预期**：版本号 ≥ 19041。
**若虚拟化被禁用**：进 BIOS 开启 VT-x / AMD-V，Windows 功能里启用「虚拟机平台」。

### 步骤 2：确认是不是沙箱拦截（而不是 WSL 缺失）

```powershell
# 用完整路径调一次
& "$env:WINDIR\System32\wsl.exe" --status
```

**预期**：正常输出。
**若仍报 PROGRAM BLOCKED** → 确认是黑名单，跳到第 4 节「修复」。

### 步骤 3：确认网络/代理

```powershell
wsl --list --online
```

**实测现象**（本项目环境）：代理端口 7897 可用时能列出 Ubuntu 发行版；代理未开时超时。
**结论**：`--list --online` 能列出 = 网络通。

---

## 4. 修复

### 情况 A：沙箱拦截 → 用户手动执行

**必须由用户在普通 PowerShell（非智能体终端）里跑：**

```powershell
# 1. 以管理员身份打开 PowerShell，启用所需功能
dism.exe /online /enable-feature /featurename:Microsoft-Windows-Subsystem-Linux /all /norestart
dism.exe /online /enable-feature /featurename:VirtualMachinePlatform /all /norestart

# 2. 重启电脑（必须，否则功能不生效）

# 3. 重启后安装 WSL2 内核 + Ubuntu（--web-download 绕过微软商店）
wsl --update
wsl --install -d Ubuntu --web-download

# 4. 设置默认版本为 2
wsl --set-default-version 2
```

**预期输出（第 3 步）**：
```
正在下载: Ubuntu
正在安装: Ubuntu
已成功安装分发。可以通过 "wsl.exe -d Ubuntu" 启动它
```

### 情况 B：`--list` 打 usage → 换用完整路径 + 先 update

```powershell
& "$env:WINDIR\System32\wsl.exe" --update
& "$env:WINDIR\System32\wsl.exe" --install -d Ubuntu --web-download
```

### 情况 C：商店不可用

用 `--web-download` 参数（从微软 CDN 直接下，不经过商店），或用离线 `appx`/`msi` 包。

---

## 5. 验证

```powershell
wsl --list --verbose
```

**预期输出**：
```
  NAME      STATE           VERSION
* Ubuntu    Running         2
```

```powershell
# WSL 内确认能跑命令
wsl -d Ubuntu -u <user> -- bash -lc "uname -a && python3 --version"
```

**预期**：打印 Linux 内核信息与 Python 版本（Ubuntu 26.04 会是 3.14 —— 正常，见 `02-python-env.md`）。

**GPU 直通确认**（下一步的前提）：
```powershell
wsl -d Ubuntu -u <user> -- nvidia-smi -L
```

**预期**：
```
GPU 0: NVIDIA GeForce RTX 3050 (UUID: GPU-xxxx)
```

**若这里就没有 GPU** → 先解决 GPU 直通（更新 Windows 驱动到带 WSL 支持的新版），不要往下走。

---

## 6. 如果这步失败

| 症状 | 下一步 |
|---|---|
| `wsl --install` 报 `0x80370102` | BIOS 虚拟化未开，或 Hyper-V 冲突 |
| `wsl --install` 报 `0x8007019e` | Windows 功能没启用完，重跑 `dism` 后重启 |
| Ubuntu 启动后无网络 | 检查 `/etc/resolv.conf`，或 `wsl --shutdown` 重启 |
| `nvidia-smi` 在 WSL 里找不到 | Windows 驱动太旧（需 470+），更新驱动；不要试图在 WSL 里装 Linux 显卡驱动 |
| 一切正常但仍无法从智能体调用 | 沙箱黑名单，只能用户手动，见第 1 节 |

---

## 7. 环境记录（本项目实测）

| 项 | 值 |
|---|---|
| 宿主 | Windows（DESKTOP-M4GH5DO） |
| WSL | WSL2，systemd 可用（`ps -p 1 -o comm=` 返回 `systemd`） |
| 发行版 | Ubuntu 26.04 |
| 自装 Python | 3.14（超出 PaddleOCR 支持范围，见 02） |
| GPU 直通 | RTX 3050 6144 MiB，驱动 595.79，CC 8.6 |
| 沙箱限制 | `wsl.exe` 在 Program Blacklist 中，Bash/PowerShell 均被拒 |
