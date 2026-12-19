# Qwen3.8-27B-AWQ-INT4 + vLLM 部署（专用落地页）

> 一个模型 + 一个推理框架：`cyankiwi/Qwen3.8-27B-AWQ-INT4` 用 vLLM 起 OpenAI 兼容服务。
> **2026-11-26 在 AutoDL（RTX 3090 48G）实例完整跑通**，本页数字除标注外均为实例实测。
>
> 证据等级：
> - `[实测 11-26]` = 2026-11-26 该实例上跑出来的数字/日志
> - `[本机实测]` = 本 skill 其它实例的既有实证（附文件位置）
> - `[外部]` = 公开页面信息
> - `[待核实]` = 尚未验证，别当结论用

---

## 0. 实测基线（照抄这组版本能跑通）

| 项 | 实测值 |
|---|---|
| GPU / 驱动 / CUDA | RTX 3090 **48 GB** / **595.71.05** / **CUDA 13.2** |
| vLLM | **0.34.0**（当前最新） |
| torch | **2.14.0+cu130**，`torch.cuda.is_available() = True` |
| transformers | 5.22.2 |
| 权重 | 5 分片 ≈ 20.9 GB，加载占 **19.07 GiB**，加载耗时 25 s |
| 上下文 | `--max-model-len 256000` **成立**：KV cache 21.47 GiB / **325,299 tokens** / 256k 并发 1.27x |
| 生成速度 | 单请求 **42.4 tok/s**（167 tokens / 3.94 s，含 reasoning） |
| 启动耗时 | model load 25 s + profiling/CUDA graph **160.8 s**，合计约 4 分钟 |
| 显存占用 | 42,272 / 49,152 MiB |

### 0.1 容量账：这个模型是混合注意力，别按全 attention 算

`config.json` 的 `text_config`：

- `layer_types`：**48 层 `linear_attention` + 16 层 `full_attention`**（`full_attention_interval: 4`）
- 只有 16 层 full attention 有 KV cache：
  `2（K+V）× 16 层 × 4 KV头 × 256 head_dim × 2B = 64 KB/token`
- 256,000 tokens × 64 KB ≈ **16.4 GB** → 48G 卡完全放得下（实测分配 21.47 GiB，余量 27%）

⚠️ **本页早期版本按「64 层全是 full attention」算出 256 KB/token、判定 256k 不可能——那是错的。**
判断上下文能不能开，必须先读 `layer_types`，不能只看 `num_hidden_layers`。

- 24G 卡：仅权重就 19.07 GiB，装不下，必须 ≥48G。
- 显存更紧时：`--kv-cache-dtype fp8` 可把 16.4 GB KV 减半到 8.2 GB。

### 0.2 版本选择是硬约束

- 模型 `model_type: qwen3_5`（多模态，带 `vision_config`）→ **只有较新的 vLLM 认识**：
  0.34.0 内置 `vllm/models/qwen3_5.py`、`qwen3_5_mtp.py`，registry 有 `Qwen3_5ForCausalLM` `[实测 11-26]`；
  vLLM 0.11.0 **没有**这个架构，装了也起不来。
- vLLM 0.34.0 锁 **torch 2.14.0 + CUDA 13**（`cuda-toolkit==13.0.3` 元包拉整套 CUDA 13 运行库）
  → 驱动需 ≥ 580。本实例 595.71.05，满足。

### 0.3 目录布局（实测路径）

```
/root/autodl-tmp/
├── cyankiwi/Qwen3.8-27B-AWQ-INT4/     # 权重 20.9 GB
├── envs/qwen3.8-27b/
│   ├── .venv/                         # 实测 11 GB
│   ├── .env                           # 只放字面值环境变量
│   ├── start_vllm.sh                  # 正文无 $ 变量
│   └── serve.log
└── envs/_wheels/                      # 大 wheel 本地仓库（curl 下载 + sha256 校验）
```

venv 策略（实测可用）：用 `--system-site-packages` 建 venv 省掉 base 已有小包，再把 torch 2.14 **装进 venv** 遮蔽 base 的 2.8。副作用：base 的 xformers 会报 `requires torch==2.8.0` 告警，vLLM 不用 xformers，**无害**。要绝对干净就纯 venv，代价多下约 6 GB。

---

