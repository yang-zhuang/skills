# arxiv-paper-search

日常刷 arXiv 论文的自包含 skill：搜词 → 元数据初筛 → PDF 正文页图复筛（读页面正文、查是否水文） → 只下载通过的论文。包内自带 arXiv 官方 API 文档与官网网址、两版筛选提示词、本地多模态大模型代理。

## 目录

```text
arxiv-paper-search/
├─ SKILL.md                     skill 入口与纪律
├─ README.md                    本文件
├─ references/
│  ├─ arxiv-api.md              官方 API 查表版 + 官网网址（报错先查）
│  ├─ agent-metadata.md         初筛 agent 的 system prompt（v1）
│  ├─ agent-visual.md           复筛 agent 的 system prompt（v1）
│  ├─ ledger.md                 CSV 台账列与状态机
│  └─ categories.md             常用 cs.* 类别
└─ scripts/
   ├─ search_arxiv.py           搜索 + 翻页 + 3 个月硬顶，只出候选清单
   ├─ screen_metadata.py        初筛（全新 LLM 会话，只看元数据）
   ├─ download_pdfs.py          预览 / 正式下载
   ├─ render_pages.py           PDF 页面渲染 + contact sheet
   ├─ screen_visual.py          复筛（全新多模态会话，只看页面图）
   ├─ cleanup.py                清理终态论文的预览 PDF 和渲染页图
   ├─ ledger.py / llm_client.py / arxiv.py / _config.py
   └─ agnes/                    多 key 代理 + keys.example.json + README
```

## 日常一条命令

```bash
python -u scripts/agnes/proxy.py --config scripts/agnes/keys.json --port 8765
python scripts/pipeline.py --keywords "agent,reasoning" --limit 20
```

只跑部分步骤（末尾仍会自动清理，除非显式跳过后两步）：

```bash
python scripts/pipeline.py --steps render,visual,download --limit 5
python scripts/pipeline.py --steps search --dry-run
python scripts/pipeline.py --keywords "agent,reasoning" --skip-cleanup
```

pipeline 默认最后执行 `cleanup`：只删 `completed` / `dropped` 论文的预览 PDF 和渲染页图，保留台账、正式 PDF、搜索清单和未完成论文的中间文件。中途失败也会清理已经进入终态的论文，避免中间产物越堆越多。

3 个月硬顶只对关键词发现搜索生效；`--date` / `--id-list` 不套用。初筛和复筛是两个全新 agent、两份独立 system prompt；复筛看 PDF 正文每一页的整页图，读页面上的正文内容（不是抠出来的插图）判断是否水文。初筛分数低于阈值（`--min-score`，默认 5）的论文直接淘汰，不会进入第二遍筛选。两遍的分数、理由分列保存在台账里，互不覆盖。

详细命令见 `scripts/README.md`；规则见 `SKILL.md`。
