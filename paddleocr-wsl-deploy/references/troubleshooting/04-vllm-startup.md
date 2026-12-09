# 04 · vLLM 安装与启动（5 个坑）

> 覆盖：uv/pypi 超时、缺 gcc 导致 Triton 编译失败、flashinfer 头文件冲突、模型名 404、`mm_processor_kwargs` 被禁、6GB 显存参数。
>
> **前提**：这是绕过 [`03-pipeline-stall.md`](03-pipeline-stall.md) 的首选方案。vLLM 从 0.11.1 起原生支持 PaddleOCR-VL，**直接 serve HuggingFace 模型，不需要官方 Docker 镜像**。

---

## 1. 如何避免（事前）

装之前先把这三件事做掉，能省掉后面 4 个坑中的 3 个：

```bash
# ① 有 C 编译器吗（Triton JIT 必需，没有就会在启动时崩）
gcc --version || sudo apt-get install -y build-essential

# ② 磁盘够吗（vLLM + torch + CUDA 库实测 8.8GB）
df -h /home | tail -1

# ③ 用镜像源（pypi.org 在受限网络下会超时）
export UV_DEFAULT_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple
```

**vLLM 必须装在独立 venv**：它会 pin 自己的 torch 版本（实测 torch 2.14.0+cu130），
和 `paddleocr` 的依赖（paddlepaddle-gpu 3.2.1/cu126）冲突，**不能共用**。

---

## 2. 症状与坑（按出现顺序）

### 坑 1：uv/pip 拉 pypi.org 超时

```
error: Request failed after 3 retries in 125.6s
  cause: Failed to fetch: https://pypi.org/simple/cbor2/
  cause: operation timed out
```

**根因**：受限网络访问 pypi.org 不稳定，`http_proxy` 对 uv 不一定生效。

**修复**：
```bash
export UV_DEFAULT_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple
export UV_HTTP_TIMEOUT=300
uv pip install vllm
```

**实测**：改清华源后 **4.6 秒**解析出完整依赖树（vllm 0.34.0 + transformers 5.22.2 + triton 3.8.0 …）。

---

### 坑 2：`EngineCore failed to start` —— 因为没有 gcc

**症状**：服务启动约 3 分钟后崩，日志末尾：

```
RuntimeError: Engine core initialization failed. See root cause above. Failed core proc(s): {}
```

往上翻，真正的根因在很深的地方（容易被 `See root cause above` 掩盖）：

```
File ".../triton/runtime/build.py", line 66, in _build
    cc = _find_compiler(language)
```

**完整调用链**（从应用层到底层）：
```
EngineCore._initialize_kv_caches
  → gpu_worker.determine_available_memory
  → model_runner.profile_run            ← 启动时要做一次 profile 前向
  → encoder_runner.profile_encoder_cache
  → execute_mm_encoder → embed_multimodal → encode_image
  → vision_model.forward → encoder_layer → self_attn
  → apply_rotary_emb → ApplyRotaryEmb.apply
  → vllm_flash_attn/ops/triton/rotary.py: apply_rotary
  → triton/runtime/jit.py: self.run(...)
  → triton/runtime/driver.py: CudaUtils() → compile_module_from_file
  → triton/runtime/build.py: _find_compiler(language)      ← 崩在这里
```

**根因**：Triton 要把 CUDA kernel 的宿主侧驱动模块**编译成 .so**，需要 C/C++ 编译器。
Ubuntu 最小安装**没有 gcc**。

**验证**：
```bash
command -v gcc || echo "no gcc"
```

**修复**：
```bash
sudo apt-get update
sudo apt-get install -y build-essential
gcc --version && g++ --version
```

**实测**：装完 gcc 15.2.0 / g++ 15.2.0 后，该错误消失（但立刻暴露坑 3）。

---

### 坑 3：flashinfer 编译失败（CUDA 头文件冲突）

