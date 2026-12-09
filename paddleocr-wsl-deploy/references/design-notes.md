# 方案演进史（为什么现在是这个样子）

> 目的：**防止后人把已经验证过的优化改回去。**
> 每条都记录「改成什么 / 为什么 / 改后实测」。想动这些设计前，先看这里的数字。

---

## 演进 1：本地 driver → 官方 pipeline + vLLM（性能 8 倍）

| | 旧方案 | 新方案 |
|---|---|---|
| 实现 | `ocr_document_gpu.py`（自己串官方组件） | `ocr_vllm.py`（官方 pipeline + vLLM 后端） |
| 单页耗时 | 82.8s | **9.6s** |
| 2 页 PDF | 163.9s | **19.6s**（合并后 16.2s） |
| 图片输出 | 只有 `<!-- image @ [...] -->` 占位注释 | **真实 `.jpg` 文件**（108KB） |
| 跨页合并 | `merge_tables_across_pages`（heuristic） | 官方 `restructure_pages` |
| 依赖 | 无（只需 paddleocr） | 需常驻 vLLM 服务（5.8GB 显存） |

**为什么改**：
本地 driver 之所以存在，是因为官方 `pipeline.predict()` 在本机卡死（见 `troubleshooting/03-pipeline-stall.md`）。
后来发现把 VLM 换成 HTTP 后端（`vl_rec_backend="vllm-server"`）就不卡了——Paddle 只跑版面检测，
VLM 交给 vLLM。于是官方 pipeline 的全部能力都回来了，而且因为 vLLM 做批处理，快了 8 倍。

**改后保留旧方案的唯一理由**：某些环境起不了 vLLM 服务（显存更小、或不想常驻进程）时，
`ocr_document_gpu.py` 是不依赖外部服务的兜底。

**不要把 `ocr_vllm.py` 删掉换成 `ocr_document_gpu.py`** —— 会慢 8 倍且丢图片。

---

## 演进 2：自写矩形裁剪 → 官方 `CropByBoxes`

| | 旧 | 新 |
|---|---|---|
| 实现 | `image[y1:y2, x1:x2]` 自己切 | `inner.crop_by_boxes(image, boxes, "rect", ...)` |
| 检测框 31 个 → 实际裁剪 | **丢框**（多边形框被当矩形处理） | **31 个全保留** |
| 形变矫正 | 不支持 | 支持（`page_homography` / `rot90_k`） |

**为什么改**：`PP-DocLayoutV4` 输出里带 `quad`（四点坐标）和 `polygon_points`，倾斜/弯曲页面上的
框不是轴对齐矩形。自写矩形裁剪会切歪甚至切空。官方 `CropByBoxes` 处理这些形状，还支持整页矫正。

**实测**：改前日志是 `layout 31 boxes` 然后部分块跳过；改后明确输出 `31 boxes, 31 cropped`。

---

## 演进 3：`save_to_markdown` 自动命名 → 自己写 md

| | 旧 | 新 |
|---|---|---|
| 文件命名 | 官方生成 `1796708579_3561.md`（时间戳） | `<文档名>.md`（可控） |
| 脚本能否找到 | ❌ 找不到，报 0 字节 | ✅ 直接可读 |

**为什么改**：`page.save_to_markdown(save_path=dir)` 会在目录里生成一个**带时间戳的名字**，
不是调用者指定的名字。第一次跑出来 `test2p.md` 是 0 字节，实际内容在
`1796708579_3561.md` 里。

**现在的做法**：
```python
page.save_to_markdown(save_path=path)          # 让它导出图片到 path/imgs/
md = page._to_markdown()["markdown_texts"]     # 自己取文本
open(os.path.join(path, f"{name}.md"), "w").write(md)   # 自己命名
# 顺手删掉它生成的时间戳 md，避免重复
```

**不要把这段改回直接读 `save_to_markdown` 的输出** —— 文件名不可控。

---

## 演进 4：不改 paddlex 源码，只绕开编排层

**考虑过的方案**：直接改 `paddlex/inference/pipelines/paddleocr_vl/pipeline.py` 里的
线程编排，让它在主线程顺序执行。

