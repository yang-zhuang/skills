---
name: paddleocr-wsl-deploy
description: 在 Windows 的 WSL 中部署并运行 PaddleOCR-VL 文档解析（PDF/扫描件/图片 → Markdown）。覆盖 WSL 安装、Python 环境、PaddleOCR + vLLM 双路线、GPU 卡死排查、版本升级适配。当用户要求“在 WSL 部署 PaddleOCR”“跑 PaddleOCR-VL”“OCR 转 Markdown”“GPU 上跑不起来/卡死”“升级 PaddleOCR”时使用。
agent_created: true
---

# 在本机 WSL 部署 PaddleOCR-VL

把 PaddleOCR-VL 文档解析跑到 Windows 本地的 WSL 里，输入 PDF / 扫描件 / 图片，输出 Markdown（含表格 HTML、标题层级、图片文件）。

**本 skill 的核心价值**：记录了本机踩过的全部坑，包括一个**官方 pipeline 和官方 CLI 都会卡死**的问题及其解法。

---

## 一、我要做什么 → 读哪份

> **先看第一个表行**：有 6 件事脚本替你做不了，必须你亲手做（含所需文件、预期输出、失败处理）。

| 诉求 | 读这个 |
|---|---|
| **哪些事必须我自己动手**（含所需文件） | ⭐ [`references/manual-steps.md`](references/manual-steps.md) |
| **这台机器什么配置 / 性能数字在哪测的** | 🖥 [`references/test-machine.md`](references/test-machine.md) |
| **从零部署**（第一次装） | [`references/install/setup.md`](references/install/setup.md) |
| **已经装好，只想跑 OCR** | [`references/runtime/ocr-workflows.md`](references/runtime/ocr-workflows.md) |
| **觉得慢，想提速** | ⚡ [`references/runtime/performance-tuning.md`](references/runtime/performance-tuning.md)（并发 / 显存配置 / 批大小） |
| **让别人也能用**（局域网网页 + API） | [`references/runtime/lan-service.md`](references/runtime/lan-service.md) |
| **报错 / 卡住 / 跑不动** | [`references/troubleshooting/README.md`](references/troubleshooting/README.md)（按症状索引） |
| **升级 PaddleOCR / 换模型** | [`references/upgrade.md`](references/upgrade.md) |
| **想知道为什么这样设计**（防止改回去） | [`references/design-notes.md`](references/design-notes.md) |
| **这台机器能不能跑 / 记录配置** | `python scripts/diag/collect_machine_info.py` |
| **Windows 怎么访问 WSL 里的服务** | [`references/reference/wsl_guide.md`](references/reference/wsl_guide.md) |

**遇到问题先查 troubleshooting，不要重走排查路。** 那个 GPU 卡死问题有 9 个已被实测推翻的假设，重走一遍要花 6 小时。

### 必须人工完成的 6 件事（速览）

| # | 步骤 | 用哪个文件 | 在哪运行 |
|---|---|---|---|
| 1 | 启用 WSL + 装 Ubuntu | `scripts/install/install_wsl.ps1` | **管理员** PowerShell |
| 2 | 首次启动 Ubuntu 设用户名密码 | 无（点开始菜单的 Ubuntu） | 手动交互 |
| 3 | 配局域网端口转发 | `scripts/serve/lan_forward.ps1` | **管理员** PowerShell |
| 4 | 起 vLLM 服务 | `scripts/serve/start_vllm.sh` | WSL |
| 5 | 起 OCR 服务 | `scripts/serve/ocr_server.py` | WSL |
| 6 | 升级时改版本号 | `config/versions.env` | 任意编辑器 |

细节（为什么必须人工、预期输出、失败怎么办）→ [`references/manual-steps.md`](references/manual-steps.md)

---

## 二、快速开始（环境已就绪时）

```bash
# 0) 自检：版本、模型、服务是否一致
python scripts/diag/check_env.py

# 1) 起 vLLM 服务（首次会下载 ~2GB 权重）
bash scripts/serve/start_vllm.sh &

# 2) 跑 OCR
source ~/venvs/paddleocr/bin/activate
python scripts/ocr/ocr_vllm.py --input 你的文件.pdf --out ./ocr_out
```

