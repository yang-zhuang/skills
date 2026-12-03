# 脚本用法备忘

任意目录执行；`usage.sh` 是命令备忘，改 `PYTHON` 环境变量指定解释器。产物默认写在包内 `output/`，只提交台账。

## 0. 一条命令跑全程（或任意几步）

```bash
python scripts/pipeline.py --keywords "agent,reasoning" --limit 20
python scripts/pipeline.py --steps render,visual,download --limit 5
python scripts/pipeline.py --steps search --dry-run
python scripts/pipeline.py --keywords "agent,reasoning" --skip-cleanup
```

每步即时写台账：中断后原样重跑即可续传，已完成的行按状态自动跳过。渲染中断（缺 `manifest.json`）的论文不会被复筛读取。

pipeline 默认最后自动执行 `cleanup`，只删 `completed` / `dropped` 论文的预览 PDF 和渲染页图；即使中途失败也会清理已经进入终态的论文。只有显式 `--skip-cleanup` 才保留这些文件供人工回看。

PDF 下载走代理会快很多，pipeline 直接传：

```bash
python scripts/pipeline.py --keywords "RSI" --proxy http://127.0.0.1:7897 --downloader curl
```

`--downloader` / 环境变量 `ARXIV_DOWNLOADER` 可选 `curl`（默认，5+ MB/s）、`requests`（兼容）、`browser`（走浏览器缓存）。

## 准备

```bash
python -m pip install requests feedparser python-dateutil pymupdf Pillow
cp scripts/agnes/keys.example.json scripts/agnes/keys.json   # 填真实密钥
python -u scripts/agnes/proxy.py --config scripts/agnes/keys.json --port 8765
curl -sS http://127.0.0.1:8765/_pool/health
```

## 1. 搜索（关键词发现默认近 7 天 + 3 个月硬顶）

只写候选清单 `output/metadata_bundle.jsonl`，**不写台账**。

```bash
python scripts/search_arxiv.py --keywords "agent,reasoning" --max 30
python scripts/search_arxiv.py --title "chain of thought" --dry-run
python scripts/search_arxiv.py --id-list "1706.03762" --max 1
```

`--bundle` 改清单路径；`--write-ledger` 可让搜索阶段也登记（默认不这么做）。`--date` 或 `--id-list` 不套 3 个月窗口；`--max-age-months 0` 可显式关闭。

## 2. 初筛（全新 agent，只看元数据）

从搜索清单读候选，**进入初筛时才把论文第一次写进台账**：登记为 `new`，筛完立刻改成 `shortlisted/dropped`。已筛过的（状态不是 `new`）自动跳过，可断点续传。

```bash
python scripts/screen_metadata.py --limit 30
```

提示词在 `../references/agent-metadata.md`；输出 `keep/drop + score + tags + note`。

## 3. 预览与渲染

```bash
python scripts/download_pdfs.py --stage preview --max 10 --proxy http://127.0.0.1:7897
python scripts/render_pages.py --limit 10 --head 8 --tail 3 --dpi 120
```

默认渲染前 8 页 + 后 3 页，并生成 `contact_sheet.jpg`。

下载后端三种（`--downloader` 或环境变量 `ARXIV_DOWNLOADER`）：

- `curl`（默认）：系统 curl，走代理 5+ MB/s，实测 7.7MB / 1.5 秒
- `requests`：兼容旧方式，`--connections 8` 可开分段并发（约 0.14 MB/s）
- `browser`：系统浏览器打开 PDF，从 Edge 缓存复制（约 0.6 MB/s）

**必须走代理**：arXiv 直连国内约 0.01 MB/s，requests 即使设代理也只有 0.03 MB/s（本机 requests+代理的固有问题）。只有 curl+代理能到 5+ MB/s。

## 4. 复筛（全新多模态 agent，看正文整页图、读页面正文）

```bash
python scripts/screen_visual.py --limit 10 --max-images 6
```

提示词在 `../references/agent-visual.md`；输出 `approve/drop + score + tags + note`。

## 5. 下载与台账

```bash
python scripts/download_pdfs.py --stage approved --proxy http://127.0.0.1:7897
# 入库阶段优先从 preview_pdfs/ 复制已有 PDF，缺失时才用上面的后端联网下载
python scripts/ledger.py stats
python scripts/ledger.py list --status approved --limit 20
python scripts/ledger.py mark 1706.03762 --status dropped --note "重复工作"
```

## 6. 清理中间产物

pipeline 默认自动做这一步；单独执行时默认 dry-run，只列清单，不删文件。

```bash
python scripts/cleanup.py            # 看会删哪些文件
python scripts/cleanup.py --apply    # 确认后真正删除
```

只清理 `completed` / `dropped` 论文：

- `output/preview_pdfs/<id>.pdf`
- `output/rendered/<id>/` 整目录（页图、contact sheet、manifest）

不删台账、正式 PDF、搜索清单，也不删 `new/shortlisted/previewed/approved/failed` 论文的中间文件，断点续传不受影响。

删掉的东西都可再生：`render_pages.py` 会从台账 `PDF文件` 指向的 `pdfs/` 回退读 PDF 重新渲染（`--status completed`），不联网。

**在 AI agent 环境里 `--apply` 会被权限层拦截**，被拒时批量删除可能停在中途（渲染目录删了一部分）。这不影响台账和 `pdfs/`，人自己开终端重跑同一条命令即可，脚本是幂等的；或者直接 `rm -rf output/rendered/*`。

## 7. 生成中文筛选报告

只读台账，不联网下载。代码先从台账算出**事实清单**：批次统计（篇数、分数、类别、分层：必读≥9/基础阅读=8/可选≤7）、自检标记（复筛分数掉了 3 分以上的双向列出、判断矛盾的地方）、逐篇条目（编号/标题/分数/理由/**完整摘要**/PDF 位置）。再请 agnes 把事实清单写成中文日报，结构：筛了多少留了多少 → 这批论文都在研究什么 → 复筛有没有问题 → 分层阅读建议 → 全部论文明细 → 接下来做什么。**一个批次一份独立文档，绝不合并**，文件名 `output/reports/report_<时间戳>_<查询slug>.md`（slug 从查询词提取，如 `agent`、`rsi`）。数字由代码算、文字由模型写：模型只准引用事实清单、观点须可追溯到摘要/理由；某批次 API 失败时降级为直接落盘该批次的事实清单，本步不中断流程。**批次 = 用户原始查询 + 搜索日期**（台账"搜索日期"列），按日期倒序生成，不同天、不同词的批次不会混。报告用语硬规则见 `references/agent-report.md`。

```bash
python scripts/report.py                    # 全部批次，LLM 撰写
python scripts/report.py --batch RSI        # 只报用户原始查询含 "RSI" 的批次
python scripts/report.py --no-llm           # 只落盘事实清单，不调模型
```
