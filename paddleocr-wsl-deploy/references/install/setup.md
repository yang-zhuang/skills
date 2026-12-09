# 部署流程（正向操作，从零到能跑）

> 本文是**顺利路径**。任何一步失败，看该步末尾的「出问题看」。
> 完整故障库在 [`../troubleshooting/README.md`](../troubleshooting/README.md)。

---

## 0. 前置检查（3 分钟）

```bash
# Windows 侧：WSL 装了吗
wsl --list --verbose

# WSL 内：有 GPU 吗
nvidia-smi -L

# 版本必须 3.9–3.13（Ubuntu 26.04 自带 3.14 不行）
python3 --version
```

| 结果 | 下一步 |
|---|---|
| WSL 没装 / `wsl.exe` 被沙箱拦 | → [`troubleshooting/01-wsl-setup.md`](../troubleshooting/01-wsl-setup.md) |
| `nvidia-smi` 找不到 GPU | → [`troubleshooting/01-wsl-setup.md`](../troubleshooting/01-wsl-setup.md) §5 |
| Python 是 3.14 | → 见下方 Step 1 |

---

## 1. 装 Python 3.12 + 建 venv

```bash
export PATH="$HOME/.local/bin:$PATH"
command -v uv || curl -LsSf https://astral.sh/uv/install.sh | sh

uv python install 3.12
uv venv --python 3.12 "$HOME/venvs/paddleocr"
source "$HOME/venvs/paddleocr/bin/activate"
python --version    # 期望 3.12.x
```

**出问题看**：[`troubleshooting/02-python-env.md`](../troubleshooting/02-python-env.md)

---

## 2. 配网络（WSL 内 pip 不走 Windows 代理）

```bash
GW=$(grep nameserver /etc/resolv.conf | awk '{print $2}' | head -1)

# 方案 A：走 Windows 代理
mkdir -p ~/.config/pip
printf '[global]\nproxy = http://%s:7897\ntimeout = 120\n' "$GW" > ~/.config/pip/pip.conf

# 方案 B：走国内镜像（更快，二选一）
export UV_DEFAULT_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple
```

**验证**：
```bash
timeout 30 pip download --no-deps -d /tmp/piptest six -q && echo "pip OK"
```

**出问题看**：[`troubleshooting/02-python-env.md`](../troubleshooting/02-python-env.md) §3

---

## 3. 装 PaddlePaddle GPU + PaddleOCR

```bash
source ~/venvs/paddleocr/bin/activate
source /path/to/skill/config/versions.env      # 版本全部从这里读

# 系统依赖
sudo apt-get update
sudo apt-get install -y libgl1 libgomp1

# GPU 运行时
pip install "paddlepaddle-gpu==${PADDLE_GPU_VERSION}" -i "${PADDLE_GPU_INDEX}"

# PaddleOCR
pip install -U "paddleocr[doc-parser]${PADDLEOCR_PKG_RANGE}"
```

**验证**：
```bash
python -c "
import paddle, paddleocr
paddle.set_device('gpu:0')
print(paddle.__version__, paddleocr.__version__, paddle.device.get_device())
paddle.utils.run_check()
"
```

**期望**：`3.2.1 3.8.0 gpu:0` + `PaddlePaddle works well on 1 GPU.`

**出问题看**：[`troubleshooting/02-python-env.md`](../troubleshooting/02-python-env.md) §5

---

## 4. 首次模型下载

```bash
source ~/venvs/paddleocr/bin/activate
python -c "
from paddleocr import PaddleOCRVL
PaddleOCRVL(pipeline_version='${PADDLEOCR_PIPELINE_VERSION}', device='gpu:0')
" 
```

**期望**：约 1.92GB 权重下载到 `~/.paddlex/official_models/PaddleOCR-VL-1.8/`

**核对**：
```bash
du -sh ~/.paddlex/official_models/PaddleOCR-VL-*
```

---

## 5. 选择运行方式

| | A：官方 pipeline + vLLM | B：本地 driver |
|---|---|---|
| 速度 | **9.6s/页** | 82.8s/页 |
| 图片导出 | ✅ 真实 jpg | ❌ 占位符 |
| 需要常驻服务 | 是（5.8GB 显存） | 否 |
| 显存要求 | vLLM 5.8GB + 版面模型 | 交替使用，峰值低 |
| **推荐** | ✅ 默认选这个 | 显存不够/不想常驻时 |

### 路线 A：装 vLLM 并起服务

```bash
# 独立 venv（不能和 paddleocr 共用，torch 版本冲突）
uv venv --python 3.12 "$HOME/venvs/vllm"
source "$HOME/venvs/vllm/bin/activate"
export UV_DEFAULT_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple

uv pip install vllm     # 实测 8.8GB

# 系统依赖：Triton JIT 需要 C 编译器
sudo apt-get install -y build-essential

# 起服务
bash scripts/serve/start_vllm.sh
```

**验证**：
```bash
curl -s http://127.0.0.1:8118/v1/models | head -c 200
nvidia-smi --query-gpu=memory.used --format=csv,noheader    # 期望 58xx MiB
```

**出问题看**：[`troubleshooting/04-vllm-startup.md`](../troubleshooting/04-vllm-startup.md)（5 个坑逐个对应）

### 路线 B：不装 vLLM，直接用本地 driver

无需额外步骤，跳到 Step 6。

---

## 6. 端到端验证（必做）

```bash
source ~/venvs/paddleocr/bin/activate

# 路线 A
python scripts/ocr/ocr_vllm.py --input <图片或PDF> --out ./ocr_out

# 路线 B
python scripts/ocr/ocr_document_gpu.py --input <图片或PDF> --out ./ocr_out
```

**通过标准（三条都要满足）**：

| # | 检查 | 期望 |
|---|---|---|
| 1 | 耗时 | A：单页 8~15s；B：单页 80~120s |
| 2 | GPU 利用率 | 跑的时候 `nvidia-smi` 出现 **60%+** 峰值 |
| 3 | 输出 | `.md` 非零字节，中文可读，有 `imgs/*.jpg`（仅 A） |

**出问题看**：
- 卡死 / 耗时超 5 分钟无输出 → [`troubleshooting/03-pipeline-stall.md`](../troubleshooting/03-pipeline-stall.md)
- 显存被占满但没任务 → [`troubleshooting/05-zombie-processes.md`](../troubleshooting/05-zombie-processes.md)

---

## 7. 版本自检（升级后或换机器时）

```bash
python scripts/diag/check_env.py
```

输出各项版本与 `config/versions.env` 的对照，不匹配会标 ✗。

---

## 部署耗时参考（本项目实测）

| 步骤 | 耗时 |
|---|---|
| uv 装 Python 3.12 | 约 14 分钟（网络依赖） |
| 装 paddlepaddle-gpu + paddleocr | 5~10 分钟 |
| 首次模型下载（1.92GB） | 3~8 分钟 |
| uv 装 vLLM（8.8GB） | 约 8 分钟 |
| 首次 vLLM 起服务（含 2GB 模型） | 约 3 分钟 |

**总计约 40~50 分钟**（不含排错）。
