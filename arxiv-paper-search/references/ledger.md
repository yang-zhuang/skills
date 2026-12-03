# CSV 台账说明

不用数据库。一个 CSV 文件就是全部状态，Excel 可直接打开。

默认路径：本包 `output/ledger.csv`（由 `_config.py` 从包位置推导，不依赖当前目录），改路径用 `--ledger`。`output/` 下除台账外全部被 `.gitignore` 忽略。

## 列

Excel 里看到的是**中文列名**，含义如下（脚本内部用英文键，读写时自动映射，不用手动改表头）：

| 列名 | 含义 |
|---|---|
| arXiv编号 / PDF链接 | 去重键（编号去掉版本后缀），也是下载链接 |
| 论文标题 / 摘要 / 作者 / 学科类别 / 提交时间 | 题录，供初筛使用 |
| 处理状态 | 见下方状态机 |
| 初筛评分 / 初筛标签 / 初筛理由 | **第一遍**（只看标题摘要）给出的分数、标签、一句话理由 |
| 复筛评分 / 复筛标签 / 复筛理由 | **第二遍**（看正文页面图）给出的分数、标签、一句话理由 |
| 水文风险 | 复筛判断：`high` / `medium` / `low`；`high` 必被淘汰，可按此列排序筛掉水文 |
| PDF文件 | 预览或最终 PDF 的相对路径 |
| 错误原因 / 更新时间 / 来源查询 | 失败原因、UTC 时间、来源查询 |
| 搜索日期 | 这行论文是**哪次搜索**带进来的（YYYY-MM-DD，同一次搜索的所有行相同）。批次 = 用户原始查询 + 搜索日期；同一天跑不同词、不同天跑同一个词，都是不同批次。搜索时写入 bundle，登记进台账时继承；报告按它分组，避免把不是本次查询、不是当天的内容混进来 |

**两遍的分数和理由分列保存，不会互相覆盖**——同一篇论文能同时看到初筛为什么留下、复筛为什么通过或淘汰。

## 状态机

```text
new ──初筛──> shortlisted ──下载预览+渲染──> previewed ──复筛──> approved ──下载──> completed
  └────────────── drop（初筛）────────────────────┴── drop（复筛）
failed = 下载或渲染出错
```

- 搜索只写候选清单 `output/metadata_bundle.jsonl`，**不碰台账**。
- `screen_metadata.py` 从清单读候选：某篇论文进入初筛时才登记为 `new`，筛完立刻改成 `shortlisted` 或 `dropped`；已筛过的行跳过，可断点续传。
- `download_pdfs.py --stage preview` 把 `shortlisted` 改成 `previewed`；`--stage approved` 把 `approved` 改成 `completed`。
- `screen_visual.py` 把 `previewed` 改成 `approved` 或 `dropped`。
- 失败行可用 `--retry-failed` 再试。
- `completed` / `dropped` 是终态：pipeline 最后会调用 `cleanup.py --apply`，删除它们的 `preview_pdfs/<id>.pdf` 和 `rendered/<id>/`，避免中间产物堆积。台账、正式 PDF、搜索清单和未完成论文的文件不动。

## 常用命令

```bash
python scripts/ledger.py stats
python scripts/ledger.py review --status new --limit 30
python scripts/ledger.py list --status previewed --limit 20
python scripts/ledger.py mark 1706.03762 --status dropped --stage visual --score 3 --water-risk high --tags "water-paper" --note "实验不足"
```

写入用临时文件 + 原子替换，中断不会留下半个 CSV。