## 1. 装环境：先开 turbo + 国内镜像，一条 pip 命令装完

### 1.1 为什么（实测教训）

**结论先给**：装环境慢的根因不是「源坏了」，也不是「实例带宽上限低」，而是**pip 全程走的是直连**——
因为我早期只测了「turbo → pypi.org」（16 KB/s）就把它排除了，**没测「turbo → 国内镜像」**。
2026-11-26 补测（同一实例、权重已下完、无其他大流量）：**turbo + 清华源 80.9 / 96.6 MB/s，
turbo + 阿里源 63 MB/s，而直连清华源只有 1.38–1.64 MB/s**；turbo + `files.pythonhosted.org`
仍只有 16–19 KB/s。受控对照的完整表格、原始回显与根因在 `autodl/网络加速.md` 第 2 节（唯一真源），
本节不复述，避免两处数字漂移。

代理下回的三个 wheel（251 / 248 / 16.6 MB）全部通过 `zipfile.testzip()` 的 CRC 校验，**不是截断包**。

**关键认知：「turbo 有没有用」不能脱离「配哪个源」。** 代理对国内镜像有高速通道（且明显带缓存），
对境外 PyPI 却比直连更慢。正确组合是 **turbo + 国内镜像**，不是 turbo + pypi.org。

### 1.2 首选流程（下载 4 GB 约 1 分钟，解包安装另需数分钟）

```bash
# 1) 建 venv（--system-site-packages 的取舍见本节末）
/root/miniconda3/bin/python -m venv --system-site-packages /root/autodl-tmp/envs/qwen3.8-27b/.venv

# 2) 开加速 + 显式指定国内源（两个都要，缺一不可）
source /etc/network_turbo
/root/autodl-tmp/envs/qwen3.8-27b/.venv/bin/pip install \
  --index-url https://pypi.tuna.tsinghua.edu.cn/simple \
  --timeout 120 --retries 10 \
  vllm==0.34.0 modelscope

# 3) 验证（期望输出：0.34.0  2.14.0+cu130  True）
/root/autodl-tmp/envs/qwen3.8-27b/.venv/bin/python -c "import vllm, torch; print(vllm.__version__, torch.__version__, torch.cuda.is_available())"
```

实测结果：vllm 0.34.0 + torch 2.14.0+cu130，venv **11 GB**，`cuda_avail True`。

**关于 `--system-site-packages`（实测事实，别照抄错）**：
本次跑通的 venv 确实是 `--system-site-packages`（`pyvenv.cfg` 里 `include-system-site-packages = true`），
但 torch 2.14 和 vllm 都实际装在 venv 内
（`.../.venv/lib/python3.12/site-packages/torch/__init__.py`），**venv 内的 torch 覆盖了 base 的 2.8.0**，所以能跑。

前提是 **venv 自带完整 torch**。若模型只写 `torch>=2.0` 这类宽松约束、落到 base 的旧 torch 上，
就会变成「base 的 torch 混搭 venv 的 CUDA 包」——本 skill 已记录过 `undefined symbol: ncclCommResume` 的实例。
更稳的选择是纯净 venv（去掉 `--system-site-packages`），代价是多下一批依赖。

### 1.3 兜底姿势：turbo 也不快时，才逐个 curl

前提：已按 1.2 第 2 步验证过「turbo + 国内源」仍拿不到几 MB/s。此时先 `unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY`
退成直连，再按下面走（实测 1.3–3 MB/s，慢但稳）。

