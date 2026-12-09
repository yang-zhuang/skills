# 02 · Python 环境与网络（3.14 不兼容、代理、wheel 源）

> 覆盖：Ubuntu 26.04 自带 Python 3.14 装不上 `paddlepaddle-gpu`、WSL 内 pip 不走 Windows 代理、cu126 索引、官方文档版本号写错。

---

## 1. 如何避免（事前）

部署前先跑这两条，任一不合就直接按本文处理，别等装一半失败：

```bash
# ① Python 版本必须在 3.9–3.13
python3 --version

# ② pip 能不能连通（WSL 内默认不走 Windows 代理）
timeout 20 python3 -m pip download --no-deps -d /tmp/piptest six -q && echo "pip OK" || echo "pip FAIL"
```

**记住两个硬约束**：

| 约束 | 值 | 来源 |
|---|---|---|
| PaddleOCR 支持的 Python | **3.9 – 3.13** | `paddleocr` 包元数据 |
| cu126 索引下 `paddlepaddle-gpu==3.2.1` 的轮子 | **cp39 – cp313** | 官方索引目录 |

→ **Ubuntu 26.04 自带的 3.14 两者都不支持。**

---

## 2. 症状

### 症状 1：装 GPU 版找不到轮子

```
$ python3 -m pip install paddlepaddle-gpu==3.2.1 -i https://www.paddlepaddle.org.cn/packages/stable/cu126/
ERROR: Could not find a version that satisfies the requirement paddlepaddle-gpu==3.2.1
       (from versions: none)
ERROR: No matching distribution found for paddlepaddle-gpu==3.2.1
```

**判定**：八成是 Python 3.14，轮子还没出。

### 症状 2：`paddleocr` 装上了但 import 报错

```
ModuleNotFoundError: No module named 'paddle'
# 或
ImportError: ... undefined symbol: ...
```

**判定**：装了 CPU 版、或版本不匹配、或 Python 版本不对。

### 症状 3：pip 卡住 / 超时

```
ERROR: Could not install packages due to an OSError: HTTPSConnectionPool(host='pypi.org', port=443):
Read timed out.
```

**判定**：WSL 内 pip 默认**不继承** Windows 代理，需手动配。

### 症状 4：`uv` 也超时

```
error: Request failed after 3 retries in 125.6s
  cause: Failed to fetch: https://pypi.org/simple/cbor2/
  cause: operation timed out
```

**判定**：同上，需要走镜像或代理。

---

## 3. 排查过程

### 步骤 1：确认 Python 版本

```bash
python3 --version
python --version 2>/dev/null || echo "no python"
```

**本项目实测**：`Python 3.14.0`（Ubuntu 26.04 自带）。

### 步骤 2：确认可用的 Python 版本

```bash
ls /usr/bin/python3.* 2>/dev/null
command -v uv && uv python list 2>/dev/null | head
```

**若只有 3.14** → 需要装 3.12（见第 4 节）。

### 步骤 3：确认网络路径

```bash
# WSL 内的网关（Windows 侧地址）
GW=$(grep nameserver /etc/resolv.conf | awk '{print $2}' | head -1)
echo "gateway=$GW"

# Windows 代理端口（本项目用 7897，Clash 默认端口）
timeout 5 bash -c "cat < /dev/null > /dev/tcp/$GW/7897" && echo "proxy port open" || echo "proxy port closed"
```

**本项目实测**：`gateway=172.30.176.1`，端口 7897 开放。
**注意**：网关 IP **每次 WSL 重启可能变**，所以脚本里要动态取，不能写死。

### 步骤 4：确认 pip 配置

```bash
cat ~/.config/pip/pip.conf 2>/dev/null || echo "no pip.conf"
```

---

## 4. 修复

### 4.1 装 Python 3.12（推荐 uv，最快最干净）

```bash
export PATH="$HOME/.local/bin:$PATH"

# 若没有 uv
command -v uv || curl -LsSf https://astral.sh/uv/install.sh | sh

# 装 3.12（实测约 14 分钟，取决于网络）
uv python install 3.12

# 建 venv
uv venv --python 3.12 "$HOME/venvs/paddleocr"
source "$HOME/venvs/paddleocr/bin/activate"
python --version     # 期望 Python 3.12.x
```

**预期输出**：
```
Using CPython 3.12.16
Creating virtual environment at: /home/yz/venvs/paddleocr
```

