# 03 · pipeline 卡死（GPU 空转、CPU 满载）

> 这是本项目最耗时的问题：**官方 `pipeline.predict()` 和官方 `paddlex` CLI 都会挂死，但 GPU 本身完全正常。**
> 本文记录完整排查过程，包括 9 个被实测推翻的假设——**如果你正遇到，跳过这些假设，直接看第 5 节。**
>
> 适用环境：WSL2 + NVIDIA 消费级显卡（实测 RTX 3050 6GB）+ paddlepaddle-gpu 3.2.1(cu126) + PaddleOCR 3.8.0 + PaddleOCR-VL-1.8

---

## 1. 一分钟自检：是不是这个坑

在**另一个终端**跑下面三条，全部命中就是它，不用再猜。

```bash
# ① GPU：显存几乎占满，但利用率极低
nvidia-smi --query-gpu=memory.used,memory.total,utilization.gpu --format=csv,noheader
```

**命中特征**：`59xx MiB / 6144 MiB, 4~6 %`
（显存满了但 GPU 不干活——这个组合本身就是异常信号）

```bash
# ② CPU：单进程吃满两个核
ps -eo pid,pcpu,etime,args | grep -E 'paddleocr|ocr_|run_with' | grep -v grep
```

**命中特征**：`%CPU` 在 `190~200` 之间，状态 `Sl+`（多线程睡眠可中断）

```bash
# ③ 栈：卡在 embedding
sudo /home/yz/venvs/paddleocr/bin/py-spy dump --pid <上面的PID>
```

**命中特征**：active 线程栈顶是
```
embedding (paddle/nn/functional/input.py:336)
  → _C_ops.embedding
  → PaddleOCRVLForConditionalGeneration.forward
  → GenerationMixin.greedy_search
```

三条全中 → **直接跳到第 5 节「真因」和第 6 节「修复」**，前面的假设已被推翻，不要重走。

---

## 2. 症状（完整现象，便于日志匹配）

### 2.1 命令行表现

命令启动正常，模型加载完成，然后**永久无输出**，直到被 `timeout` 杀掉：

```
$ paddleocr doc_parser -i demo.png --pipeline_version v1.8 --save_path ./out
...
[信息] 所有模型权重已加载（这一步正常，约 3~8 秒）
Connecting to https://.../paddleocr_vl_demo.png ...
Downloading paddleocr_vl_demo.png ... [100.00%]
/home/yz/venvs/paddleocr/lib/python3.12/site-packages/paddle/tensor/creation.py:1088: UserWarning:
  To copy construct from a tensor, it is recommended to use sourceTensor.clone().detach(),
  rather than paddle.to_tensor(sourceTensor).
  return tensor(
                                          ← 日志到此为止，再无任何输出
[Termination signal detected]
```

**关键特征：最后一行永远是 `creation.py:1088` 的 `to_tensor` 警告，之后完全静默。**

### 2.2 时间特征

| 观察项 | 数值 | 说明 |
|---|---|---|
| 墙钟耗时 | 150s / 200s / 240s 均不返回 | 与 token 数无关 |
| 累计 CPU 时间 | 持续增长（例：2分32秒墙钟 → 4分54秒 CPU） | **说明在忙，不是死锁** |
| GPU 显存 | 5911~5931 MiB / 6144 MiB | 权重确实在卡上 |
| GPU 利用率 | 4~6% | 几乎不干活 |

**"CPU 时间在涨"是重要线索**：排除死锁，指向"在低效路径上反复重试/换页"。

### 2.3 内核日志

```bash
dmesg | tail -20
```

反复出现：

```
misc dxg: dxgk: dxgkio_make_resident: Ioctl failed: -12
misc dxg: dxgk: dxgkio_is_feature_enabled: Ioctl failed: -75
```

`-12` = `ENOMEM`。这是 WSL 的 GPU 直通层（dxg）在报"页驻留失败"。
**注意：这是伴随现象，不是根因**——第 4 节假设 5 已验证。

### 2.4 与"慢"的区别

