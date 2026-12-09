# 官方参考文档与升级对照

本文件是这个 skill 唯一记录“版本数字”和“官方链接”的地方。升级时只改这里，不要在 SKILL.md 里散落改版本号。

## 一、官方参考文档清单

| 用途 | 文档 | 链接 |
| --- | --- | --- |
| VL-1.8 模型说明（主参考） | PaddleOCR-VL-1.8 简介 | https://www.paddleocr.ai/main/version3.x/algorithm/PaddleOCR-VL/PaddleOCR-VL-1.8.html |
| 安装与依赖组 | 安装 | https://www.paddleocr.ai/main/version3.x/installation.html |
| 完整部署/硬件/模型下载 | PaddleOCR-VL 使用教程 | https://www.paddleocr.ai/main/version3.x/pipeline_usage/PaddleOCR-VL.html |
| vLLM 服务部署细节 | 同上“通过 vLLM 加速 VLM 推理”章节 | 见上 |
| 模型权重（Hugging Face） | PaddleOCR-VL-1.8 模型卡 | https://huggingface.co/PaddlePaddle/PaddleOCR-VL-1.8 |
| 飞桨框架安装（CPU/GPU 源） | 飞桨框架安装 | https://www.paddleocr.ai/main/version3.x/paddlepaddle_installation.html |
| 推理引擎配置 | 推理引擎与配置说明 | https://www.paddleocr.ai/main/version3.x/inference_deployment/local_inference/inference_engine.html |
| 官方源码（可核对命令原文） | PaddleOCR GitHub | https://github.com/PaddlePaddle/PaddleOCR |
| HPS 服务化部署 | deploy/paddleocr_vl_docker/hps/README.md | https://github.com/PaddlePaddle/PaddleOCR/blob/main/deploy/paddleocr_vl_docker/hps/README.md |

说明：官方文档 `main/` 路径是“最新版”文档，内容会随官方发布变化。本次快照采集于 **2026-12-07**，对应 PaddleOCR 3.8 系列。若官方发布了新次版本，以链接中的当前页面为准，再回填本文件。

## 二、版本锁定快照（采集于 2026-12-07）

| 组件 | 本快照取值 |
| --- | --- |
| PaddleOCR 默认版本 | 3.8.0 |
| 默认文档解析产线 | PaddleOCR-VL-1.8 |
| 版面分析模型 | PP-DocLayoutV4 |
| 识别模型 | PaddleOCR-VL-1.8-0.9B（0.9B VLM） |
| `pipeline_version` | `"v1.8"`（可选 `"v1"` / `"v1.5"` / `"v1.6"`） |
| Python 验证范围 | 3.9 – 3.13 |
| PaddlePaddle 最低版本 | 3.2.1 |
| CPU 轮子 | `paddlepaddle==3.2.1` |
| GPU 轮子（CUDA 12.6 源） | `paddlepaddle-gpu==3.2.1` |
| PaddleOCR 安装约束 | 官方 VL 教程写 `"paddleocr[doc-parser]>=3.9.0,<4.0.0"`，但 PyPI 实际最新只有 3.8.0（2026-12-07 实测），无 3.9.0；实际使用 `"paddleocr[doc-parser]>=3.8.0,<4.0.0"` |
| Docker 最低版本 | 19.03 |
| NVIDIA 驱动要求 | 支持 CUDA 12.6 及以上 |
| vLLM 版本 | 0.19.0 |
| vLLM 服务示例端口 | 8118 |
| Transformers 独立环境示例 | `transformers[torch,vision]==5.25.0`，Python >= 3.11 |
| 多页后处理模型包 | `PaddleOCR-VL-1.8-doc-postprocess-models.tar.gz`，环境变量 `PADDLEX_DOC_POSTPROCESS_MODELS` |