**通过标准**（三条都要）：

| # | 检查 | 期望 |
|---|---|---|
| 1 | 耗时 | 单页 8~15s，2 页 PDF 15~25s |
| 2 | GPU 利用率 | 跑时 `nvidia-smi` 出现 **60%+** 峰值 |
| 3 | 输出 | `.md` 非零字节、中文可读、`imgs/` 下有真实 jpg |

---

## 三、两条运行路线

| | **A：官方 pipeline + vLLM**（推荐） | B：本地 driver |
|---|---|---|
| 脚本 | `scripts/ocr/ocr_vllm.py` | `scripts/ocr/ocr_document_gpu.py` |
| 单页耗时 | **9.6s** | 82.8s |
| 真实图片导出 | ✅ `imgs/*.jpg` | ❌ 仅坐标占位 |
| 需要常驻服务 | 是（~5.8GB 显存） | 否 |
| 显存要求 | vLLM 5.8GB + 版面模型 | 交替使用，峰值低 |
| 何时选 | 默认 | 显存 < 6GB / 不想常驻服务 |

**为什么 A 更快也更稳**：本机的 Paddle **本地 VLM 推理**会卡死（详见 troubleshooting 03）。
把 `vl_rec_backend` 换成 `vllm-server` 后，Paddle 只跑版面检测，VLM 走 HTTP，问题消失且能批处理。

### 耗时对比（严格同条件：同一张 demo 图 / 31 块 / 输出 2696 字符）

> 🖥 **测试环境**：NVIDIA RTX 3050 **6GB**（驱动 595.79）+ i5-14400F + WSL2 Ubuntu 26.04。
> 这是消费级小显存卡，**换机器必须重测**。完整配置见 [`references/test-machine.md`](references/test-machine.md)。

| 方式 | 耗时 | 结论 |
|---|---|---|
| **CPU**（官方 pipeline） | **594.3s**（9分54秒） | 能跑，慢 62 倍，无实用价值 |
| **GPU 本地 VLM**（官方 pipeline） | **卡死** | 本机 bug，见 troubleshooting/03 |
| **GPU + vLLM**（官方 pipeline） | **9.6s** | 推荐 |
| GPU 本地（自写 driver，非 pipeline） | 82.8s | 兜底方案 |

三条硬结论：
1. CPU 约 10 分钟/页，10 页文档要 1.5 小时
2. GPU 走官方 pipeline 不是"慢"，是**永远不返回**
3. vLLM 比 CPU 快 **62 倍**，输出字符数完全一致（2696）

### 提速：改一个数字，多页文档快 48%

`config/versions.env` 里：

```bash
VLLM_CLIENT_CONCURRENCY="16"     # 旧默认 4
```

实测（8 页 PDF，248 个版面块）：

| 并发 | 8 页耗时 |
|---|---|
| 4（旧默认） | 61.3s |
| **16（新默认）** | **28.5~31.9s（−48%~53%）** |
| 32 | 27.4s（边际收益已很小） |

**调之前 4 页要 32.6s，调之后 8 页只要 31.9s**——同样时间干两倍的活。

⚠️ **不要调大 `VLLM_MAX_BATCHED_TOKENS`**：实测 4096 比 2048 **慢 16%**（OCR 是"块多但每块小"的负载，
等大 batch 凑满反而浪费）。详见 [`references/runtime/performance-tuning.md`](references/runtime/performance-tuning.md)。

### 显存怎么配（含"能不能打满"）

6GB 卡实测：**空闲 4041 MiB(66%) → 跑 OCR 峰值 5722 MiB(93%)**，余 422 MiB 留给 Paddle 版面模型。

**跑起来就已经打满到 93%**，再压只会 OOM（不是变慢）。

按显存填 `VLLM_GPU_UTIL`：

| 显存 | 4GB | **6GB** | 8GB | 12GB | 24GB |
|---|---|---|---|---|---|
| 建议值 | 0.70 | **0.85** | 0.88 | 0.90 | 0.93 |

显存构成分解、为什么不能打满、OOM 排查 → [`performance-tuning.md` §9](references/runtime/performance-tuning.md)