```bash
# 1) 建 venv（复用 base 已有包）
rm -rf /root/autodl-tmp/envs/qwen3.8-27b/.venv
/root/miniconda3/bin/python -m venv --system-site-packages /root/autodl-tmp/envs/qwen3.8-27b/.venv

# 2) 从镜像 simple 页拿「直链 + 官方 sha256」（示例：vllm 0.34.0）
curl -s https://pypi.tuna.tsinghua.edu.cn/simple/vllm/ | grep -oE 'href="[^"]*vllm-0.34.0-cp38-abi3[^"]*"' | tail -n 1

# 3) 每个大 wheel 独立 curl，可并行、可断点续传
setsid curl -sSL -C - --retry 10 --retry-delay 3 -o /root/autodl-tmp/envs/_wheels/vllm-0.34.0-cp38-abi3-manylinux_2_28_x86_64.whl \
  https://pypi.tuna.tsinghua.edu.cn/packages/0b/2c/55f3b76ceadbfc6d515f16b1c17e2e69136c8e54d47be2a94b9f7326f9bb/vllm-0.34.0-cp38-abi3-manylinux_2_28_x86_64.whl \
  > /root/autodl-tmp/envs/_wheels/vllm034.log 2>&1 &

# 4) 下完逐个比对 sha256（值取自 simple 页面 #sha256=）
sha256sum /root/autodl-tmp/envs/_wheels/*.whl

# 5) pip 从本地 wheel 装，剩余小依赖走索引（小文件 stall 概率低）
/root/autodl-tmp/envs/qwen3.8-27b/.venv/bin/pip install \
  --index-url https://pypi.tuna.tsinghua.edu.cn/simple --timeout 120 --retries 10 \
  /root/autodl-tmp/envs/_wheels/torch-2.14.0-cp312-cp312-manylinux_2_28_x86_64.whl \
  /root/autodl-tmp/envs/_wheels/vllm-0.34.0-cp38-abi3-manylinux_2_28_x86_64.whl \
  /root/autodl-tmp/envs/_wheels/nvidia_cudnn_cu13-9.24.0.43-py3-none-manylinux_2_27_x86_64.whl \
  /root/autodl-tmp/envs/_wheels/nvidia_cusparselt_cu13-0.8.1-py3-none-manylinux2014_x86_64.whl \
  /root/autodl-tmp/envs/_wheels/nvidia_nccl_cu13-2.30.7-py3-none-manylinux_2_18_x86_64.whl \
  /root/autodl-tmp/envs/_wheels/nvidia_nvshmem_cu13-3.4.5-py3-none-manylinux2014_x86_64.manylinux_2_17_x86_64.whl \
  /root/autodl-tmp/envs/_wheels/triton-3.8.0-cp312-cp312-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl
```

实测下到的清单（含中间件，合计约 4 GB）：

| 包 | 大小 | 说明 |
|---|---|---|
| torch 2.14.0 | 554.6 MB | vLLM 0.34 钉死 |
| vllm 0.34.0 | 239.0 MB | cp38-abi3 |
| nvidia-cudnn-cu13 9.24.0.43 | 553.1 MB | |
| nvidia-cublas 13.1.1.3 | 423.1 MB | cuda-toolkit 元包带入 |
| nvidia-cublas 13.10.1.6 | 444.3 MB | 依赖回溯时的另一候选 |
| nvidia-cusolver 12.0.4.66 | 200.9 MB | |
| nvidia-nccl-cu13 2.30.7 | 216 MB | |
| triton 3.8.0 | 248 MB | |
| nvidia-cusparselt-cu13 0.8.1 | 170 MB | |
| nvidia-nvshmem-cu13 3.4.5 | 60 MB | |
| nvidia-cuda-nvrtc 13.0.88 | 90.2 MB | |
| nvidia-nvvm 13.5.37 | 75.1 MB | nvcc 用（humming-kernels） |
| flashinfer-python 0.7.3 / nccl_extensions | — | vLLM 0.34 新依赖 |

- torch 2.14 的 METADATA 只直接列 cudnn / cusparselt / nccl / nvshmem / triton，
  **cublas、cusolver、cufft、curand、cusparse、nvrtc 等由 `cuda-toolkit==13.0.3` 元包带入**，
  这些 URL 不会出现在最初的依赖列表里，必须等 pip 解析到再补下载。
- 装完 venv 实测 **11 GB**（`du -sh`）；pip 缓存约 3 GB，装完可清。

### 1.4 `.env`（实测哪些开关 0.34 认）

```bash
cat << 'EOF' > /root/autodl-tmp/envs/qwen3.8-27b/.env
VLLM_SLEEP_WHEN_IDLE=1
VLLM_USE_DEEP_GEMM=0
VLLM_USE_FLASHINFER_MOE_FP16=1
VLLM_USE_FLASHINFER_SAMPLER=0
OMP_NUM_THREADS=1
EOF
```

- `VLLM_USE_FLASHINFER_SAMPLER=0` **生效**：日志明确打印 `FlashInfer top-p/top-k sampling disabled` `[实测 11-26]`。
- `VLLM_SLEEP_WHEN_IDLE`、`VLLM_USE_FLASHINFER_MOE_FP16`：0.34 **不认识**，启动时 WARNING
  `Unknown vLLM environment variable detected` `[实测 11-26]`，留着无害，可删。
