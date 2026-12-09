# 05 · 僵尸进程抢显存

> 覆盖：命令超时后进程仍在后台跑、多次重试堆叠多个推理进程、6GB 卡被互相挤爆、`pkill -f` 连带杀掉自己的 shell。

---

## 1. 如何避免（事前）

**核心原则：命令超时 ≠ 进程结束。**

每次 `timeout` 或命令被中断后，**先查进程，再决定要不要重跑**：

```bash
# 查有没有残留
ps -eo pid,etime,time,pcpu,args | grep -E 'paddleocr|ocr_vllm|ocr_document' | grep -v grep

# 查显存有没有被占住
nvidia-smi --query-gpu=memory.used --format=csv,noheader
```

**判断标准**：

| 显存占用 | 含义 |
|---|---|
| 300~400 MiB | 干净（只有驱动上下文） |
| 5900+ MiB 且无服务在跑 | **有僵尸进程**，先清理 |
| 5846 MiB 且 `vllm serve` 在跑 | 正常（vLLM 服务） |

---

## 2. 症状

### 症状 1：显存被占满但没有"看得见"的任务

```
$ nvidia-smi
|    0  NVIDIA GeForce RTX 3050 ...  5900MiB / 6144MiB |  4%  |
|    0  N/A  N/A   30945      C   /python3.12                      N/A |
```

**判定**：有残留进程占着显存。

### 症状 2：越跑越慢 / 反复失败

```
# 第一次跑：跑了 5 分钟超时
# 第二次跑：跑了 3 分钟就 OOM
# 第三次：直接 CUDA error
```

**判定**：每重试一次就多一个进程，在 6GB 卡上互相抢显存。

### 症状 3：`pkill` 之后自己的 shell 也死了

```
$ pkill -9 -f run_with_device
Exit Code: 9          ← 命令把自己杀了
```

**根因**：`pkill -f` 匹配的是**完整命令行**。你的 shell 命令行里如果包含
`run_with_device` 这个字符串（例如 `bash -lc "... pkill -f run_with_device ..."`），
它也会被匹配到并杀死。

---

## 3. 排查过程

### 步骤 1：列出所有 Python 进程及其资源占用

```bash
ps -eo pid,comm,etime,time,pcpu,pmem,rss,args --sort=-pcpu | awk 'NR==1 || $2 ~ /^python/'
```

**关注字段**：
- `etime`（已运行时长）：几分钟以上 + 无输出 = 可疑
- `time`（累计 CPU 时间）：持续增长 = 在忙
- `rss`：单位 KB，推理进程通常 1~3GB

### 步骤 2：确认是不是僵尸（而不是正常运行）

```bash
# 任务是否真的在推进？看输出目录有没有新文件
ls -la <output_dir>/

# 看栈在干什么
sudo ~/venvs/paddleocr/bin/py-spy dump --pid <PID>
```

**判定**：
- 输出目录为空 + 栈固定不动 + CPU 满 = 僵尸/卡死（见 `03-pipeline-stall.md`）
- 输出目录有新文件 = 正常在跑，别杀

### 步骤 3：确认显存归属

```bash
nvidia-smi --query-gpu=memory.used --format=csv,noheader
nvidia-smi | tail -8      # 看 Processes 表里的 PID
```

---

## 4. 修复

### 4.1 正确杀进程（不要用 `pkill -f`）

```bash
# 按可执行名精确过滤——comm 是进程名（python3.12），不含命令行参数
ps -eo pid,comm | awk '$2 ~ /^python/ {print $1}' | while read p; do kill -9 "$p" 2>/dev/null; done

# 确认
ps -eo pid,comm | awk '$2 ~ /^python/'
nvidia-smi --query-gpu=memory.used --format=csv,noheader
```

**为什么这样安全**：`comm` 字段只有进程名（`python3.12`），而你的 shell 是 `bash`，
永远不会被匹配到。

### 4.2 只杀特定脚本的进程（更精准）

```bash
# 先看，确认要杀的
pgrep -a -f 'ocr_vllm.py'

# 再按 PID 杀（逐个确认，不用 -f 模式批量杀）
kill -9 <PID1> <PID2>
```

### 4.3 杀 vLLM 服务

```bash
ps -eo pid,args | grep 'vllm serve' | grep -v grep      # 先看
ps -eo pid,comm | awk '$2 ~ /^python|^vllm/ {print $1}' | while read p; do kill -9 "$p"; done
sleep 3
nvidia-smi --query-gpu=memory.used --format=csv,noheader   # 应回落到 300MiB 左右
```

**注意**：vLLM 有 EngineCore 子进程，要一起杀；杀完等 2~3 秒让驱动回收显存。

---

## 5. 验证

```bash
echo "=== 进程 ==="; ps -eo pid,comm | awk '$2 ~ /^python/ {print}' | head
echo "=== 显存 ==="; nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader
echo "=== GPU 是否可用 ==="; source ~/venvs/paddleocr/bin/activate && python -c "import paddle; paddle.set_device('gpu:0'); print(paddle.device.get_device())"
```

**预期**：
```
=== 进程 ===
（空，或只有预期的服务）
=== 显存 ===
336 MiB, 6144 MiB          ← 干净
=== GPU 是否可用 ===
gpu:0
```

**清理前后的实测对照**（本项目）：

| 状态 | 显存 |
|---|---|
| 有残留推理进程 | 5900 MiB |
| 清理后 | 336 MiB |
| vLLM 服务常驻 | 5846 MiB |

---

## 6. 如果这步失败

| 症状 | 下一步 |
|---|---|
| 杀完显存不降 | 等 5~10 秒（驱动延迟回收）；仍不降则 `wsl --shutdown` 后重启 WSL |
| 进程杀不掉（D 状态） | 不可中断睡眠，只能重启 WSL |
| 杀完还是 OOM | 确认没有其他程序的 GPU 占用（`nvidia-smi` 的 Processes 表） |
| 反复出现僵尸 | 检查是不是脚本里没设 `timeout`，或超时时间设太短（< 实际耗时） |

---

## 7. 设计上的预防（已写进脚本）

1. **所有长任务都套 `timeout`**，避免无限挂起：
   ```bash
   timeout 300 python script.py
   ```
2. **超时后先查进程**，不要直接重跑。
3. **杀进程用 `comm` 匹配**，不用 `-f`（避免自杀）。
4. **跑前先看显存**，确认干净再启动。
5. 清理脚本：`scripts/diag/clean_and_verify.sh`（杀残留 → 查显存 → 单次干净验证）。

---

## 8. 实测教训（本项目真实踩坑）

| 时间 | 事件 |
|---|---|
| 首次超时后 | 未查进程直接重跑，先后堆积多个 `paddleocr doc_parser` |
| 结果 | 6GB 显存被 4 个进程分摊，全部卡死，误判为"安装失败" |
| 排查 | `ps -eo pid,args \| grep paddleocr` 发现 3~4 个残留 PID |
| 修复 | 全杀后显存回 336 MiB，单次干净验证通过 |
| 二次踩坑 | 用 `pkill -9 -f run_with_device` 清理，**把自己的 shell 也杀了**（Exit Code 9） |
| 最终做法 | 改成按 `comm` 匹配 PID 再逐个 `kill` |