| | 卡死（本例） | 只是慢 |
|---|---|---|
| 换更小的图 | 一样卡 | 明显变快 |
| 减 `max_new_tokens` | 一样卡 | 明显变快 |
| GPU 利用率 | 4~6% | 60%+ |
| CPU 利用率 | 190~200% | 通常 < 150% |

实测：**64×32 的极小图 + 只生成 4 个 token，依然卡死** → 排除"输入太大"。

---

## 3. 什么环境会踩到

| 条件 | 是否必需 | 说明 |
|---|---|---|
| WSL2 | 是（实测） | 原生 Linux 未复现，但未验证 |
| NVIDIA 消费卡小显存 | 高度相关 | 实测 RTX 3050 6GB；大卡未验证 |
| `paddlepaddle-gpu` + `paddle_dynamic` 引擎 | 是 | 日志有 `resolved engine 'paddle_dynamic'` |
| 用 `pipeline.predict()` 或 `paddlex` CLI | 是 | **直接调 `model.generate()` 不触发** |
| `use_queues` / 线程数 / device 参数 | 无关 | 第 4 节假设 6、7 已排除 |

---

## 4. 排查过程（9 个被推翻的假设）

> **这一节的价值在于"别重复走"。** 每条都附验证方法和实测数据。

### 假设 1：设备没选对（跑到 CPU 上了）

**为什么怀疑**：日志有 `paddleocr/_constants.py` 的 `DEFAULT_DEVICE = None`，而 `paddlex` 的 `_apply_device` 只在 `if device:` 为真时才设置。看起来像"没传 device 就退回 CPU"。

**验证**：
```bash
python -c "
import paddle
paddle.set_device('gpu:0')
from paddleocr import PaddleOCRVL
p = PaddleOCRVL(pipeline_version='v1.8', device='gpu:0')
m = p.paddlex_pipeline.vl_rec_model.infer
cpu = sum(1 for _, q in m.named_parameters() if 'cpu' in str(q.place).lower())
print('params total', sum(1 for _ in m.named_parameters()), 'on cpu', cpu)
"
```

**实测输出**：
```
[info] global device before build: gpu:0
[info] pipeline.device attr: gpu:0
[info] vl_rec_model.device: gpu:0
[info] params total=570 gpu=570 cpu=0
[info] probe tensor place: Place(gpu:0)
```

**判决**：❌ 推翻。570 个参数**全部**在 GPU 上，设备选择完全正确。

---

### 假设 2：6GB 显存装不下 0.9B 模型

**为什么怀疑**：`nvidia-smi` 显示 5911/6144 MiB，几乎占满，符合"放不下"的直觉。

**验证**：
```bash
python -c "
import paddle; paddle.set_device('gpu:0')
from paddleocr import PaddleOCRVL
p = PaddleOCRVL(pipeline_version='v1.8', device='gpu:0')
print('allocated', paddle.device.cuda.memory_allocated()/1024**2, 'MiB')
print('reserved ', paddle.device.cuda.max_memory_reserved()/1024**2, 'MiB')
"
```

**实测输出**：
```
param count=570 dtype histogram={'paddle.float32': 459, 'paddle.bfloat16': 111}
model.embed_tokens.weight: dtype=paddle.bfloat16 shape=[103424, 1024] place=Place(gpu:0)
vram_allocated=2767MiB
vram_reserved =7142MiB
```

**分析**：
- 权重实际只占 **2767 MiB**，6GB 卡装得下（0.9B 模型 4GB 卡都能跑）
- 但 `reserved` 达到 **7142 MiB > 物理 6144 MiB** —— 分配器的池子开超了
- 超出的部分被 WDDM 用系统内存兜底，每次访问触发换页 → 这正是 `dxgkio_make_resident: -12` 的来源

**判决**：❌ 推翻"装不下"，但发现了**真实异常：池子超配**（见假设 5）。

---

### 假设 3：图像太大 / token 太多

**验证**：造一张 64×32 的极小图，只生成 4 个 token。

```bash
python -c "
from PIL import Image, ImageDraw
img = Image.new('RGB', (64, 32), 'white')
ImageDraw.Draw(img).text((2, 2), 'A1', fill='black')
img.save('/home/yz/probe_64x32.png')
"
```