关键约束（升级时也要核对是否仍成立）：
- CPU 与 GPU 版 PaddlePaddle 不允许同时安装。
- vLLM / SGLang / FastDeploy 不能原生运行在 Windows，必须走 WSL 内的 Docker。
- PaddleOCR-VL 完整能力 = 版面分析 + VLM 识别，不能只单独用 VLM。
- 官方未给出最低显存数值；仅说明在 32 GB V100（CC 7.0）上完成单卡验证。

## 三、官方镜像标签（3.8）

镜像仓库：`ccr-2vdh3abv-pub.cnc.bj.baidubce.com`

| 组件 | 仓库 | 在线标签 | 离线标签 |
| --- | --- | --- | --- |
| 通用 NVIDIA 产线 | `paddlepaddle/paddleocr-vl` | `paddleocr3.8-nvidia-gpu` | `paddleocr3.8-nvidia-gpu-offline` |
| SM120 产线（CC 12.0） | `paddlepaddle/paddleocr-vl` | `paddleocr3.8-nvidia-gpu-sm120` | `paddleocr3.8-nvidia-gpu-sm120-offline` |
| 共享 vLLM 0.19.0 服务 | `paddlepaddle/paddleocr-genai-vllm-server` | `paddleocr3.8-nvidia-gpu-vllm0.19.0` | `paddleocr3.8-nvidia-gpu-vllm0.19.0-offline` |
| PaddleX 独立 vLLM 服务 | `paddlepaddle/paddlex-genai-vllm-server` | `paddlex3.8-vllm0.19.0` | — |
| HPS（CPU） | `paddlex/hps` | `paddlex3.8-cpu` | — |
| HPS（GPU） | `paddlex/hps` | `paddlex3.8-gpu` | — |

## 四、升级对照表（每次升级按此顺序核对）

| 步骤 | 核对什么 | 在哪核对 | 受影响的 skill 文件 |
| --- | --- | --- | --- |
| 1 | 默认产线版本是否仍是 VL-1.8，`pipeline_version` 取值是否变化 | VL-1.8 简介页 | SKILL.md Step 4/5、本文件第二节 |
| 2 | Python 支持范围、PaddlePaddle 最低版本 | 安装页 + VL 教程 | SKILL.md Step 4 |
| 3 | `paddleocr[...]` 包名与版本约束 | 安装页 | SKILL.md Step 4 |
| 4 | CPU/GPU 轮子版本号与软件源地址 | 飞桨安装页 | SKILL.md Step 4A/4B |
| 5 | Docker 镜像标签、vLLM 版本 | VL-1.8 简介页“3.8 部署镜像” | SKILL.md Step 4C、本文件第三节 |
| 6 | 多页后处理包 URL 与环境变量名 | VL-1.8 简介页 | `paddleocr_vl_1_8_commands.md` |
| 7 | 硬件要求（CC / CUDA 版本）是否变化 | VL 教程“硬件要求” | SKILL.md Step 1 判定条件 |
| 8 | 命令参数名是否变化（`use_layout_deform`、`vl_rec_backend` 等） | VL 教程 CLI/API 章节 | `paddleocr_vl_1_8_commands.md` |
| 9 | 重新采集机器配置 | 本 skill 的 `collect_machine_info.py` | 新增 machine_info 报告 |
| 10 | 端到端实跑验证 | `verify_deploy.sh` | 确认输出非空才算通过 |

## 五、升级操作要点

1. 打开第一节的官方页面，逐条对比第二节快照，把变化写进本文件并更新采集日期。
2. 只在本文件改版本号；SKILL.md 里引用“见 references/official_docs_and_upgrade.md”的表述保持不变。
3. 若命令参数有变，同步更新 `paddleocr_vl_1_8_commands.md` 的原文摘录。
4. 核对版本前，先用 `python -m pip index versions paddleocr` 查 PyPI 实际可用版本——官方文档的安装约束可能超前于实际发布（如 3.9.0 的坑），不要盲信文档版本号。
4. 升级后必须重新跑一次 `collect_machine_info.py` 和 `verify_deploy.sh`，保留新旧两份报告做对比。