- 日志出现 `FlashInfer kernels are disabled: flashinfer-cubin is not installed and nvcc/ninja missing`：
  不影响启动（走 triton 路径）。要补：`vllm download-kernels` 或把 CUDA toolkit 的 nvcc + ninja 放进 PATH。
- `.env` 只放字面值；sh 脚本正文不出现 `$` 变量（铁律）。

---

## 2. 下载权重（实测约 85 分钟：21 GB @ 约 4.1 MB/s）

```bash
# 下载器 venv 只装 modelscope（不污染运行 venv）
setsid /root/autodl-tmp/envs/downloader/.venv/bin/modelscope download \
  --model cyankiwi/Qwen3.8-27B-AWQ-INT4 \
  --local_dir /root/autodl-tmp/cyankiwi/Qwen3.8-27B-AWQ-INT4 \
  > /root/autodl-tmp/envs/qwen3.8-27b/download.log 2>&1 &
```

- **turbo 对 ModelScope 的影响要实测**（2026-11-26 补测，同一 20 s、同一 Range 请求）：
  直连 1.57 / 1.87 MB/s，走 turbo **3.52 MB/s（约 2 倍）**。历史记录里直连曾达 4–5 MB/s，
  说明 ModelScope 侧速率本身波动大——**上机先测 20 秒，别照抄结论**。
- **一个隐藏事实**：`/etc/network_turbo` 的 `no_proxy` 写的是 `modelscope.com`，
  而实际域名是 `www.modelscope.cn`，**两者不匹配**，所以 source 之后 ModelScope 一定会走代理。
  想强制直连必须先 `export no_proxy=localhost,127.0.0.1,www.modelscope.cn`。
- 实测 5 分片并发（未开 turbo，直连），瞬时单分片 2.4–7.3 MB/s，**但全程平均只有约 4.1 MB/s**
  （21 GB / 85 分钟）。想更快就先按硬规则 3 测「turbo vs 直连」。
- **与 pip 并行会互相抢带宽**：未开 turbo 时实测 pip 6 分钟只下 14 MB；正确做法是 pip 下大 wheel 阶段
  `kill -STOP <modelscope_pid>` 暂停下载，装完 `kill -CONT` 恢复 `[实测 11-26]`。
  开 turbo 后 pip 只占约 1 分钟，这个冲突基本消失。
- 完成后校验完整性：

```bash
/root/autodl-tmp/envs/qwen3.8-27b/.venv/bin/python -c "
import json, os
base='/root/autodl-tmp/cyankiwi/Qwen3.8-27B-AWQ-INT4'
d=json.load(open(base+'/model.safetensors.index.json'))
files=set(d['weight_map'].values())
print('expect', len(files), 'missing', [f for f in files if not os.path.exists(os.path.join(base,f))])
"
```

---

## 3. 启动服务（实测参数，256k 成立）

```bash
cat << 'EOF' > /root/autodl-tmp/envs/qwen3.8-27b/start_vllm.sh
#!/bin/bash
set -a
source /root/autodl-tmp/envs/qwen3.8-27b/.env
set +a
exec /root/autodl-tmp/envs/qwen3.8-27b/.venv/bin/vllm serve /root/autodl-tmp/cyankiwi/Qwen3.8-27B-AWQ-INT4 \
  --served-model-name Qwen3.8-27B \
  --max-model-len 256000 \
  --gpu-memory-utilization 0.90 \
  --enable-auto-tool-choice \
  --tool-call-parser qwen3_coder \
  --reasoning-parser qwen3 \
  --trust-remote-code \
  --host 0.0.0.0 \
  --port 6006
EOF
chmod +x /root/autodl-tmp/envs/qwen3.8-27b/start_vllm.sh

setsid bash /root/autodl-tmp/envs/qwen3.8-27b/start_vllm.sh > /root/autodl-tmp/envs/qwen3.8-27b/serve.log 2>&1 &
```

- 两个 parser（`qwen3_coder` / `qwen3`）在 0.34.0 **直接接受**，无需改名 `[实测 11-26]`。
- `--gpu-memory-utilization 0.90` 下实测 KV 21.47 GiB → 256k 单请求仍有 1.27x 并发余量。
- 启动成功的判据（实测日志）：

