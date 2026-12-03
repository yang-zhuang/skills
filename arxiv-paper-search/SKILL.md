---
name: arxiv-paper-search
description: arXiv 日常刷论文流水线 skill。按官方 API 搜词（关键词发现默认近 7 天、硬顶 3 个月），元数据初筛由全新 agent 只看题录，复筛由全新多模态 agent 看 PDF 正文中每一页的整页图、读页面上的正文内容判断是否水文并打分，最后只下载复筛通过的论文；全过程用 CSV 台账记录状态、评分、水文风险、标签与理由。包内自带官方 API 用法与官网网址、两版筛选提示词、本地多模态大模型代理。This skill should be used when 用户要日常刷 arXiv 论文、按关键词/标题搜索并两遍筛选、看论文正文页面图决定是否下载、给论文打标签排序或维护论文台账。触发词：arxiv、刷论文、论文检索、关键词搜论文、标题搜论文、初筛、复筛、看论文图片、水文、打标签、论文台账、多模态筛选。关键词：search_query、ti:、abs:、cat:、submittedDate、ANDNOT、CSV 台账、agent-metadata、agent-visual、agnes-3.0-flash。
agent_created: true
---

# arXiv 日常刷论文流水线

## 1. 目的先行

这是**日常工作**的小批量流水线，不是批量下载器：

1. **搜**：每天按词搜近 7 天论文（关键词发现默认强制 3 个月硬顶）；
2. **初筛**：全新 agent A 只看标题、摘要、作者，快速 keep/drop；
3. **预览取件**：把初筛通过的 PDF 下载到 `preview_pdfs/`，**目的只是渲染页面图给复筛看**；
4. **复筛**：全新多模态 agent B 看 PDF 正文每一页的整页图（前 8 页 + 后 3 页），读页面上的正文内容判断是否水文并打分，approve/drop；
5. **入库**：把复筛 approve 的论文放进最终目录 `pdfs/`。**入库优先从 `preview_pdfs/` 复制已有 PDF，只有预览取件缺失时才联网下载**——不重复向 arXiv 请求。
6. **报告**：从台账统计出事实清单（篇数、分数、分层、分数异常标记、逐篇标题/理由/完整摘要），请模型写成中文日报。**一个批次一份独立文档**，绝不合并；文件名 `reports/report_<时间戳>_<查询slug>.md`。**数字由代码算、文字由模型写**：模型只准引用事实清单、观点须可追溯到摘要/理由，API 失败时降级为直接落盘事实清单，本步不中断流程。批次 = 用户原始查询 + 搜索日期（台账"搜索日期"列），不同天、不同词的批次不会混在一起。报告结构和用语要求见 `references/agent-report.md`（平实中文，面向没参与流程的人）。

「预览取件」和「入库」是两个不同动作，都不要简称"下载"，以免混淆。

两遍筛选是**两个全新 agent、两份独立 system prompt**，看的东西完全不同：第一遍看元数据题录，第二遍看正文中每一页的整页图、读页面上的正文内容（不是论文里抠出来的插图）。

确定性动作一律 `python xxx.py 参数`；模型调用一律经本地代理；不手拼查询 URL，不连数据库。

**自带官方文档**：`references/arxiv-api.md` 顶部有 arXiv 官网网址；用法报错先读它，按网址回查。

## 2. 工作区与依赖

命令可在任意目录执行；产物默认写在**本包** `output/`（台账会提交，PDF/图片被忽略）：

```
<skill>/arxiv-paper-search/output/
├─ ledger.csv                  唯一状态源
├─ metadata_bundle.jsonl       搜索候选清单（初筛的输入，此时台账还没记录）
├─ preview_pdfs/<id>.pdf       初筛通过、待渲染正文页图的 PDF（终态论文会被自动清理）
├─ rendered/<id>/
│  ├─ contact_sheet.jpg        全部页缩略图拼图
│  ├─ page_01.jpg ...          渲染页图
│  └─ manifest.json
├─ pdfs/<类别>/<年份>/*.pdf     复筛通过的最终 PDF（保留）
└─ reports/report_*.md          每次跑完生成的中文筛选报告（保留）
```

pipeline 默认最后自动执行 `cleanup`：只删除 `completed` / `dropped` 论文的预览 PDF 和整页渲染图，避免中间产物越堆越多。台账、正式 PDF、搜索清单，以及 `new/shortlisted/previewed/approved/failed` 论文的中间文件都保留，不影响断点续传。需要人工回看页面图时显式加 `--skip-cleanup`。

**中间产物是可再生的缓存，删了不丢东西。** 渲染图能从正式 PDF 重新生成：`render_pages.py` 先找 `preview_pdfs/<id>.pdf`，找不到就回退到台账 `PDF文件` 字段指向的 `pdfs/<类别>/<年份>/*.pdf`，都没有才报 missing，**不会联网**（输出里标明 `from=preview` / `from=pdfs`）。回看已入库论文用 `--status completed`。