**实测**：`max_pixels=20000 --max-new-tokens 4` → 依然 150 秒不返回。

**判决**：❌ 推翻。与输入规模无关。

---

### 假设 4：换成 fp16 精度就能救

**验证**：
```python
PaddleOCRVL(pipeline_version='v1.8', device='gpu:0', precision='fp16')
```

**实测**：日志明确显示
```
Bucketed engine_config has no entry for resolved engine 'paddle_dynamic'; using an empty config
```

**判决**：❌ 推翻。`precision` 只对 `paddle_static` 引擎生效，当前是 `paddle_dynamic`，参数被静默忽略。

---

### 假设 5：显存池超配导致换页

**验证**：在 `import paddle` 之前限制分配器，强制小块增长。

```python
import os
os.environ["FLAGS_initial_gpu_memory_in_mb"] = "1024"
os.environ["FLAGS_reallocate_gpu_memory_in_mb"] = "256"
os.environ["FLAGS_fraction_of_gpu_memory_to_use"] = "0.85"
import paddle
```

**实测**：200 秒超时，仍卡。
（注：`reserved` 确实能压下来，但卡死症状不变）

**判决**：❌ 推翻。池子超配是**伴随现象**，不是根因。

---

### 假设 6：主线程/子线程问题（CUDA context 跨线程）

**为什么怀疑**：pipeline 的 VLM 跑在 `Thread-3 (_worker_vlm)` 子线程里，而直接调 `model.generate()` 在主线程。

**验证**：三种调用方式对比同一段 generate。

```python
# ① 主线程
model.generate(payload)
# ② 子线程
threading.Thread(target=lambda: model.generate(payload)).start()
# ③ 子线程 + 显式 set_device（模拟 TemporaryDeviceChanger）
def w():
    paddle.set_device("gpu:0")
    model.generate(payload)
```

**实测输出**：
```
[result] main-thread: 2.81s
[info] worker thread=Thread-1 (worker_plain)
[result] subthread-no-switch: 2.08s
[result] subthread-set_device: 2.09s
```

**判决**：❌ 推翻。**子线程完全正常，2.08 秒**。这同时证明"GPU 计算没问题"。

---

### 假设 7：队列/线程编排的并发问题

**为什么怀疑**：`pipeline.py:1423-1430` 起了 `_worker_input` / `_worker_cv` / `_worker_vlm` 三个线程 + 队列，怀疑 layout 和 VLM 并发抢 CUDA context。

**验证**：两个入口都试。

```python
# ① 构造参数
PaddleOCRVL(..., use_queues=False)
# ② predict 参数
pipeline.predict(img, use_queues=False)
```

**实测**：两个入口都仍卡。（且 `py-spy` 确认此时是 `MainThread`，不是子线程）

**判决**：❌ 推翻。关掉队列编排无效。

---

### 假设 8：`libcuda.so` 加载失败

**为什么怀疑**：每次启动日志都有
```
dynamic_loader.cc:425] The third-party dynamic library (libcuda.so) that Paddle depends on
is not configured correctly. (error code: libcuda.so: cannot open shared object file)
```

WSL 里只有 `libcuda.so.1`，`ldconfig` 缓存里没有不带版本号的 `libcuda.so`。

**验证与修复**：
```bash
sudo ln -sf /usr/lib/wsl/lib/libcuda.so.1 /usr/lib/x86_64-linux-gnu/libcuda.so
sudo ldconfig
ldconfig -p | grep 'libcuda\.so'          # 应出现不带版本的条目
python -c 'import ctypes; print(ctypes.CDLL("libcuda.so"))'   # 应成功
LD_DEBUG=libs python -c 'import ctypes; ctypes.CDLL("libcuda.so")' 2>&1 | grep libcuda
```

**实测**：符号链接建成，`ctypes.CDLL` 成功，`LD_DEBUG` 确认解析到
`/usr/lib/x86_64-linux-gnu/libcuda.so`（无 stubs 干扰）。**但 pipeline 依然卡死。**