```
Available KV cache memory: 21.47 GiB
GPU KV cache size: 325,299 tokens, Maximum concurrency for 256,000 tokens per request: 1.27x
init engine (profile, create kv cache, warmup model) took 160.80 s
Application startup complete.
```

自测：

```bash
curl http://127.0.0.1:6006/v1/models
```

返回 `"id": "Qwen3.8-27B"`、`"max_model_len": 256000` 即正常 `[实测 11-26]`。

> 容器里 `ss -ltnp | grep 6006` 可能显示 not listening（镜像没装 `ss`），以 curl 结果为准。

---

## 4. 公网访问（6006 映射）

1. AutoDL 控制台 →「容器实例」→ 运行中实例「快捷工具」→「自定义服务」。
2. 内网地址填 `http://127.0.0.1:6006`，得到形如 `https://u-xxxxxx-6006.westb.seetacloud.com:8443` 的映射地址。
3. 该地址 + `/v1` 即 OpenAI 兼容 Base URL。实例**只暴露 6006 / 6008**（`autodl/端口映射.md`）`[本机实测]`。

**安全提醒**：默认无鉴权，映射地址泄露 = 任何人烧你的卡。给服务加 `--api-key <自定义密钥>`，客户端 `api_key` 用同一个值。

```python
from openai import OpenAI

client = OpenAI(
    base_url="https://u-xxxxxx-6006.westb.seetacloud.com:8443/v1",
    api_key="EMPTY",  # 服务设了 --api-key 时换成同一个值
)
resp = client.chat.completions.create(
    model="Qwen3.8-27B",
    messages=[{"role": "user", "content": "你好，请简单介绍一下自己"}],
    max_tokens=512,
)
print(resp.choices[0].message.content)
```

---

## 5. 排错速查（全部来自本次实测）

| 症状 | 根因 | 处理 |
|---|---|---|
| **pip 装大 wheel 慢（几百 KB/s ~ 2 MB/s）** | **没开 `source /etc/network_turbo`**，退化成直连 | **先 `source /etc/network_turbo` + `--index-url` 指国内源**（对照见本页 1.1、真源在 `autodl/网络加速.md` 第 2 节）；这一步能省掉后面所有折腾 |
| pip 卡在某个 MB 级 wheel 十几分钟（已开 turbo 仍如此） | pip 15 s 读超时 + 该源此刻确实抖 | `curl -C -` 单独下该 wheel（可并行），再 `pip install 本地文件`；只在 turbo 也慢时才用 |
| 想靠换源解决大 wheel 慢 | 直连各源都在 1–1.6 MB/s，4 路并发聚合 1.57 < 单流 1.95 MB/s | 换源和加并发都突破不了**直连**上限；真正的解法是开 turbo，不是换源 |
| `THESE PACKAGES DO NOT MATCH THE HASHES` | 下载过程损坏（小文件也会） | 从 simple 页取官方 sha256，`curl` 重下 + `sha256sum` 比对后再装 |
| 两个版本的 nvidia-cublas 都在下 | pip 依赖回溯（torch 的 `cuda-toolkit` 元包 vs vllm 钉版） | 正常现象，让它跑完即可 |
| `ModuleNotFoundError: No module named 'vllm'` | 用了系统 python | 一律走 `.venv/bin/python` / `.venv/bin/pip` |
| 启动报架构不支持 / 不认识 `qwen3_5` | vLLM 太旧 | 升到 ≥0.34.0（内置 `qwen3_5.py`） |
| 启动 OOM | 显存/上下文不匹配 | 48G 下 256k@0.90 实测可行；更小卡降 `--max-model-len` 或加 `--kv-cache-dtype fp8` |
| `Unknown vLLM environment variable` | 旧教程的开关 0.34 已删 | 无害，可删 |
| `FlashInfer kernels are disabled` | 无 nvcc/ninja | 不影响；`vllm download-kernels` 可补 |
| 远端命令返回空/超时 | SSH 通道读超时，任务仍在跑 | 查日志和进程，别重跑（`shell-mcp/执行远端命令.md` 附录 D） |
| 要杀进程 | — | 用 `kill <PID>`，**不要 `pkill`**（`SKILL.md` 硬规则 8） |