复现：`python scripts/diag/bench_compare.py --modes cpu,gpu,vllm`
（CPU 约 10 分钟；`gpu` 模式会卡死，那正是问题 03 的复现）

### 给别人用（局域网）

```bash
# 起服务（网页 + API 双入口）
python scripts/serve/ocr_server.py --host 0.0.0.0 --port 8200

# Windows 侧做端口转发（管理员 PowerShell，一次）
powershell -ExecutionPolicy Bypass -File scripts\serve\lan_forward.ps1
```

同事浏览器打开 `http://<你的局域网IP>:8200`，拖 PDF 进去，下载 zip（md + 图片）。
程序调用见 [`references/runtime/lan-service.md`](references/runtime/lan-service.md)。

---

## 四、版本管理（升级只改一个文件）

所有版本集中在 **[`config/versions.env`](config/versions.env)**。脚本里不再硬编码版本号。

```bash
# 升级三步
vim config/versions.env                              # ① 改版本
python scripts/diag/check_env.py                     # ② 自检
bash scripts/diag/verify_deploy.sh                   # ③ 端到端验证
```

`check_env.py` 会对照输出（✓/✗）：

```
配置文件: .../config/versions.env
────────────────────────────────────────────────────────
✓ paddleocr 包               paddleocr 3.8.0 / paddle 3.2.1 / cuda=True / device=gpu:0
✓ 可用 pipeline 版本         ['v1', 'v1.5', 'v1.6', 'v1.8'] / 配置用 v1.8
✓ 已下载模型                PaddleOCR-VL-1.8 (1926MB) / 配置 PaddleOCR-VL-1.8-0.9B
✓ vLLM 服务                 models=['PaddleOCR-VL-1.8-0.9B', 'PaddlePaddle/PaddleOCR-VL']
✓ gcc（vLLM/Triton 需要）    已安装
✓ libcuda.so 符号链接        /usr/lib/x86_64-linux-gnu/libcuda.so
```

**可升级性设计**：
- 版本集中 → 改 1 处而非 38 处
- 能探测的自动探测（pipeline 版本、已下载模型、vLLM 注册名）
- 私有 API 用 `hasattr` 保护，失败给可定位提示
- 详见 [`references/upgrade.md`](references/upgrade.md)

---

## 五、关键事实（部署前必读）

| 事实 | 值 | 影响 |
|---|---|---|
| Python 支持范围 | **3.9 – 3.13** | Ubuntu 26.04 自带 3.14，必须另装 3.12 |
| 显存需求 | 权重仅 **2767 MiB** | 6GB 卡够用；"装不下"是误判 |
| 模型规模 | 0.9B VLM + PP-DocLayoutV4 版面模型 | 不是 2B |
| vLLM 是否必须 | **否** | 但它能绕过本机的卡死问题，且快 8 倍 |
| 官方 Docker | **不需要** | vLLM 0.11.1+ 原生支持，直接 serve HF 模型 |

**已知会踩的坑**（详情见 troubleshooting）：
1. `wsl.exe` 被沙箱黑名单拦截 → 只能用户手动装
2. Ubuntu 26.04 自带 Python 3.14 → 装 3.12
3. WSL 内 pip 不走 Windows 代理 → 动态取网关
4. 命令超时后进程仍在跑 → 堆僵尸抢显存
5. **官方 pipeline 卡死** → 换 vLLM 后端
6. 装 vLLM 遇 4 个坑（无 gcc / flashinfer / 模型名 / mm-kwargs）

---

## 六、目录结构