### 4.2 配代理（WSL 内 pip 不走 Windows 代理）

```bash
GW=$(grep nameserver /etc/resolv.conf | awk '{print $2}' | head -1)

mkdir -p ~/.config/pip
cat > ~/.config/pip/pip.conf <<EOF
[global]
proxy = http://${GW}:7897
timeout = 120
EOF

cat ~/.config/pip/pip.conf
```

**验证**：
```bash
timeout 30 pip download --no-deps -d /tmp/piptest six -q && echo "pip OK"
```

### 4.3 用国内镜像（不需要代理时更快）

```bash
export UV_DEFAULT_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple
# 或 pip:
pip install -U pip -i https://pypi.tuna.tsinghua.edu.cn/simple
```

**实测对比**：走代理拉 `pypi.org` → 125 秒超时；换清华源 → **4.6 秒解析完成**。

### 4.4 装 PaddlePaddle GPU + PaddleOCR

```bash
source ~/venvs/paddleocr/bin/activate

# 系统依赖（缺了 import 会报 libGL/libgomp 找不到）
sudo apt-get update
sudo apt-get install -y libgl1 libgomp1

# GPU 运行时（索引和版本读 config/versions.env）
source /path/to/skill/config/versions.env
pip install "paddlepaddle-gpu==${PADDLE_GPU_VERSION}" -i "${PADDLE_GPU_INDEX}"

# PaddleOCR
pip install -U "paddleocr[doc-parser]${PADDLEOCR_PKG_RANGE}"
```

**注意版本区间的写法**：`PADDLEOCR_PKG_RANGE=">=3.8.0,<4.0.0"`，拼出来是
`"paddleocr[doc-parser]>=3.8.0,<4.0.0"`。

**关于 3.9.0 的坑**：官方 PaddleOCR-VL-1.8 介绍页写 `paddleocr[doc-parser]>=3.9.0,<4.0.0`，
但 **2026-12-07 实测 PyPI 最新只有 3.8.0，没有 3.9.0**。正文又说「3.8.0 默认使用 VL-1.8」，
所以 **3.8.0 才是可验证的正确版本**。用 `>=3.8.0` 可以两边都兼容。

---

## 5. 验证

```bash
source ~/venvs/paddleocr/bin/activate

python - <<'PY'
import paddle, paddleocr
print("paddle      :", paddle.__version__)
print("compiled_cuda:", paddle.device.is_compiled_with_cuda())
print("paddleocr   :", paddleocr.__version__)
paddle.set_device("gpu:0")
print("device      :", paddle.device.get_device())
paddle.utils.run_check()
PY
```

**预期输出**：
```
paddle      : 3.2.1
compiled_cuda: True
paddleocr   : 3.8.0
device      : gpu:0
PaddlePaddle works well on 1 GPU.
```

**若 `compiled_cuda: False`** → 装成了 CPU 版，卸载重装 GPU 版。

---

## 6. 如果这步失败

| 症状 | 下一步 |
|---|---|
| `uv python install` 卡住 | 设 `UV_DEFAULT_INDEX` 为清华源；或 `uv python install 3.12 --mirror` |
| pip 报 `No matching distribution` 且版本确认是 3.12 | 索引写错（cu126 vs cu118），核对 `config/versions.env` |
| `import paddle` 报 `libGL.so.1` 找不到 | `sudo apt-get install -y libgl1` |
| 报 `libgomp.so.1` 找不到 | `sudo apt-get install -y libgomp1` |
| `run_check()` 报 GPU 检测失败 | 回到 `01-wsl-setup.md` 确认 GPU 直通 |
| 代理端口通但 pip 仍超时 | 试镜像源替代代理（4.3） |

---

## 7. 环境记录（本项目实测）

| 项 | 值 |
|---|---|
| 发行版自带 Python | 3.14.0（不支持） |
| 实际使用 | 3.12.16（uv 安装，路径 `~/.local/share/uv/python/cpython-3.12.16-linux-x86_64-gnu/`） |
| venv 位置 | `/home/yz/venvs/paddleocr` |
| paddlepaddle-gpu | 3.2.1（cu126） |
| paddleocr | 3.8.0 |
| WSL 网关 | 172.30.176.1（动态，会变） |
| 代理端口 | 7897 |
| uv 拉 pypi.org | 125s 超时（不可用） |
| 清华源 | 4.6s 解析成功 |
