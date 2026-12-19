# PATH 和系统工具：python3 / cmake / sudo 找不到

## 目的

回答「命令明明装了却提示找不到」这一类问题。AutoDL 容器有三条固定坑：

1. 非交互 SSH 下 `python3` / `pip` **不在 PATH**（真实在 `/root/miniconda3/bin`）→ 安装脚本转去 `apt` → `sudo: not found`
2. 系统工具版本偏旧（如 `cmake 3.22`，项目要 ≥3.24），**venv 里装了新版也不生效**
3. 容器里没有 `sudo` 二进制（是 root 但没有它）

> 相关页：读真实配额 → `磁盘和配额.md`；装依赖换源 → `装依赖换源.md`。

---

## 1. 非交互 SSH 下 Python 不在 PATH

远程实例的非交互 shell 里，`python3` / `pip` **不在 PATH** 中，真实位置通常是 conda/miniconda 下：

```
/root/miniconda3/bin/python3.12
```

不注入 PATH 会导致什么：安装脚本（如 Strata 的 `setup.sh`）找不到满足 `Python 3.10+ with venv` 的解释器，
于是尝试 `apt-get install`，而 AutoDL 容器虽然是 root 但**没有 `sudo` 二进制**，最终报：

```
Python 3.10+ with venv is needed; installing it (sudo will ask for your password) ...
setup.sh: 35: sudo: not found
```

**每条需要 Python 的命令都要先注入**：

```bash
export PATH=/root/miniconda3/bin:$PATH
python3 --version
```

> **为什么每条都要写**：shell MCP 的每次 `execute_command` 都是**全新非交互 shell**，
> 上一次 `export` 的变量不会保留。详见 `../shell-mcp/执行远端命令.md`。

---

## 2. 系统工具版本偏旧：`which` 先命中 `/usr/bin`

容器的**系统工具版本往往偏旧**。典型例子：系统 `cmake` 为 3.22.1，而项目要求 ≥ 3.24。

即便 requirements 里已经往 venv 装了 `cmake==4.4.3`，安装脚本仍可能用到系统旧版——
根因是很多脚本这样定位工具：

```python
p = shutil.which(name)   # 先按 PATH 搜索
```

而 Python venv **并不会修改 PATH**，于是 `shutil.which("cmake")` 先命中 `/usr/bin/cmake`（旧版），
venv 里的新版作为「兜底」反而永远轮不到。

**解法：把 venv 的 bin 放到 PATH 最前面**

```bash
export PATH=/root/code/<项目>/.venv/bin:/root/miniconda3/bin:$PATH
which cmake
cmake --version | head -1
```

确认 `which cmake` 指向 `.venv/bin/cmake`（4.x）后再重跑安装器。
多数安装器支持断点续跑（已完成的步骤会跳过），修好环境重跑即可。

---

## 3. 容器里通常缺的软件

容器镜像通常**不含**：

- `sudo`（是 root 但没有该二进制）→ 依赖 `sudo` 的安装脚本会失败
- 较新版本的系统工具（如系统 cmake 版本偏旧）→ 见上一节
- `aria2c`（2026-11-13 实测 `command -v aria2c` 为空）

应对思路：优先使用 **Python venv 提供的新版本工具**，并注意 **PATH 顺序**（venv 的 `bin` 要放在系统路径之前）。
下载工具的替代方案见 `下载代码和模型.md` 第 2.2 节。