**判决**：❌ 推翻（但**这个修复仍然要做**，它是其他 GPU 问题的前置条件）。

---

### 假设 9：CUDA 延迟加载（lazy module loading）

**为什么怀疑**：native 栈显示卡在 `cuLibraryGetModule`，这是 CUDA 12 的延迟加载机制。

**验证**：
```bash
export CUDA_MODULE_LOADING=EAGER
python ocr_script.py
```

**实测**：240 秒超时，仍卡。

**判决**：❌ 推翻。

---

### 决定性验证：官方 CLI 也一样

**为什么做**：如果官方入口也卡，就不是"我的调用方式错了"。

```bash
paddlex --pipeline PaddleOCR-VL-1.8 \
  --input /home/yz/tiny_test.png \
  --save_path /home/yz/pdx_out \
  --device gpu:0 --use_queues False
```

**实测**：同样卡死，栈完全相同：
```
phi::EmbeddingKernel<phi::dtype::bfloat16, phi::GPUContext>
```

**判决**：✅ **确认真因在 Paddle 的本地 VLM 推理路径，与调用方式无关。**

---

## 5. 真因

### 5.1 决定性证据：native 栈

```bash
sudo /home/yz/venvs/paddleocr/bin/py-spy dump --pid <PID> --native
```

输出（截取关键段）：

```
Thread 445802 (active): "Thread-3 (_worker_vlm)"
    0x... (libcuda.so.1.1)
    0x... (libcuda.so.1.1)
    0x... (libcuda.so.1.1)
    0x... (libcuda.so.1.1)
    0x... (libcuda.so.1.1)
    0x... (libcuda.so.1.1)
    cuLibraryGetModule (libcuda.so.1.1)          ← 卡在这里
    0x... (libcudart.so.12)
    0x... (libcudart.so.12)
    cudaLaunchKernel (libcudart.so.12)
    phi::EmbeddingKernel<phi::dtype::bfloat16, phi::GPUContext> (libphi_gpu.so)
    paddle::experimental::embedding (libphi_core.so)
    embedding_ad_func (libpaddle.so)
    paddle::pybind::eager_api_embedding (libpaddle.so)

Thread 440779 (idle): "MainThread"
    Condition.wait (threading.py:359)
    Queue.get (queue.py:180)
    _PaddleOCRVLPipeline.predict (paddlex/.../pipeline.py:1436)
```

### 5.2 机制解释

1. Paddle 的 VLM 推理走 **dygraph eager 模式**，每个算子逐次调度。
2. 每次 kernel launch 前，Paddle 要通过 `cuLibraryGetModule` 从 `libphi_gpu.so` 里取 module。
3. 在 **WSL2** 下，这个调用经 `dxg` 转发到 Windows 侧驱动，**跨 VM 边界**，且带全局锁。
4. 该锁被长期占用 → VLM 线程阻塞在 `cuLibraryGetModule`。
5. 主线程在 `Queue.get` 空等；CPU 在自旋（解释 190~200%）。
6. GPU 收不到 kernel（解释 4~6% 利用率）。
7. 显存已分配但不动（解释 59xx MiB 占满）。

### 5.3 为什么直接 `model.generate()` 不卡

**这一点尚未完全定位**，诚实记录：同样的张量、同样的 kwargs，直接调用 1.5~2 秒完成；经 pipeline 路径必卡。

已知的差异（均已单独测试且**不构成原因**）：
- BatchFeature vs plain dict → 两者都快
- `TemporaryDeviceChanger` 包裹 → 1.57s 正常
- `_switch_inputs_to_device` 重建张量 → 2.05s 正常
- 主线程 / 子线程 → 都正常
- preprocess 耗时 → 0.41s

**结论**：差异藏在 pipeline 更上层的编排里，但已无需继续深挖——因为绕开它就能工作（见第 6 节）。

---

## 6. 修复

两条路，**优先 A**（快 8 倍且功能完整）。

### 方案 A：官方 pipeline + 本地 vLLM 服务（推荐）

**原理**：把 VLM 换成 HTTP 后端（`vl_rec_backend="vllm-server"`），Paddle 只跑版面检测（PP-DocLayoutV4，无此问题），VLM 交给 vLLM。**卡死症状完全消失，官方全部功能保留。**

