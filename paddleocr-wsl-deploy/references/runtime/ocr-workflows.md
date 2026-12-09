# OCR 使用手册（输入类型、输出结构、版面映射）

> 两个 driver 的用法、能处理什么、输出长什么样、怎么调质量。

---

## 1. 两个 driver 怎么选

```bash
# 路线 A（推荐）：官方 pipeline + vLLM，快、全功能
python scripts/ocr/ocr_vllm.py --input <PDF/图片/URL> --out <目录>

# 路线 B：本地 driver，不依赖 vLLM 服务
python scripts/ocr/ocr_document_gpu.py --input <PDF/图片/URL> --out <目录>
```

| 能力 | A（ocr_vllm.py） | B（ocr_document_gpu.py） |
|---|---|---|
| 单页图片 | ✅ | ✅ |
| 多页 PDF | ✅ 一次调用全处理 | ✅ 逐页循环 |
| 扫描版 PDF | ✅（渲染后当图片） | ✅ |
| 网络图片 URL | ✅ | ✅ |
| 跨页表格合并 | ✅ 官方 `restructure_pages` | ✅ `merge_tables_across_pages` |
| 标题层级重排 | ✅ | ✅ |
| 真实图片导出 | ✅ `imgs/*.jpg` | ❌ 仅 `<!-- image @ [...] -->` |
| 指定页范围 | ✅ `--pages` | ✅ `--pages` |
| 分页单独输出 | ✅ `--separate-pages` | ✅ `--separate-pages` |
| 拍照倾斜矫正 | ✅ `--use-layout-deform` | ✅ `--use-layout-deform` |
| 速度（单页） | **9.6s** | 82.8s |

---

## 2. 支持的输入

| 类型 | 写法 | 说明 |
|---|---|---|
| 本地图片 | `--input page.png` | jpg/png/bmp/webp |
| 本地 PDF | `--input scan.pdf` | 用 `pypdfium2` 渲染，单页上限由 `--max-render-pixels` 控制 |
| URL | `--input https://.../a.png` | 直链下载后处理 |
| 扫描件 | 同 PDF/图片 | 图片型 PDF 渲染后按图片处理，无需特殊参数 |

**PDF 渲染分辨率**：
```bash
--max-render-pixels 2000000    # 默认 200 万像素/页，A4@150dpi 约 1240×1754
```
调大 → 小字更清晰但更慢；调小 → 快但可能丢细节。

---

## 3. 常用参数

### A：`ocr_vllm.py`

| 参数 | 默认 | 说明 |
|---|---|---|
| `--server` | `http://127.0.0.1:8118/v1` | vLLM 服务地址 |
| `--pages` | 全部 | `1-5,8`（1-based） |
| `--concurrency` | 4 | 客户端并发数，vLLM 批处理时调大可提速 |
| `--separate-pages` | 关 | 每页单独输出文件名 |
| `--use-layout-deform` | 关 | 拍照倾斜页面矫正 |
| `--no-merge-tables` | 关（即合并） | 关闭跨页表格合并 |
| `--no-relevel-titles` | 关（即重排） | 关闭标题层级重排 |
| `--max-render-pixels` | 2000000 | PDF 渲染像素上限 |

### B：`ocr_document_gpu.py`

| 参数 | 默认 | 说明 |
|---|---|---|
| `--pages` | 全部 | 同上 |
| `--threshold` | 0.3 | 版面检测置信度阈值，调低→框更多 |
| `--max-pixels` | 1000000 | 单块送 VLM 的像素上限 |
| `--max-new-tokens` | 1024 | 单块生成上限，表格块建议 2048+ |
| `--use-chart` | 关 | 启用图表识别（`Chart Recognition:`） |
| `--use-seal` | 关 | 启用印章识别（`Seal Recognition:`） |
| `--use-layout-deform` | 关 | 形变矫正 |
| `--max-render-pixels` | 2000000 | 同上 |

---

## 4. 输出结构

### A：`ocr_vllm.py`

```
<out>/
└── <文档名>/
    ├── <文档名>.md               ← 合并后的 Markdown
    └── imgs/
        └── img_in_image_box_775_200_1503_687.jpg   ← 真实图片，含坐标
```

使用 `--separate-pages` 时：
```
<out>/
├── <文档名>_p1/
│   ├── <文档名>_p1.md
│   └── imgs/
└── <文档名>_p2/...
```

### B：`ocr_document_gpu.py`

```
<out>/
└── <文档名>.md                   ← 图片是占位注释
```

Markdown 里的图片占位形式：
```markdown
<!-- image @ [775, 200, 1503, 687] -->
```

---

## 5. 版面类别 → VLM prompt 映射

这是 PaddleOCR-VL 的核心机制（源码 `pipeline.py:400-465`）：

| 版式标签 | 送 VLM 的 prompt | 说明 |
|---|---|---|
| `table` | `Table Recognition:` | 输出 OTSL 结构 token，再经 `convert_otsl_to_html` 转 HTML |
| `formula` / `inline_formula` / `display_formula` | `Formula Recognition:` | 保留 LaTeX，输出时包 `$$ ... $$` |
| `chart` | `Chart Recognition:` | **需 `--use-chart`** 开启 |
| `seal` | `Seal Recognition:` | **需 `--use-seal`** 开启 |
| `text` / `doc_title` / `paragraph_title` / 其他 | `OCR:` | 纯文本识别 |

**不送 VLM 的标签**（当图片处理）：
`image`、`figure`、`seal`（未开 `--use-seal` 时）