---

## 6. 复用入口（本 skill 内）

- pip 源测速与判定：`references/autodl/装依赖换源.md` 第 1 节
- 大文件分片 / no_proxy 分流：`references/autodl/下载代码和模型.md` 第 2.2、3 节
- 容量账、两种 venv 取舍、base 冲突实证：`references/autodl/磁盘和配额.md` 第 2 节
- 6006 / 6008 映射规则：`references/autodl/端口映射.md`
- 长任务后台范式、空输出陷阱：`references/shell-mcp/执行远端命令.md`
- 新实例一次性体检：`scripts/autodl-instance-probe.sh`

## 7. 证据来源

- `[实测 11-26]` 实例：AutoDL RTX 3090 48G，驱动 595.71.05 / CUDA 13.2；vLLM 0.34.0 + torch 2.14.0+cu130；
  权重 5 分片加载 19.07 GiB / 25 s；KV 21.47 GiB / 325,299 tokens / 256k 并发 1.27x；
  单请求 42.4 tok/s；显存 42,272 MiB。日志：`/root/autodl-tmp/envs/qwen3.8-27b/serve.log`。
- 模型结构：`config.json` 的 `layer_types`（48 linear + 16 full）、`full_attention_interval=4`、
  `num_hidden_layers=64`、`num_key_value_heads=4`、`head_dim=256`、`max_position_embeddings=262144`。
- `[本机实测]`：`references/autodl/磁盘和配额.md` 第 2 节、`references/autodl/装依赖换源.md` 1.2–1.5、`references/autodl/下载代码和模型.md` 第 2、3 节。
- `[外部]`：ModelScope 页面（Apache-2.0、约 21.02 GB、5 分片）。
- `[待核实]`：思考控制参数（`reasoning_effort` 等）的默认行为；多模态输入（本模型带 vision_config，
  实测启动时已初始化 encoder cache 16384 tokens，但未做图片推理验证）。

---

## 8. 复盘：为什么这次花了 2 小时 49 分（时间账）

时间全部取自实例上的文件 mtime 与日志行，不是回忆。

| 时刻 | 事件 | 证据 |
|---|---|---|
| 09:59:15 | 权重目录创建，下载启动 | 目录 mtime |
| **09:59:17** | **`config.json` 落盘，已含 `model_type: qwen3_5`** | `config.json` mtime |
| 10:00:44 | pip 第 1 轮失败：`ReadTimeoutError ... pypi.tuna.tsinghua.edu.cn` | `install.log:295` |
| 10:13:38 | pip 第 2 轮结束（13 分钟，同样失败） | `install2.log` mtime |
| 10:27:12 | 改 curl，torch 554 MB 下完 | wheel mtime |
| 10:34:28 | pip 第 3 轮失败：`THESE PACKAGES DO NOT MATCH THE HASHES`（cudnn 坏包） | `install3.log:32` |
| 10:49:16 | pip 第 4 轮结束（仍失败） | `install4.log` mtime |
| **10:50:41** | **决定切 vllm 0.11（想绕开 CUDA 13 全家桶）** | `plan.log` mtime |
| 11:06:27 | vllm 0.11 wheel 438 MB 下完 | wheel mtime |
| 11:13:12 | pip 第 5 轮失败（xgrammar 坏包） | `install5.log:65` |
| 11:24:53 | xgrammar 8.7 MB 手动 curl 修好 | wheel mtime |
| **11:39:50** | **vllm 0.11.0 装成功 —— 但架构不支持，全废** | `install6.log:366` |
| 11:44:55 | 放弃 0.11，改 0.34，9 路并行 curl 起 | `_wheels` 目录 mtime |
| 11:59:39 | 9 个 wheel 全下完（1.58 GB / 14.7 分钟） | triton wheel mtime |
| 12:38:13 | vllm 0.34 + CUDA 13 全套装完 | `install7.log` mtime |
| 12:44:42 | `vllm serve` 启动 | `ps -o lstart` |
| 12:48:52 | 服务就绪（load 25 s + engine 160.8 s） | `serve.log:51,74,84` |

**时间去向**（总计 169 分钟）：