**症状**：
```
/home/.../flashinfer/data/cccl/libcudacxx/include/cuda/std/__cccl/cuda_toolkit.h:41:8:
  error: #error "CUDA compiler and CUDA toolkit headers are incompatible, please check your include paths"
ninja: build stopped: subcommand failed.
```

**根因**：flashinfer 0.7.3 自带的 CCCL/libcudacxx 头文件与 torch 2.14+cu130 附带的
CUDA toolkit 头不兼容，导致 JIT 编译 sampling kernel 失败。

**修复**：直接关掉 flashinfer 采样器，用 vLLM 原生采样（稍慢但无需编译）。

```bash
export VLLM_USE_FLASHINFER_SAMPLER=0
```

**实测**：加上后启动通过，attention 后端仍自动选到 `FLASH_ATTN`（vLLM 内置，非 flashinfer）。

---

### 坑 4：模型名 404

**症状**：
```
Error code: 404 - The model `PaddleOCR-VL-1.8-0.9B` does not exist.
Valid aliases: PaddlePaddle/PaddleOCR-VL.
```

**根因**：PaddleOCR 客户端默认按 **`PaddleOCR-VL-1.8-0.9B`** 这个名字请求，
而 vLLM serve 的是 HF 仓库名 **`PaddlePaddle/PaddleOCR-VL`**。

**修复**：服务端注册别名（推荐，客户端无需改）。

```bash
vllm serve PaddlePaddle/PaddleOCR-VL \
  --served-model-name PaddleOCR-VL-1.8-0.9B PaddlePaddle/PaddleOCR-VL
```

**验证**：
```bash
curl -s http://127.0.0.1:8118/v1/models | python -c "import sys,json;print([m['id'] for m in json.load(sys.stdin)['data']])"
```

**预期**：`['PaddleOCR-VL-1.8-0.9B', 'PaddlePaddle/PaddleOCR-VL']`

> 更稳妥的写法：客户端先查 `/v1/models` 拿实际名，再传 `vl_rec_api_model_name`。
> `scripts/ocr/ocr_vllm.py` 已按此思路实现，服务端起任何名字都能适配。

---

### 坑 5：`mm_processor_kwargs are disabled by default`

**症状**：
```
Error code: 400 - Per-request mm_processor_kwargs are disabled by default because they can
change multimodal preprocessing resource usage. Start the server with --trust-request-mm-kwargs
only when clients are trusted. (parameter=mm_processor_kwargs)
```

**根因**：vLLM 0.34 的安全默认——禁止客户端在单次请求里改多模态预处理参数
（因为会影响资源占用）。PaddleOCR 客户端正好会传（`max_pixels` 等）。

**修复**：
```bash
--trust-request-mm-kwargs
```

**说明**：这是本地自用服务，客户端可信，加上无风险。

---

### 坑 6：6GB 显存参数（不是报错，是起不来或跑得慢）

**症状**：默认参数下 OOM，或起来后剩不下显存给 Paddle 的版面模型。

**修复**：按显存档位调参。

| 参数 | 默认 | 6GB 卡建议 | 原因 |
|---|---|---|---|
| `--gpu-memory-utilization` | 0.9 | **0.85** | 留空间给 Paddle 版面模型 |
| `--max-model-len` | 模型默认（32768） | **4096** | 大幅压缩 KV cache |
| `--max-num-batched-tokens` | 官方示例 16384 | **2048** | 官方值是给 80GB 卡调的 |
| `--enforce-eager` | 关（会捕获 CUDA graph） | **开** | 省显存 + 快启动 |

官方推荐的两个 OCR 专用开关（保留）：
```bash
--no-enable-prefix-caching     # OCR 没有可复用前缀，关掉省计算
--mm-processor-cache-gb 0      # 不缓存图像预处理结果
```

**实测显存**：`5846 MiB / 6144 MiB`（vLLM 常驻），Paddle 版面模型仍能跑。
更小的卡（4GB）需把 `VLLM_GPU_UTIL` 降到 0.6 左右。

---

## 3. 完整可用的启动命令

