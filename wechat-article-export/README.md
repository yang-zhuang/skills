# 微信公众号文章导出 skill

给一批公众号文章链接，一次导出 Markdown 和 HTML 两个版本。Markdown 里的纯数学公式会转成 LaTeX，可以直接编辑、复制、重新渲染；普通图片保持图片，不瞎转。

## 准备

需要 Python 3，依赖 `requests` 和 `beautifulsoup4`：

```bash
pip install requests beautifulsoup4 -i https://mirrors.aliyun.com/pypi/simple/
```

## 怎么用

在本包目录下执行。先把 `urls.txt` 换成你要的文章，或者直接把链接写在命令里。

```bash
bash scripts/run.sh                        # 默认：md + html 都导出，公式转 LaTeX
bash scripts/run.sh --formats md,html      # 显式同时导出两种，等于默认值
bash scripts/run.sh --formats md           # 只要 Markdown
bash scripts/run.sh --formats html         # 只要网页版 HTML
bash scripts/run.sh --formula svg          # Markdown 里保留公式 SVG，不转 LaTeX
bash scripts/run.sh https://mp.weixin.qq.com/s/xxxx   # 只抓这一篇，已抓过则跳过
bash scripts/run.sh --refresh                        # 已抓过的也重抓覆盖，平时不需要
```

**同样的链接不会重复抓**。脚本按原文链接去重（忽略查询参数），在 `index.json` 里找得到就跳过，不联网、不覆盖文件，`papers/` 里的 PDF 也保留。`index.json` 是累积的全局目录，`last_run` 记录本次抓了几篇、跳了几篇。旧版平铺 `articles/` 目录的索引项会被视为失效，保证重建到新结构。

`--no-images` 跳过图片下载，`--output` 换输出目录，`--delay` 调抓取间隔，`--retries` 调重试次数。

如果 `python` 命令没反应（Windows 商店占位程序），指定解释器：

```bash
PYTHON=<你的 Python 可执行文件路径> bash scripts/run.sh
```

## 导出结果

```text
output/
├── index.json
└── 格技/
    └── 2026-06/
        └── 2026-06-12_示例标题/
            ├── article.md       # 公式是 $...$ / $$...$$
            ├── article.html     # 公式是内联 SVG，排版接近原文
            ├── images/
            │   ├── img_001.png      # 普通插图
            │   └── formula_001.svg  # 公式图（转换失败时 Markdown 会引用它）
            └── papers/              # 这篇文章对应的 PDF
```

目录结构是 `公众号 / 发布时间的年月 / 日期_标题`，每篇文章自包含，整个文件夹拷走就能看。`index.json` 里每篇都有 `dir`（文章目录）、`file`、`html_file`、`latex_converted` 和 `latex_failed`，方便事后核对。

## 识别论文讲解并下载 PDF

抓取完之后，用 `system_prompt.md` 作为系统提示，让 agent 逐篇判断文章是不是在讲论文，生成下载清单。这份提示词是独立的，里面写清了角色、任务目标、执行步骤、怎么判断、正反例和边界情况，不用另写规则。

判断分三种：

- `none`：教程、工具介绍、新闻等，不是论文讲解，不下载。
- `single`：全文讲一篇论文，下载一篇 PDF。
- `multiple`：全文系统讲多篇论文，下载多篇 PDF。

只收录**被讲解**的论文。作为背景、前作、对比对象顺带提到的一篇不算；文末参考文献列了一堆也不算 `multiple`。文章没给链接时按标题查权威来源，查不到就留空，不编 URL。

两种常见情况提示词里都写了：

- **论文标题只在截图里**：Markdown 文字里搜不到论文名，提示词要求去看 `<文章目录>/images/` 里的图片，读出标题后再检索 PDF，并把截图文件名写进 `evidence`。
- **PDF 不在 arXiv**：ACL Anthology、OpenReview、CVF、NeurIPS 论文集、GitHub 仓库里的 PDF 都可以，提示词给了摘要页/GitHub blob 页转 PDF 直链的写法。

清单写成 `output/paper_manifest.json` 后执行：

```bash
python scripts/download_papers.py --manifest output/paper_manifest.json --output output
python scripts/download_papers.py --manifest output/paper_manifest.json --dry-run
python scripts/download_papers.py --manifest output/paper_manifest.json --force
```

清单里每篇的 `article` 字段填 `index.json` 中该篇的 `dir`。PDF 放进该文章目录下的 `papers/`，同一文章的多篇 PDF 仍在一起：

```text
output/
├── paper_manifest.json    # agent 按提示词生成的判断清单
├── papers_index.json      # 每个 PDF 的状态、字节数、失败原因
└── 格技/
    └── 2026-06/
        ├── 2026-06-12_NeurIPS-2023-DPO/
        │   └── papers/
        │       └── 01_Direct-Preference-Optimization-....pdf
        └── 2026-06-15_Classifier-Guided-Diffusion/
            └── papers/
                └── 01_Diffusion-Models-Beat-GANs-....pdf
```

PDF 下载用 HTTP Range 分段并发，网络慢或中途被限时也不会整篇重下：已经完成的段记在同目录的 `.chunks.json` 里，重跑同一条命令就接着下。脚本只接受以 `%PDF-` 开头且大于 8 KB 的文件，避免把 HTML 错误页当成 PDF。下载结果逐条写在 `papers_index.json`，`unresolved` 表示没找到权威链接。

## 公式是怎么转的

微信页面里的公式是 MathJax SVG，没有保留 LaTeX 原文，但 SVG 里带着 MathML 结构（`msub`、`mfrac`、`msqrt` 等）和字符码点（`data-c`）。`svg_to_latex.py` 按这些结构递归重建 LaTeX，不是图片识别。实测 951 个公式里 948 个成功；剩下 3 个是中文文字 SVG，会保留原图。

也可以单独转换一个公式：

```bash
python scripts/svg_to_latex.py 某篇文章/images/formula_001.svg
python scripts/svg_to_latex.py --dir output --show 5 -o latex.json
```

## 公式更稳的做法：从 html 重建 md

`svg_to_latex.py` 是按字形路径反推的，遇到根号、上下标会出错——`\sqrt{}` 会变成 `√`，指数会被写成下标。页面里其实留着**作者原始 LaTeX**：每个公式容器都有 `data-formula` 属性（`<span data-formula="b^2 = \beta_t \implies b = \sqrt{\beta_t}">`）。

`html2md.py` 直接按 DOM 重建整篇正文，公式从 `data-formula` 取，不经过字形反推：

```bash
python scripts/html2md.py output/格技/2026-06/2026-06-12_xxx/     # 单篇
python scripts/html2md.py --root output                            # 全量
# 产出 article.restored.md，与 article.md 并存，不覆盖
```

实测 7 篇论文文章：中文正文与 `article.md` 逐字一致（字符多重集差 0），公式全部为真 LaTeX，`√` 残留 0 处。公式块/行内公式按"整段只有一个公式即块级"判定，因为微信把几乎全部公式都渲染成行内 `<span>`。

**读哪份**：要复制公式、要再加工，读 `article.restored.md`；只要纯文字，两份都行。

## 已知限制

- 位图公式（PNG/JPG）不转 LaTeX，按普通图片保留。
- 复杂重音、超大表格等结构只保证近似正确；失败时保留 SVG，内容不丢。
- 视频、音频、小程序卡片只保留文字和链接。
- 只抓公开文章；需要登录或触发验证的文章会在 `index.json` 里记为失败。