| 类别 | 耗时 | 占比 | 性质 |
|---|---:|---:|---|
| vllm 0.11 整条路线（为绕开「下不动的 CUDA 13」） | **54 min** | 32% | ❌ 开 turbo 后完全没必要 |
| 前 5 轮 pip 试错 | **49 min** | 29% | ❌ 开 turbo 后完全没必要 |
| install7 装 CUDA 13 全套 | 39 min | 23% | ⚠️ 逻辑必需，但 4 GB 在 80 MB/s 下约 1 分钟下载 + 数分钟解包 |
| 9 路并行下 wheel | 15 min | 9% | ❌ 开 turbo 后没必要 |
| 探测 / 建 venv / 脚本往返 | ~12 min | 7% | ✅ 必需 |

**157 分钟都在跟「下载速度」搏斗，而开 turbo 后这部分只需约 8 分钟。**
不可压缩的只有 21 GB 权重下载的 85 分钟。**所以这次本应约 90 分钟完成，实际用了 169 分钟。**

### 8.1 四条硬教训（按代价排序）

1. **第一步就 `source /etc/network_turbo` + 显式国内源，别先怀疑源坏了。**
   我整场都在「直连清华源」这条 1.4–1.6 MB/s 的路上打补丁（加超时、改 curl、逐个下 wheel、降级 vllm）；
   唯一一次测 turbo 只测了境外站点（pypi.org 16 KB/s），就据此判了它死刑，**从没测过 turbo + 国内镜像**。
   开 turbo 后同一批 wheel 快了 **40–60 倍**（受控对照见 `autodl/网络加速.md` 第 2 节，数字不在此复述）。
   **代价：约 100 分钟。** 一条命令先验证：
   ```bash
   source /etc/network_turbo
   /root/autodl-tmp/envs/qwen3.8-27b/.venv/bin/pip download --no-deps -d /tmp/t \
     --index-url https://pypi.tuna.tsinghua.edu.cn/simple vllm==0.34.0
   ```
   如果几秒钟就报 `Saved .../vllm-0.34.0...whl (239.0 MB)`，就直接 `pip install`，不要再看后面几条。
2. **权重一落盘就读 `config.json`，别等装完环境。**
   配置文件在下载启动后 **2 秒**就到盘上（09:59:15 → 09:59:17），比第一个大分片早 32 分钟；
   我却在 11:2x 才读它。**代价：83 分钟空窗 → 54 分钟白装一个架构不支持的 vllm。**
   ```bash
   grep -oE '"model_type"[^,]*|"quantization"[^,]*|"full_attention_interval"[^,]*' \
     /root/autodl-tmp/cyankiwi/Qwen3.8-27B-AWQ-INT4/config.json
   grep -c '"linear_attention"' /root/autodl-tmp/cyankiwi/Qwen3.8-27B-AWQ-INT4/config.json
   ```
3. **大 wheel 要么一条 `pip install` 拿下，要么一次取全量清单并行 curl，不要一轮一轮试错。**
   前 5 轮每轮只解决一个包（torch → cudnn → xgrammar → …），累计 49 分钟。
   **判据：只要需要 curl 第二个 wheel，就说明该切全量方案（或回去补做第 1 条开 turbo）。**
4. **pip 与权重下载并行，只在没开 turbo 时才是问题。**
   不开加速时 pip 被压到 **39 KB/s**（6 分钟 14 MB）；
   开 turbo 后 pip 走的是另一条高速通道，4 GB 只占约 1 分钟，与权重下载互不干扰。

### 8.2 下次的最优顺序

1. **先 `source /etc/network_turbo`**，`pip download --no-deps` 试一个 200 MB+ wheel，确认是几十 MB/s
2. 起权重下载（ModelScope 后台，实测 4+ MB/s）→ **2 秒后先读 `config.json` 定 vllm 版本**
3. 建 venv，`pip install --index-url https://pypi.tuna.tsinghua.edu.cn/simple vllm==0.34.0 modelscope`
4. 验证 `vllm.__version__` / `torch.__version__` / `cuda_available`
5. 写 `start_vllm.sh`（绝对路径、无 `$` 变量），起服务
6. 用日志里的 `GPU KV cache size` / `Maximum concurrency` 反核容量账

> 只有当第 1 步测出来仍然很慢时，才启用 8.1 第 3 条那套「全量 href + 并行 `curl -C -` + `sha256sum` + 本地装」。