**为什么放弃**：
1. 改的是 site-packages 里的第三方代码，`pip install -U` 一升级就没了
2. 卡死机制没完全定位（见 03 第 5.3 节），改逻辑是盲改
3. 换成 vLLM 后端后问题自然消失，不需要改源码

**现在的原则**：**遇到框架问题，优先换配置/换后端，而不是 patch 第三方源码。**
唯一例外是有明确上游 issue 和补丁时。

---

## 演进 5：版本号集中到 `config/versions.env`

| | 旧 | 新 |
|---|---|---|
| 硬编码版本点 | **38 处**（10 个脚本 + SKILL.md + 2 个 references） | **1 处** |
| 升级改动量 | 38 处，必漏 | 改 1 个文件 + 跑 2 条验证 |

**为什么改**：用户明确提出"后续 PaddleOCR 可能继续升级（包、模型），skill 仍要能适配"。
38 处硬编码在升到 v2.0 时必然漏改，导致部分脚本用旧版本、部分用新版本。

**实测分布**（改造前）：

```
scripts/    15 处  pipeline_version="v1.8" ×5、paddlepaddle-gpu==3.2.1、
                   cu126 ×2、paddleocr>=3.8.0,<4.0.0 ×2、
                   PaddleOCR-VL-1.8-0.9B、--pipeline_version v1.8
SKILL.md    11 处
references  12 处
```

**现在的规则**：任何脚本里出现具体版本号都算 bug，必须从 `config/versions.env` 读。

---

## 演进 6：私有 API 加 `hasattr` 保护

**问题**：`restructure_pages`、`crop_by_boxes`、`PaddleOCRVLBlock` 都是 paddlex 的**私有 API**
（下划线开头或未在文档公开），升级随时可能改名/改签名。

**做法**：
```python
if hasattr(pipeline.paddlex_pipeline, "restructure_pages"):
    ...
else:
    print("[warn] PaddleOCR 升级后 restructure_pages 已变更，跨页合并跳过；"
          "请检查 paddlex/inference/pipelines/paddleocr_vl/pipeline.py")
    # 降级：逐页输出
```

**原则**：私有 API 失败时必须给出**可定位的提示**（文件路径 + 函数名），
而不是让 traceback 糊住用户。

---

## 演进 7：诊断脚本从 23 个精简到 5 个

**过程**：排查卡死时写了一批一次性探针（`probe_forward.py`、`replicate_switch.py`、
`trace_generate_args.py`、`hang_repro.py` 等 23 个），问题定位后全部删除。

**保留的 5 个**（都有复用价值）：

| 脚本 | 作用 |
|---|---|
| `scripts/diag/diag_gpu.py` | 设备选择 + 570 参数实际放置 |
| `scripts/diag/diag_dtype.py` | 权重 dtype 分布 + 显存实际占用 |
| `scripts/diag/diag_vram.py` | 物理显存 vs 分配器预留池 |
| `scripts/diag/micro_bench.py` | 算子级基准（区分"卡不行"与"框架不行"） |
| `scripts/diag/check_env.py` | 版本自检（升级后用） |

**原则**：一次性探针用完就删；能回答"下次还会问的问题"的才留。

---

## 演进 8：PowerShell 脚本从中文改为纯英文

| | 旧 | 新 |
|---|---|---|
| 提示语言 | 中文 | 英文 |
| 在 PowerShell 5.1 上 | **解析失败**（`字符串缺少终止符`） | 正常 |
| 非 ASCII 字节 | 有 | **0** |

**为什么改**：`lan_forward.ps1` 第一版写中文提示，保存为 UTF-8 无 BOM。
Windows PowerShell 5.1 按 ANSI/GBK 读 `.ps1`，中文被错误解码后字节序列里出现
类似引号的字节，把字符串提前闭合，导致第 20 行和第 69 行同时报语法错。

**规则**：给 PowerShell 5.1 的脚本，提示信息一律英文；必须用中文则加 UTF-8 BOM。
详见 `troubleshooting/06-powershell-encoding.md`。

---

## 演进 9：API 客户端从"文档片段"改为"可直接跑的脚本"

