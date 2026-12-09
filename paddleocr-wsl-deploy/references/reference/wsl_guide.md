# WSL 安装与 Windows 访问指南

## 一、安装前提

- Windows 11，或 Windows 10 版本 2004 及以上（内部版本 19041+）。
- 管理员权限：`wsl --install` 会启用“适用于 Linux 的 Windows 子系统”和“虚拟机平台”功能，并需要重启。
- 磁盘：C 盘需预留发行版空间；PaddleOCR 模型首次下载还会占用数 GB。

## 二、检测与安装

检测（Git Bash 中运行 `scripts/install/check_wsl.sh`，或直接敲命令）：

```bash
wsl --version     # 看 WSL 本身版本
wsl --status      # 看默认发行版与状态
wsl -l -v         # 列出已注册发行版
```

三种结果：
- `wsl.exe` 找不到 → 没装，走安装。
- 有 `wsl.exe` 但 `wsl -l -v` 无发行版 → 只装发行版。
- 有发行版且状态 Running/Stopped → 可直接使用。

安装命令（管理员 PowerShell）：

```powershell
wsl --install -d Ubuntu-24.04
```

若只想装 WSL 不想装发行版：`wsl --install --no-distribution`；之后再单独 `wsl --install -d Ubuntu-24.04`。

首次进入发行版会要求设置 Linux 用户名和密码：

```bash
wsl -d Ubuntu-24.04
```

## 三、Windows 访问 WSL 的四种方式

### 1. 命令行进入

```bash
wsl -d Ubuntu-24.04
wsl -d Ubuntu-24.04 -- python3 --version   # 直接在 WSL 内执行单条命令
```

### 2. 资源管理器访问文件

在资源管理器地址栏输入：

```
\\wsl$\Ubuntu-24.04\home\<你的用户名>
```

也可以在 WSL 内用 `explorer.exe .` 从当前目录打开 Windows 资源管理器。

注意：不要跨文件系统保存关键工作数据。Windows 盘挂在 WSL 的 `/mnt/c/`，从 `/mnt/c` 运行 Linux 程序会比 WSL 原生文件系统（ext4）慢；把虚拟环境和模型放在 WSL 原生目录（如 `~/`）更快。

### 3. 访问 WSL 里跑的服务（端口转发）

WSL2 默认支持 localhost 转发：在 WSL 内监听 `127.0.0.1:8118`，Windows 侧浏览器直接开 `http://localhost:8118` 即可。

连不上时按顺序排查：
1. 服务是否绑定到 `127.0.0.1` 或 `0.0.0.0`。若 Windows 侧访问不到，改成 `--host 0.0.0.0`。
2. Windows 防火墙是否放行该端口。
3. `%USERPROFILE%\.wslconfig` 中是否关闭了转发：

```ini
[network]
localhostForwarding=true
```

4. 用 `wsl hostname -I` 取 WSL 的 IP，Windows 侧直接用该 IP 访问，绕开转发。

### 4. VS Code 远程开发

安装 VS Code 的 “Remote - WSL” 扩展，然后在 WSL 终端里：

```bash
code .
```

即可用 Windows 上的 VS Code 编辑 WSL 内文件、在 WSL 内跑解释器和终端。

## 四、GPU 直通（NVIDIA）

1. Windows 侧安装支持 WSL 的 NVIDIA 驱动（版本要支持 CUDA 12.6+）。
2. WSL2 内不需要再装 Linux 版 NVIDIA 驱动，也不要在 WSL 里装。
3. 在 WSL 内验证：

```bash
nvidia-smi
```

能列出显卡说明直通成功；列不出来就退回 CPU 路线，或检查 Windows 驱动版本。

Docker 走 GPU 需要 NVIDIA Container Toolkit；官方 Docker 镜像要求 Docker >= 19.03、驱动支持 CUDA 12.6+。

## 五、常见问题

| 现象 | 处理 |
| --- | --- |
| `wsl --install` 提示需管理员 | 用管理员 PowerShell 重跑 |
| 装完没重启 | 重启后发行版才可用 |
| `wsl -l -v` 显示无发行版 | 单独 `wsl --install -d Ubuntu-24.04` |
| Windows 访问不到 WSL 服务 | 见第三节第 3 点，改 `0.0.0.0` 或查防火墙 / `.wslconfig` |
| WSL 里 `nvidia-smi` 无输出 | 检查 Windows 驱动；不要装 Linux 驱动 |
| 从 `/mnt/c` 跑很慢 | 把虚拟环境和模型移到 WSL 原生目录 |
| 中文乱码 | WSL 终端设为 UTF-8；采集脚本已用 `errors="replace"` 容错 |