```
SKILL.md                        ← 本文件（入口）
config/versions.env             ← 版本唯一真相源
references/
  manual-steps.md               ← ⭐ 必须人工完成的 6 件事（含所需文件）
  test-machine.md               ← 🖥 测试机基线（所有性能数据的出处）
  install/setup.md              ← 从零部署（正向流程）
  runtime/ocr-workflows.md      ← 用法、参数、输出结构、prompt 映射
  runtime/performance-tuning.md ← ⚡ 提速实测（并发/批大小/瓶颈分析）
  runtime/lan-service.md        ← 局域网网页 + API 服务
  troubleshooting/
    README.md                   ← 症状索引
    01-wsl-setup.md             ← WSL 安装/黑名单/GPU 直通
    02-python-env.md            ← 3.14 不兼容/代理/wheel 源
    03-pipeline-stall.md        ← ★ 卡死排查（9 假设 + native 栈）
    04-vllm-startup.md          ← vLLM 5 个坑
    05-zombie-processes.md      ← 僵尸进程/显存占用
    06-powershell-encoding.md   ← PowerShell 中文导致语法错
  design-notes.md               ← 方案演进史（防止改回去）
  upgrade.md                    ← 升级检查清单
  reference/                    ← 官方文档快照、命令速查、WSL 指南
scripts/
  _versions.sh / _versions.py   ← 版本加载器（被其他脚本 source/import）
  install/                      ← WSL 安装、PaddleOCR/vLLM 安装
  serve/start_vllm.sh           ← 起 vLLM 服务
  ocr/                          ← 两个 OCR driver
  diag/                         ← 诊断与自检
machine_info/                   ← 硬件配置历史记录
```

---

## 七、脚本索引

| 脚本 | 用途 |
|---|---|
| `scripts/_versions.sh` / `scripts/_versions.py` | **内部模块**：被其他脚本 source / import，读出 `config/versions.env`。不要直接运行 |
| `scripts/install/check_wsl.sh` | WSL 安装状态检测 |
| `scripts/install/install_wsl.ps1` | 一键启用 WSL（需用户提权） |
| `scripts/install/deploy_in_wsl.sh` | WSL 内一键部署（GPU/CPU 自动判） |
| `scripts/install/deploy_resume.sh` | 断点续跑部署（适配 26.04 + 3.14） |
| `scripts/install/background_install.sh` | 后台跑部署（`start`/`status`/`log`/`stop`），断线不中断 |
| `scripts/install/finish_install.sh` | 收尾补装（网络超时后只补 paddleocr + 验证） |
| `scripts/install/install_vllm.sh` | 装 vLLM（独立 venv + 清华源） |
| `scripts/serve/start_vllm.sh` | **起 vLLM 服务**（6GB 显存调参） |
| `scripts/serve/ocr_server.py` | **局域网服务**：网页 + API 双入口 |
| `scripts/serve/api_client.py` | **端到端客户端**：上传→轮询→下载→解压（可直接跑） |
| `scripts/serve/lan_forward.ps1` | Windows 端口转发到 WSL（管理员运行） |
| `scripts/diag/bench_compare.py` | **同条件对比** CPU/GPU/vLLM 耗时 |
| `scripts/ocr/ocr_vllm.py` | **首选 OCR 入口**（官方 pipeline + vLLM） |
| `scripts/ocr/ocr_document_gpu.py` | 备选 OCR（不依赖 vLLM 服务） |
| `scripts/ocr/minimal_ocr_gpu.py` | 极简版（整页单次识别） |
| `scripts/ocr/test_vllm_backend.py` | vLLM 连通性快速验证 |
| `scripts/diag/check_env.py` | **版本自检**（升级后用） |
| `scripts/diag/verify_deploy.sh` | 端到端验证 |
| `scripts/diag/clean_and_verify.sh` | 清理残留进程 + 干净验证 |
| `scripts/diag/diag_gpu.py` | 设备选择 + 参数放置 |
| `scripts/diag/diag_dtype.py` | 权重 dtype + 显存占用 |
| `scripts/diag/diag_vram.py` | 物理显存 vs 分配器池 |
| `scripts/diag/micro_bench.py` | 算子级 GPU 基准 |
| `scripts/diag/collect_machine_info.py` | 采集硬件配置 |

---

## 八、实测基线（RTX 3050 6GB + 驱动 595.79）

| 场景 | 耗时 |
|---|---|
| 版面检测（官方 demo，31 框） | 1.63s |
| vLLM 单页（31 块） | 9.6s |
| vLLM 2 页 PDF（合并） | 19.6s |
| 本地 driver 单页 | 82.8s |
| 本地 driver 2 页 PDF | 163.9s |
| vLLM 服务启动（含首次下载） | ~3 分钟 |

升级后若耗时超基线 2 倍，先查 [`references/upgrade.md`](references/upgrade.md) §5。