**不输出到 Markdown 的标签**（`.env` 之外硬编码在脚本，来源 `PaddleOCR-VL-1.8.yaml` 的 `markdown_ignore_labels`）：
`number`、`footnote`、`header`、`header_image`、`footer`、`footer_image`、`aside_text`

---

## 6. 标题层级怎么来的

`assign_levels_to_parsing_res`（`layout_parsing/title_level.py:276`）会写 `block.title_level`：

- `doc_title` → 固定 **level 0** → 输出 `# `
- `paragraph_title` → 按字号高度递推 → 输出 `## ` / `### `

**实测样例**：
```markdown
# 助力双方交往 搭建友谊桥梁          ← doc_title
## “学好中文,我们的未来不是梦”       ← paragraph_title
```

**如果标题层级不对**：多半是版面模型把 `paragraph_title` 误判成 `text`，
调低 `--threshold` 让框更多，或人工核对。

---

## 7. 质量调优

| 问题 | 调整 |
|---|---|
| 小字识别错 | 调大 `--max-render-pixels`（PDF）/ `--max-pixels`（单块） |
| 表格被截断 | 调大 `--max-new-tokens` 到 2048~4096 |
| 段落顺序错乱 | 检查 `--no-relevel-titles` 是否被误开；或版面检测把多栏判成单栏（调 `--threshold`） |
| 图片没导出（方案 B） | 方案 B 不支持，改用方案 A |
| 拍照/扫描倾斜 | 加 `--use-layout-deform` |
| 印章没识别 | 加 `--use-seal` |
| 图表没识别 | 加 `--use-chart` |
| 输出重复段落 | `truncate_repetitive_content` 已处理；仍重复则调大 `min_count`（脚本内） |

---

## 8. 性能参考（RTX 3050 6GB）

> 🖥 本机配置：RTX 3050 **6GB** / 驱动 595.79 / i5-14400F / WSL2 Ubuntu 26.04。
> **这些数字依赖具体硬件，换机器请重测**（见 [`../test-machine.md`](../test-machine.md)）。

### 对比必须同输入

**只有同一张图、同样参数下的耗时才能对比。** 下面三项均使用：
官方 demo 图（1524×1368）、`max_new_tokens=512`、`threshold=0.3`、**同为 31 个版面块、输出 2696 字符**。

| 方式 | 预测耗时 | 块数 | 输出字符 | 结论 |
|---|---|---|---|---|
| **CPU**（官方 pipeline） | **594.3s**（9分54秒） | 31 | 2696 | 能跑，但慢了 **62 倍** |
| **GPU 本地 VLM**（官方 pipeline） | **卡死，无法完成** | — | — | 本机 bug，见 troubleshooting/03 |
| **GPU + vLLM**（官方 pipeline） | **9.6s** | 31 | 2696 | 推荐 |
| GPU 本地（自写 driver，非 pipeline） | 82.8s | 31 | 7490字节 | 可用的兜底方案 |

**三条硬结论**：

1. **CPU 能跑但没实用价值**：594 秒 ≈ 10 分钟/页，10 页文档要一个半小时。
2. **GPU 本地走官方 pipeline 会卡死**——不是慢，是永远不返回（详见 `troubleshooting/03-pipeline-stall.md`）。
3. **vLLM 比 CPU 快 62 倍**（594.3 / 9.6），且输出完全一致（2696 字符）。

> 早期我曾用 64×32 小图测 CPU 得 6.6 秒，那个数字**不能**与上表对比——输入完全不同。

### 分项耗时（GPU 路径）

| 场景 | 方案 A（vLLM） | 方案 B（自写 driver） |
|---|---|---|
| 模型构建 | 2.1s | 3.3s |
| 版面检测（31 框） | ~1.6s | ~1.6s |
| 单块 VLM | vLLM 批处理，均摊 ~0.3s | 2~5s |
| 单页总计 | **9.6s** | 82.8s |
| 2 页 PDF 总计 | **19.6s**（合并后 16.2s） | 163.9s |
| vLLM 服务启动 | ~3 分钟（含首次下 2GB） | — |

**10 页文档估算**：A 约 1.5~2 分钟，B 约 13~15 分钟，CPU 约 1.5 小时。

### 怎么自己测（任意机器）

```bash
# 同条件对比（固定同一张图与参数）
python scripts/diag/bench_compare.py --modes gpu,vllm --json /tmp/bench.json

# CPU（约 10 分钟，必须后台跑）
nohup python scripts/diag/bench_compare.py --modes cpu --json /tmp/bench_cpu.json \
  > /tmp/bench_cpu.log 2>&1 &
```

实测输出示例（CPU）：
```json
[{"mode":"cpu","build_s":30.8,"predict_s":594.3,"pages":1,"blocks":31,"markdown_chars":2696}]
```

**校验对比是否公平**：看 `blocks` 与 `markdown_chars` 是否一致。不一致说明输入或参数不同，数据不可比。

---

## 9. 已知限制

1. **方案 B 无真实图片导出** —— 只有坐标占位注释，需要图片请用方案 A。
2. **表格内嵌图片**（`tokenize_figure_of_table`）两个方案都未实现，表格里的插图会丢。
3. **跨页表格合并是启发式**（`merge_tables_across_pages`），官方还有神经网络版
   doc-postprocess 模型包（需额外下载），当前未启用。
4. **形变矫正**依赖 PP-DocLayoutV4 自带的 `warp_params`，极端弯曲（书页中缝）效果有限。
5. **vLLM 常驻占 5.8GB 显存**，与 Paddle 版面模型共存；4GB 卡需降 `VLLM_GPU_UTIL`。
