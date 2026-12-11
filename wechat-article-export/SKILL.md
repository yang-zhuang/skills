---
name: wechat-article-export
description: 抓取微信公众号文章并导出 Markdown / HTML 多版本，Markdown 中的纯公式图片自动转成 LaTeX，普通图片保持原样；还能按 system_prompt.md 判断文章是否讲解论文，按文章分组下载对应 PDF。This skill should be used when 用户要爬取公众号文章、批量保存文章、导出 Markdown 或 HTML、把公式图片转成 LaTeX、识别论文讲解并下载论文 PDF。触发词：微信文章爬取、公众号导出、文章转 Markdown、公式转 LaTeX、论文讲解识别、下载论文 PDF。
---

# 何时用本 skill

用户给了一个或多个 `mp.weixin.qq.com/s/...` 链接，希望保存成本地文件，并且：

- 要 Markdown、HTML 里的一种或多种版本；
- Markdown 里的数学公式不能是图片，要能编辑、能复制的 LaTeX；
- 普通插图不需要转成文字，保持图片即可；
- 想识别哪些文章在讲论文，并把对应 PDF 按文章分组下载到本地。

# 文件结构

```
scripts/
  crawl.py           主脚本：抓取 + 解析 + 导出 + 写 index.json
  svg_to_latex.py    MathJax SVG → LaTeX 转换器，也可单独跑
  download_papers.py 按清单分组下载论文 PDF（分段并发 + 断点续传）
  run.sh             CLI 用法备忘
system_prompt.md     专用提示词：论文讲解识别、证据规则、正反例、输出协议
urls.txt             示例链接清单，换成目标文章即可
references/
  formula-rebuild.md  公式反推规则、覆盖率与限制
README.md            面向使用者的完整说明
```

# 快速开始

在本包目录下执行：

```bash
bash scripts/run.sh                       # 按 urls.txt 抓取，同时导出 md + html
bash scripts/run.sh --formats md,html     # 显式同时导出两种（等于默认值）
bash scripts/run.sh --formats md          # 只要 Markdown，公式自动转 LaTeX
bash scripts/run.sh --formats html        # 只要网页版，公式保留 SVG 原样
bash scripts/run.sh --formula svg         # Markdown 里保留公式 SVG 图片，不转 LaTeX
bash scripts/run.sh <文章链接>             # 只抓指定文章，已抓过则跳过
bash scripts/run.sh --refresh             # 已抓过的也重抓并覆盖；默认跳过，PDF 保留
```

本机 `python` 若是 Windows 商店占位程序，用 `PYTHON=<你的 Python 路径> bash scripts/run.sh`。

# 做得对的关键点

1. **只转纯公式图，不碰普通图片**：公式来自页面里的 MathJax SVG（保存为 `formula_*.svg`），
   Markdown 里换成 `$...$` 或 `$$...$$`；`img_*.png/jpg` 这类插图保持本地图片链接。
2. **LaTeX 由结构重建，不是 OCR**：读 SVG 的 `data-mml-node`（`msub`/`mfrac`/`msqrt` 等）
   和 `data-c`（Unicode 码点）递归生成。实测 951 个公式中 948 个成功，
   失败的 3 个是纯文字 SVG，保留原图并在 `index.json` 记数。
3. **HTML 保留视觉原样**：网页版不把公式换成 LaTeX，继续用内联 SVG，排版接近公众号原文。
4. **两个必须修的微信坑**：SVG 属性 `viewBox` 被 HTML 解析器小写后会看不见公式；
   正文根节点自带 `visibility:hidden; opacity:0`，本地页必须剥掉才能看见正文。脚本已处理。

# 输出

```
output/
  index.json                              全局索引：每篇的 dir、文件、公式数等
  格技/
    2026-06/
      2026-06-12_NeurIPS-2023-DPO/
        article.md                        公式已转 LaTeX
        article.html                      公式保留 SVG
        images/
          img_001.png                     普通插图
          formula_001.svg                 公式 SVG
        papers/                           这篇文章的 PDF 都在这里
```

文章按 `公众号/发布时间的年月/日期_标题` 归档，每篇文章自包含；Markdown 和 HTML 用同目录 `images/` 里的相对路径。`index.json` 的 `articles[].dir` 是文章目录相对 `output/` 的路径。

# 去重

默认按原文链接去重：去掉查询参数后作为键，已抓过的文章直接跳过，不联网、不覆盖文件，PDF 也保留。同一批链接里重复出现的只抓一次。`--refresh` 才重新抓取并覆盖 Markdown/HTML 和生成的图片；`papers/` 目录始终不动。

`index.json` 是全局目录，不是单次运行结果；`last_run` 记录本次抓了几篇、跳了几篇。旧版 `articles/` 平铺目录的索引项会被视为失效，保证迁移后能重建到新结构。

# 论文讲解识别与 PDF 下载

抓取完成后，把 `system_prompt.md` 的「提示词正文」整段当作系统提示使用。它会逐篇判断 `none` / `single` / `multiple`，只收录被讲解的论文（背景论文不算），并产出 `output/paper_manifest.json`。提示词里包含角色、任务目标、执行步骤、判断规则、正反例和边界情况，不要只凭标题里有没有论文名就下判断。

清单写好后再下载：

```bash
python scripts/download_papers.py --manifest output/paper_manifest.json --output output
python scripts/download_papers.py --manifest output/paper_manifest.json --dry-run   # 只看计划
python scripts/download_papers.py --manifest output/paper_manifest.json --force    # 覆盖已存在文件
```

`kind = none` 的文章不下载；`single` 下一篇 PDF；`multiple` 下多篇 PDF，全部放进该文章的 `papers/` 文件夹。清单里的 `article` 字段要用 `index.json` 的 `dir` 值。下载脚本会验证 `%PDF` 文件头和大小，用 Range 分段并发，中途断了重跑同一条命令可续传。结果写在 `output/papers_index.json`。

```
output/
  paper_manifest.json   提示词产出的判断清单
  papers_index.json     每个 PDF 的下载状态
  格技/
    2026-06/
      2026-06-12_NeurIPS-2023-DPO/
        papers/
          01_Direct-Preference-Optimization-....pdf
```

# 边界

- 只处理公开可访问文章；登录墙、验证页、已删除文章会记为失败，不中断批次。
- 位图形式的公式（真正的 PNG/JPG）不转 LaTeX，按普通图片处理。
- 复杂重音、`mtable` 等结构会给出近似 LaTeX；转换失败时保留 SVG 链接，不会丢内容。
- 视频、音频、小程序卡片只保留可提取的文字和链接。