**前置**：vLLM 服务已启动（首次安装见 `04-vllm-startup.md`）。

```bash
# 步骤 1：起服务（首次会下载 ~2GB 权重，约 3 分钟）
bash scripts/serve/start_vllm.sh

# 步骤 2：确认服务就绪
curl http://127.0.0.1:8118/v1/models
```

**预期输出**：
```json
{"object":"list","data":[{"id":"PaddleOCR-VL-1.8-0.9B","object":"model","root":"PaddlePaddle/PaddleOCR-VL","max_model_len":4096,...}]}
```

```bash
# 步骤 3：跑 OCR
source /home/yz/venvs/paddleocr/bin/activate
python scripts/ocr/ocr_vllm.py --input scan.pdf --out ./ocr_out
```

**预期输出**：
```
[info] device=gpu:0 backend=http://127.0.0.1:8118/v1
[info] pipeline ready 2.1s
[info] pdf pages total=2 selected=2
[stage] predict 2 page(s) in 16.2s
[stage] restructure 0.0s -> 1 doc(s)
[file] out/test2p/test2p.md (15180 bytes, 1 images)
[done]
```

### 方案 B：本地 driver（不需要 vLLM 服务）

**原理**：绕开 `pipeline.predict()` 的三线程队列，按顺序直调官方组件。

```bash
source /home/yz/venvs/paddleocr/bin/activate
python scripts/ocr/ocr_document_gpu.py --input page.png --out ./ocr_out
```

**预期输出**：
```
[page 1/1] layout 31 boxes, 31 cropped
  [1/31] doc_title: 2.19s 16 chars
  ...
[timing] layout+30blocks+assemble = 95.0s
[file] out/page.md (7507 bytes)
```

**代价**：慢约 8 倍，且图片只输出占位符（无真实 jpg）。

### 两方案对比（实测）

| | A：vLLM | B：本地 driver |
|---|---|---|
| 单页耗时 | **9.6s** | 82.8s |
| 2 页 PDF | **19.6s**（合并后 16.2s） | 163.9s |
| 真实图片导出 | ✅ `imgs/*.jpg` | ❌ 仅占位符 |
| 跨页合并 | ✅ 官方 `restructure_pages` | ✅ `merge_tables_across_pages` |
| 需要常驻服务 | 是（占 ~5.8GB 显存） | 否 |
| 显存要求 | vLLM 5.8GB + layout | layout + VLM 交替 |

---

## 7. 怎么确认真的修好了（硬指标）

**不要用"没报错"判断。** 用这三条：

### ① 时间门槛

| 场景 | 合理耗时 | 异常信号 |
|---|---|---|
| vLLM 后端，单页 | 8~15s | > 60s |
| vLLM 后端，2 页 PDF | 15~25s | > 90s |
| 本地 driver，单页 | 80~120s | > 300s |

### ② GPU 利用率必须出现峰值

修复后跑 OCR 时，另开终端：

```bash
nvidia-smi --query-gpu=utilization.gpu --format=csv,noheader,duty_cycle -l 1
```

**必须看到 60% 以上的峰值**。全程 5% 左右 = 还是没修好。

### ③ 输出内容要能核对

```bash
head -5 out/<name>.md
```

**必须是非空、可读的中文**。实测样例：
```markdown
# 助力双方交往 搭建友谊桥梁

本报记者 沈小晓 任彦 黄培昭

<div style="text-align: center;"><img src="imgs/img_in_image_box_758_196_1471_673.jpg" .../></div>
```

空字符串或乱码 = 没成功（注意：终端显示乱码可能只是编码问题，用 `Read` 或 `cat` 到文件确认）。

---

## 8. 如果照做了还是不行

按症状分支：