**在 AI agent 环境（如 WorkBuddy、Cursor 等）里跑 cleanup 会被权限层拦截。** 批量删除是可执行命令，agent 侧权限规则会在命令执行前弹确认；被拒时删除会中途停下，留下"删了一部分"的状态（台账和 `pdfs/` 不受影响，因为只删渲染目录）。这时由**人在自己的终端**执行即可，agent 无法也不会绕过：

```bash
# 只清渲染图（入库 PDF 已存在，删了随时可重渲）
rm -rf output/rendered/*

# 或用脚本按台账精确清理（失败中断后重跑即可，幂等）
python scripts/cleanup.py --preview-dir output/preview_pdfs --render-dir output/rendered --apply
```

依赖：`requests feedparser python-dateutil pymupdf Pillow`（本机已具备）。代理 `scripts/agnes/proxy.py` 零第三方依赖。下载 PDF 另需系统 `curl`（Windows 10+ 自带）。

### 下载后端（curl / requests / browser）

`download_pdfs.py` 支持三种下载方式，用 `--downloader` 或环境变量 `ARXIV_DOWNLOADER` 选（默认 `curl`）：

| 后端 | 命令 | 实测速度 | 说明 |
|---|---|---|---|
| **curl**（默认） | `--downloader curl` | 走代理 5+ MB/s | 最快。subprocess 调系统 curl，`-o` 直接写目标路径 |
| requests | `--downloader requests` | 0.03 MB/s | 兼容旧方式；`--connections N` 可开 HTTP 分段并发（实测约 0.14 MB/s） |
| browser | `--downloader browser` | 约 0.6 MB/s | 调用系统默认浏览器打开 PDF，从 Edge 缓存复制出来 |

**强烈建议走代理**：arXiv 直连国内约 0.01 MB/s，走本地代理（`--proxy http://127.0.0.1:7897`）curl 能到 5+ MB/s。实测一篇 7.7MB 论文走代理 1.5 秒下完，直连 20 秒只下 200KB。

注意：requests 即使设了同样的代理也只有 0.03 MB/s（requests 库 + 代理 CONNECT 隧道在本机的固有问题），所以默认用 curl，不要用 requests 下载大文件。

## 3. 状态机

```text
new ──初筛──> shortlisted ──下载预览+渲染──> previewed ──复筛──> approved ──> completed
  └────────────── drop（初筛）────────────────────┴── drop（复筛）
failed = 下载或渲染出错
```

台账是中文表头（Excel 直接可读），关键列：`arXiv编号 / PDF链接 / 论文标题 / 摘要 / 作者 / 学科类别 / 提交时间 / 处理状态`，**初筛评分 / 初筛标签 / 初筛理由**，**复筛评分 / 复筛标签 / 复筛理由 / 水文风险**，`PDF文件 / 错误原因 / 更新时间 / 来源查询`。两遍的分数与理由各自独立保存，互不覆盖。

## 4. 全流程命令

一条命令跑全程，最后自动清理终态论文的中间产物、并生成中文筛选报告：

```bash
python scripts/pipeline.py --keywords "agent,reasoning" --limit 20
```

只跑其中几步（顺序仍按流水线固定；只要不加 `--skip-cleanup`，末尾仍会清理）：

```bash
python scripts/pipeline.py --steps render,visual,download --limit 5
python scripts/pipeline.py --steps search --dry-run
python scripts/pipeline.py --keywords "agent,reasoning" --skip-cleanup   # 保留页面图供人工回看
```

`--steps` 可选：`search,metadata,preview,render,visual,download,cleanup,report`，默认全跑。失败即停；加 `--continue-on-error` 可继续。即使中途失败，清理也会对已经进入终态的论文执行；只有显式 `--skip-cleanup` 才跳过。报告只读台账，放在最后，不影响其他步骤。

**台账从进入初筛才记录，每步即时写，天然断点续传**：搜索只写候选清单、不碰台账；初筛读到某篇论文时才把它登记为 `new` 并立刻写成 `shortlisted/dropped`；预览写 `previewed`，渲染落盘图片后才写 `manifest.json`，复筛写 `approved/dropped`，下载写 `completed`。这样台账里只留真正进入筛选流程的论文，搜索翻页再多次也不会污染台账。中断后原样重跑同一条 pipeline：已筛过的论文因状态不是 `new` 会被自动跳过；渲染中断（无 manifest）的论文不会被复筛误读。

展开后等价于下面七步：

