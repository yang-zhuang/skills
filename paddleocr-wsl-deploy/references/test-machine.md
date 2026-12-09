# 测试机基线（所有性能数据的出处）

> **为什么要有这份文档**：本 skill 里所有耗时、显存、并发数字都来自下面这一台机器。
> 看到"9.6 秒/页"时，必须知道它是 **6GB 消费级显卡**跑出来的——不是 A100，也不是服务器卡。
> **换机器后这些数字全部需要重测**，方法和对照组见 §5。

采集时间：2026-12-09（UTC 20261209T0336）
采集脚本：`python scripts/diag/collect_machine_info.py --side windows|wsl`

---

## 1. 硬件

| 项目 | 值 | 影响 |
|---|---|---|
| **GPU** | **NVIDIA GeForce RTX 3050, 6144 MiB, 驱动 595.79, CC 8.6** | 决定了 `VLLM_GPU_UTIL=0.85`、峰值 93% 的结论 |
| CPU | Intel Core i5-14400F（10 物理核 / 16 逻辑核） | CPU 模式下 8 页约 10 分钟 |
| 内存（Windows） | 31.78 GB | — |
| **内存（WSL 分配）** | **15.51 GB** | WSL 默认只分一半！CPU 模式加载 0.9B 权重会吃到 11 GB，接近上限 |
| 磁盘（WSL） | 1007 GB，可用 942 GB | vLLM venv 8.8GB + 模型 1.9GB + 2GB 权重，空间充裕 |
| 虚拟显示 | GameViewer Virtual Display Adapter（远控软件） | 无影响，但说明这是远程桌面环境 |

**WSL 内存只有一半是重要限制**：
跑 `bench_compare.py --modes cpu` 时内存会到 11/15 GB，和其他重任务同时跑容易 OOM。
如需更多，在 `C:\Users\<用户>\.wslconfig` 里设 `[wsl2] memory=24GB`。

---

## 2. 操作系统与内核

| 项目 | 值 |
|---|---|
| Windows | Windows 10 专业版，Build 19045 |
| WSL | WSL2，systemd 可用 |
| 发行版 | Ubuntu 26.04.1 LTS |
| 内核 | 6.18.58.1-microsoft-standard-WSL2 |
| GPU 直通 | WSL 内 `nvidia-smi` 可列出 RTX 3050（YES） |

---

## 3. 软件栈版本

| 组件 | 版本 | 说明 |
|---|---|---|
| Python（WSL） | **3.12.16** | Ubuntu 26.04 自带 3.14 不支持，用 uv 单装 |
| Python（Windows） | 3.13.14 | 只用于宿主机侧脚本 |
| paddlepaddle-gpu | **3.2.1（cu126）** | 与驱动 595.79 / CUDA 12.6 匹配 |
| paddleocr | **3.8.0** | PyPI 当时最新；官方文档写的 3.9.0 不存在 |
| PaddleOCR-VL | **1.8（0.9B）** | 识别模型 |
| PP-DocLayoutV4 | 随 paddleocr 3.8.0 | 版面模型 |
| vLLM | **0.34.0** | 独立 venv |
| torch | 2.14.0+cu130 | vLLM 固定版本 |
| transformers | 5.22.2 | vLLM 固定版本 |

> 这些版本号不在文档里写死，统一由 `config/versions.env` 管理。
> 用 `python scripts/diag/check_env.py` 可对比当前机器与配置是否一致。

---

## 4. 性能数据与测试环境对应表

**每一条耗时都标注了测它的配置**，不要跨配置比较。

| 数据 | 值 | 测试条件 |
|---|---|---|
| CPU 单页（31 块） | **594.3s** | 官方 demo 1524×1368，`max_new_tokens=512`，纯 CPU |
| GPU 本地 pipeline | **卡死** | 同图，`pipeline.predict` 本地 VLM |
| GPU + vLLM 单页 | **9.6s** | 同图，vLLM 后端，并发 4 |
| GPU + vLLM 2 页 | **19.6s** | 同图复制 2 页 |
| GPU + vLLM 4 页 | **32.6s** | 并发 4 |
| GPU + vLLM 8 页 | **61.3s** | 并发 4 |
| GPU + vLLM 8 页 | **28.5~31.9s** | 并发 16（推荐配置） |
| GPU + vLLM 8 页 | **27.4s** | 并发 32 |
| 显存峰值（8 页） | **5722 MiB / 6144（93%）** | 并发 16 |
| GPU 利用率峰值 | **97%** | 同上 |
| 版面检测 | 1.63s / 31 框 | 单页 |
| vLLM 服务启动 | 约 3 分钟 | 含首次下载 2GB 权重 |

**校验对比是否公平**：看 `blocks`（版面块数）和 `markdown_chars`（输出字符数）是否一致。
不一致说明输入或参数不同，数据不可比。`bench_compare.py` 会自动输出这两项。

---

## 5. 换机器后怎么重测

```bash
# 1. 先采一份基线，存进 machine_info/
python scripts/diag/collect_machine_info.py --output-dir ./machine_info --side windows
# WSL 内
python3 scripts/diag/collect_machine_info.py --output-dir ~/mi --side wsl

# 2. 版本自检（会告诉你哪些版本和配置不一致）
python scripts/diag/check_env.py

# 3. 同条件性能对比（同一张图、同样参数）
python scripts/diag/bench_compare.py --modes gpu,vllm --json /tmp/bench.json

# 4. 扫并发找拐点
for C in 4 8 16 24; do
  python scripts/ocr/ocr_vllm.py --input test8p.pdf --out /tmp/t8_$C --concurrency $C \
    2>&1 | grep "stage] predict"
done
```

**换机器后必须重新确认的三件事**：

1. **`VLLM_GPU_UTIL`**：按 `总显存 − 1.7GB(Paddle) − 0.5GB(余量)` 重算（见 `performance-tuning.md` §9.3）
2. **并发拐点**：6GB 卡是 16，大显存卡可能更高
3. **能否打满**：跑 OCR 时看峰值，贴到 95%+ 且报 OOM 就要降

---

## 6. 原始采集记录

`machine_info/` 目录存放 `collect_machine_info.py` 生成的原始快照（JSON + Markdown），
已在 `.gitignore` 中忽略，**不入库**——因为里面是某次部署时点的状态，对他人无复用价值。

本文件是它的整理版，是入库的那一份。