| 症状 | 去哪查 |
|---|---|
| `start_vllm.sh` 起不来 / `EngineCore failed to start` | → `04-vllm-startup.md` |
| vLLM 起来了但报 404 模型不存在 | → `04-vllm-startup.md` 的「模型名别名」 |
| 报 `mm_processor_kwargs are disabled` | → `04-vllm-startup.md` 的「trust-request-mm-kwargs」 |
| predict 仍卡死 | 打印 `pipeline.paddlex_pipeline.model_settings`，确认 `vl_rec_backend` 真的是 `vllm-server`（可能配置未透传） |
| predict 报 CUDA OOM | vLLM 占太多显存 → 降 `VLLM_GPU_UTIL=0.7` 重启服务 |
| 本地 driver 报找不到 `PaddleOCRVLBlock` | PaddleOCR 升级导致私有 API 变更 → 查 `upgrade.md` |
| 多个 paddleocr 进程同时存在 | → `05-zombie-processes.md` |

---

## 9. 完整时间线（当天实测）

| 时间 | 事件 | 结论 |
|---|---|---|
| 10:44 | 检查日志，无 OOM/fallback | 排除显存降级 |
| 10:44 | `diag_gpu.py`：570 参数全在 GPU | 推翻假设 1 |
| 10:47 | 清理僵尸进程，显存回 336 MiB | 排除多进程抢显存 |
| 10:51 | 64×32 极小图 + 4 token，150s 超时 | 推翻假设 3 |
| 10:54 | 加 `LD_LIBRARY_PATH`，仍超时 | 假设 8 初判失败 |
| 11:05 | 微基准：matmul 0.5ms / embedding 0.1ms | **确认 GPU 正常** |
| 11:20 | `diag_dtype`：allocated 2767 / reserved 7142 | 发现池子超配 |
| 11:33 | 实测 CPU 193% / GPU 6% | 确认"忙但不干活" |
| 11:38 | `faulthandler` 抓栈到 embedding | 定位到算子级 |
| 11:47 | 直接 `model.generate` = 1.5s | **确认 pipeline 有问题** |
| 12:14 | 子线程测试 2.08s | 推翻假设 6 |
| 12:30 | 官方 CLI 同样卡 | **确认真因在 Paddle** |
| 12:53 | 修 libcuda 符号链接，仍卡 | 推翻假设 8 |
| 13:0x | `CUDA_MODULE_LOADING=EAGER`，仍卡 | 推翻假设 9 |
| 13:14 | vLLM 装上（vllm 0.34.0） | 装 vLLM 见 04 |
| 13:30 | vLLM 服务启动成功 | — |
| 13:33 | **pipeline + vLLM 后端 5.9s 返回** | ✅ **打通** |
| 13:40 | 官方 demo 图 9.6s，输出真实图片 | ✅ 验证完成 |
| 14:0x | 2 页 PDF 16.2s，跨页合并生效 | ✅ 多页验证 |

---

## 10. 相关源码位置（便于升级后复查）

| 位置 | 作用 |
|---|---|
| `paddlex/inference/pipelines/paddleocr_vl/pipeline.py:1436` | 主线程 `Queue.get` 等待点 |
| `paddlex/inference/pipelines/paddleocr_vl/pipeline.py:1423-1430` | 三线程 `_worker_input` / `_worker_cv` / `_worker_vlm` 启动 |
| `paddlex/inference/pipelines/paddleocr_vl/pipeline.py:640-674` | `_run_pixel_group` 逐块 VLM 调用 |
| `paddlex/inference/models/doc_vlm/predictor.py:247` | `TemporaryDeviceChanger` 包裹 generate |
| `paddle/nn/functional/input.py:336` | `_C_ops.embedding`（栈顶） |
| `paddleocr/_constants.py:15` | `DEFAULT_DEVICE = None` |

---

## 11. 遗留风险

1. **`model.generate` 直调与 pipeline 路径的差异未完全定位**——只知道前者快、后者卡。如果 PaddleOCR 后续版本改了编排逻辑，行为可能变化，届时需重测。
2. **原生 Linux 未验证**——本结论基于 WSL2；裸机 Linux 可能不复现。
3. **大显存卡未验证**——12GB/24GB 是否也触发未知。
4. vLLM 服务常驻占约 **5.8GB 显存**，与 Paddle 版面模型共存；显存更小的卡需降 `VLLM_GPU_UTIL`。