已封装为 `scripts/serve/start_vllm.sh`，等价的裸命令：

```bash
source ~/venvs/vllm/bin/activate
export HF_ENDPOINT=https://hf-mirror.com
export VLLM_USE_FLASHINFER_SAMPLER=0

vllm serve PaddlePaddle/PaddleOCR-VL \
  --trust-remote-code \
  --served-model-name PaddleOCR-VL-1.8-0.9B PaddlePaddle/PaddleOCR-VL \
  --host 127.0.0.1 --port 8118 \
  --gpu-memory-utilization 0.85 \
  --max-model-len 4096 \
  --max-num-batched-tokens 2048 \
  --no-enable-prefix-caching \
  --mm-processor-cache-gb 0 \
  --trust-request-mm-kwargs \
  --enforce-eager
```

**首次启动会下载 ~2GB 权重**（走 hf-mirror），约 3 分钟。

---

## 4. 验证

### 4.1 进程与服务

```bash
ps -eo pid,etime,args | grep 'vllm serve' | grep -v grep
curl -s -m 5 http://127.0.0.1:8118/v1/models
```

**预期**：
```json
{"object":"list","data":[{"id":"PaddleOCR-VL-1.8-0.9B",...,"max_model_len":4096,...}]}
```

### 4.2 显存

```bash
nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader
```

**预期**：`58xx MiB, 6144 MiB`（6GB 卡）

### 4.3 端到端（最关键）

```bash
source ~/venvs/paddleocr/bin/activate
python scripts/ocr/ocr_vllm.py --input <小图.png> --out /tmp/vllm_check
```

**预期输出**：
```
[info] pipeline ready 2.1s
[stage] predict 1 page(s) in 5~10s
[file] /tmp/vllm_check/xxx/xxx.md (非零字节)
```

### 4.4 启动日志里该出现的三行

```
Resolved architecture: PaddleOCRVLForConditionalGeneration
Using FLASH_ATTN attention backend out of potential backends
Application startup complete.
```

---

## 5. 如果这步失败

| 症状 | 下一步 |
|---|---|
| `_find_compiler` / `ninja: build stopped` | 坑 2，装 `build-essential` |
| `CUDA compiler and CUDA toolkit headers are incompatible` | 坑 3，`VLLM_USE_FLASHINFER_SAMPLER=0` |
| `404 model does not exist` | 坑 4，`--served-model-name` |
| `mm_processor_kwargs are disabled` | 坑 5，`--trust-request-mm-kwargs` |
| `CUDA out of memory` 在启动时 | 降 `--gpu-memory-utilization` 到 0.75，或降 `--max-model-len` 到 2048 |
| 服务起来但 OCR 时 OOM | vLLM 占太多，降 `VLLM_GPU_UTIL` 后重启；或先 `pkill -f vllm` |
| 下载权重卡住 | 设 `HF_ENDPOINT=https://hf-mirror.com`；或手动 `huggingface-cli download` 预下 |
| `Engine core initialization failed` 但看不到根因 | `grep -n "ERROR" vllm_server.log \| tail -20`，往上翻过 `See root cause above` |

---

## 6. 停止服务

```bash
# 精确按可执行名杀，避免连带杀掉自己的 shell
ps -eo pid,comm | awk '$2 ~ /^python|^vllm/ {print $1}' | xargs -r kill -9
nvidia-smi --query-gpu=memory.used --format=csv,noheader   # 应回落到 300MiB 左右
```

---

## 7. 环境记录（本项目实测）

| 项 | 值 |
|---|---|
| vLLM | 0.34.0 |
| torch | 2.14.0+cu130 |
| transformers | 5.22.2 |
| venv | `/home/yz/venvs/vllm`（**8.8GB**） |
| Python | 3.12.16 |
| 服务端口 | 8118 |
| 模型 | `PaddlePaddle/PaddleOCR-VL`（HF） |
| 常驻显存 | 5846 MiB |
| 启动耗时 | 约 3 分钟（含 2GB 权重下载） |