| | 旧 | 新 |
|---|---|---|
| 形式 | `lan-service.md` 里的 Python 代码块 | `scripts/serve/api_client.py` |
| 用户要做的 | 复制、改路径、调通 import | `pip install requests` 后直接跑 |
| 覆盖 | 只有上传+轮询 | 健康检查 → 上传 → 轮询 → 下载 → 解压 → 预览 |

**为什么改**：用户指出"API 别人怎么使用写了吗？怎么端到端？"——
文档里的片段对非开发者不够，容易卡在环境或路径上。

**实测**（同一份 test2p.pdf）：`16.0s` 完成，解压得 1 个 md（5394 字符）+ 1 张图（99400 字节）。

---

## 演进 10：耗时对比从"不同输入"改为"严格同输入"

| | 旧（错误） | 新（正确） |
|---|---|---|
| CPU 输入 | 64×32 极小图 + 4 token | 官方 demo 1524×1368 |
| GPU 输入 | 官方 demo 1524×1368 | 官方 demo 1524×1368 |
| 可比性 | **完全不可比** | 同图、同参数、同 31 块、同 2696 字符输出 |
| CPU 结果 | 6.6s（误导） | **594.3s** |

**为什么改**：用户直接指出"输入为什么不能一模一样？不一样，对比有什么意义呢？"——
这是对的，把不同输入的两个数字放一张表，会让人误判 CPU 可用。

**现在的自校验方法**：对比结果里同时记录 `blocks` 和 `markdown_chars`，
两个值不一致就说明输入或参数不同，数据不可用。见 `scripts/diag/bench_compare.py`。

**同条件结论**：CPU 594.3s / GPU 本地卡死 / GPU+vLLM 9.6s → **vLLM 比 CPU 快 62 倍**。

---

## 演进 11：客户端并发从 4 提到 16（多页文档快 48%）

| | 旧 | 新 |
|---|---|---|
| `VLLM_CLIENT_CONCURRENCY` | 4（硬编码在脚本里） | **16**（配置驱动） |
| 8 页 PDF（248 块） | 61.3s | **28.5~31.9s** |
| 代码位置 | `ocr_vllm.py` / `ocr_server.py` 各自写死 | 统一读 `config/versions.env` |

**为什么改**：用户问"图片之间用了并发吗"，查代码发现渲染是串行、块级 VLM 是并发，
但客户端并发上限只给了 4，导致 vLLM 的批根本凑不满（GPU 平均利用率仅 53%）。

**实测扫描**（8 页 PDF）：
```
并发  4 → 61.3s   基准
     8 → 41.4s   −32%
    12 → 35.0s   −43%
    16 → 31.9s   −48%   ← 选它作默认（性价比拐点）
    24 → 29.1s   −53%
    32 → 27.4s   −55%（边际收益已很小）
```

**同时否掉的方案**：把 `VLLM_MAX_BATCHED_TOKENS` 从 2048 调到 4096 —— **反而慢 16%**
（并发 16 时 31.9s → 37.0s）。原因是 OCR 是"块多但每块小"的负载，
等大 batch 凑满会让首块延迟变大。**这个反面结论同样重要，防止后人想当然调大。**

详见 `runtime/performance-tuning.md`。

---

## 演进 12：重启 vLLM 的 kill 命令收窄

**踩的坑**：为了改 vLLM 启动参数，用了一条匹配 `*vllm*serve*|*ocr_server.py*` 的 kill，
把 **OCR 服务（8200）一起杀了**。用户看到的表现是"网页打不开、像卡死"。

**正确做法**：
```bash
# 只杀 vLLM 主进程
ps -eo pid,args | grep 'vllm serve' | grep -v grep | awk '{print $1}' | xargs -r kill
```

**教训**：重启一个服务时，kill 条件要**尽可能窄**（精确匹配 `vllm serve`），
不要用宽泛的多模式匹配，否则会连带杀掉无关服务。

**遗留问题**：反复 kill vLLM 会在 `nvidia-smi` 里留下 `[Not Found]` 的僵尸 GPU context，
占住显存不释放。彻底清理需要 `wsl --shutdown`。