```bash
# 0. 启动多模态代理（只需一次）
python -u scripts/agnes/proxy.py --config scripts/agnes/keys.json --port 8765
curl -sS http://127.0.0.1:8765/_pool/health

# 1. 搜索（关键词发现：默认近 7 天 + 3 个月硬顶；只出候选清单，不写台账、不下载）
python scripts/search_arxiv.py --keywords "agent,reasoning" --max 30

# 2. 初筛（全新 agent，只看元数据；此时才把论文登记进台账；提示词 references/agent-metadata.md）
python scripts/screen_metadata.py --limit 30

# 3. 把初筛通过的 PDF 拉到预览区，再渲染正文页图（走代理，curl 最快）
python scripts/download_pdfs.py --stage preview --max 10 --proxy http://127.0.0.1:7897
python scripts/render_pages.py --limit 10

# 4. 复筛（全新多模态 agent，看正文整页图、读页面正文；提示词 references/agent-visual.md）
python scripts/screen_visual.py --limit 10

# 5. 只下载复筛通过的论文
python scripts/download_pdfs.py --stage approved --proxy http://127.0.0.1:7897

# 6. 清理终态论文的预览 PDF 和渲染页图（pipeline 默认自动执行）
python scripts/cleanup.py --apply

# 7. 生成中文筛选报告（只读台账；--no-llm 则只落盘事实清单）
python scripts/report.py
python scripts/report.py --batch RSI --no-llm

# 随时看状态
python scripts/ledger.py stats
```

## 5. 搜索范围：时间窗口与关键词

### 5.1 3 个月硬过滤的作用范围

只对**关键词发现搜索**生效：`--keywords` / `--title` / `--any-keywords` / `--authors` 且未显式给 `--date` 时，默认近 7 天 + 3 个月硬顶。

不套用的情况：显式 `--date`（查历史）、`--id-list`（已知论文），以及 `--max-age-months 0`（显式关闭）。

### 5.2 关键词怎么选（决定搜得全还是搜得准）

搜索条件之间都是"同时满足"的关系，**关键词越多，结果越少**。这一步选错，好论文在搜索阶段就被漏掉，后面两遍筛选再准也没用。

| 参数 | 实际含义 | 词越多 | 什么时候用 |
|---|---|---|---|
| `--keywords` | 每个词都要在标题或摘要里出现 | 越窄 | 找某个具体方法，1~2 个词就够 |
| `--any-keywords` | 出现任意一个词就算命中 | 越宽 | 放同义词、近义说法，日常发现优先用它 |
| `--exclude` | 命中这些词就排除 | 越窄 | 过滤 survey、review 一类 |

日期、学科类别、作者也和关键词是"同时满足"的关系；默认的近 7 天 + 3 个月硬顶同样会叠加收窄。所以"堆关键词 + 短窗口 + 限类别"很容易搜出 0 条。

多词短语会自动加引号：`--keywords "chain of thought"` 要求完整出现这个短语，比拆成三个词更准，但也更窄。

**对**：日常发现求全——核心词放 `--keywords`，同义词放 `--any-keywords`，再用 `--exclude` 去噪。

```bash
python scripts/search_arxiv.py --keywords "agent" --any-keywords "agentic,LLM agent" --exclude "survey,review" --max 30
```

**错**：把一堆同义词全塞进 `--keywords`——论文必须同时提到全部词，漏检严重。

```bash
python scripts/search_arxiv.py --keywords "agent,agentic,LLM agent,planning,tool use"
```

官方文档只列了 `AND` / `OR` / `ANDNOT` 三个运算符，没有"AND 会收窄"的原话；上面的规律来自官方手册给出的示例结果。完整语法和官网网址见 `references/arxiv-api.md`。

### 5.3 热词与新缩写要先展开，再搜 arXiv

用户说"搜 RSI"这类**最近才火起来的词**时，不要直接把缩写丢进 arXiv。这类词的特点是：媒体和公司已经在用，但学术界的正式叫法未必是缩写本身，甚至定义还有争议。直接搜缩写会混入别的领域的同形缩写。

主 agent 的思考顺序：

1. **先搞清它是什么**：问用户，或用网络搜索确认全称、所属领域、是不是新造词。网络搜索只用来弄懂术语，不能代替 arXiv 检索。
2. **展开成正式说法**：把全称、近义说法、上位概念列出来，放进 `--any-keywords`（OR）。
3. **先宽后窄**：第一遍用上位概念求全，看命中量和题录对不对；不对就换更精确的说法再搜一轮。每轮换词都记下 query 和结果数。
4. **把判断交给初筛**：热词往往伴随炒作，是不是真的相关、是不是水文，交给后面两遍筛选，不要在搜索阶段靠猜。

**例：RSI（2026 年 8 月起出圈的热词）**

网络搜索确认全称是 Recursive Self-Improvement（递归自我改进），且"AI 自主改代码"与强 RSI 不是一回事，学术界还有持续学习是否等于 RSI 的争议。实测命中量：

| 查询写法 | 命中 | 说明 |
|---|---|---|
| `all:RSI` | 480 | 缩写太泛，混进其他领域的 RSI |
| `all:"recursive self-improvement"` | 327 | 全称，这个热词的正式学术写法 |
| `all:"self-improvement"` | 1711 | 上位概念，用来求全 |
| `all:"automated AI research"` | 16 | 同义说法，用来补漏 |

**对**：原词 + 全称 + 同义说法，全部走 OR。

```bash
python scripts/search_arxiv.py --any-keywords "RSI,recursive self-improvement,self-improving AI,automated AI research" --exclude "survey" --max 30
```

注意三点：

1. **用户输入的原词必须保留**。用户说了 RSI，查询里就得有 RSI——哪怕它泛、哪怕展开了全称，也不能把原词丢掉。标题里写 `OmniHarness-RSI`、`Search-RSI` 这类论文只有靠原词才捞得到。
2. 原词、全称、所有同义词**全部放 `--any-keywords`（OR）**，不要留一个在 `--keywords`（AND）——否则要求论文同时含全称和某个同义词，条件叠加后会搜出 0 条。
3. 脚本对带连字符的词会自动展开两种写法（`self-improvement` 同时匹配 `self improvement`），不用自己手动改写法。

**错**：**只**搜缩写——480 条里大量是别的领域的 RSI，白筛一半。错在"只"，不在"搜"：正确做法是原词照搜，只是别把它当成唯一条件。

```bash
python scripts/search_arxiv.py --keywords "RSI"
```

上面命中量是 2026-11-27 实测的快照，热词的叫法会变，换词前以当次搜索结果为准。

## 6. 两份提示词（可迭代）

| 阶段 | 文件 | 看什么 | 输出 |
|---|---|---|---|
| 初筛 | `references/agent-metadata.md` | 标题/摘要/作者/时间/原查询 | `verdict keep/drop`, `score 0-10`, `tags`, `note` |
| 复筛 | `references/agent-visual.md` | contact sheet + 正文整页图，读页面上的正文内容 | `verdict approve/drop`, `score 0-10`, `water_risk high/medium/low`, `tags`, `note` |

两版都是**第一版**，按实战反馈再调评分标准与标签表；改提示词后记下日期，不要悄悄改。

## 7. 纪律

1. 初筛与复筛必须是两次**全新 LLM 会话**，各自读自己的 system prompt；复筛看不到初筛的分数和理由。
2. **初筛低于阈值（`--min-score`，默认 5）的论文直接淘汰，不进第二遍**——不下载预览、不渲染、不调用多模态，省时间省额度。理由列会写明"分数低于阈值"。
3. 复筛看**正文每一页的整页图**，读页面上的正文内容；不要只盯页面里嵌的插图，也不要改成抽纯文本；默认前 8 页 + 后 3 页，短论文看全部。
4. 关键词发现默认近 7 天、硬顶 3 个月；不要为了“多找点”把窗口放宽到一年。同义词放 `--any-keywords`（OR），不要全塞进 `--keywords`（AND）导致漏检。
5. 入库（`--stage approved`）只处理 `approved` 的论文；`shortlisted` 只是预览区，不是最终结果。入库优先复制 `preview_pdfs/` 里已有的 PDF，不重复联网下载。
6. 代理密钥放 `scripts/agnes/keys.json`，已被 gitignore；不要提交。
7. 查 API 语法先看 `references/arxiv-api.md`，再点里面的官网链接。
8. pipeline 默认自动清理终态论文的中间产物；不要靠手工删 `preview_pdfs/` 和 `rendered/`。单独回看时先 `python scripts/cleanup.py` 看清单，确认后 `--apply`，或直接给 pipeline 加 `--skip-cleanup`。**在 agent 环境里 cleanup 会被权限层拦，被拒后不要反复重试——让用户在自己的终端跑 `rm -rf output/rendered/*`。**

## 8. 正反例

**对**：关键词发现用默认新鲜度，只出清单；初筛时才登记进台账。

```bash
python scripts/search_arxiv.py --keywords "agent"
python scripts/screen_metadata.py --limit 20
```

**错**：拿 `--date 2024` 去刷日常论文——这是历史检索，不是日常发现，会违背 3 个月规则。

**错**：搜索完就往台账塞几十上百条候选——台账只该记录真正进入初筛的论文。

**对**：复筛看正文整页图、读页面正文；页不够就调 `--head/--tail`，不要只盯插图或改成抽纯文本。

```bash
python scripts/render_pages.py --head 8 --tail 3 --dpi 120
python scripts/screen_visual.py --max-images 6
```
