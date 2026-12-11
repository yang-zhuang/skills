#!/usr/bin/env bash
# 用法备忘（在本包目录下执行）：
#   bash scripts/run.sh                        # 按 urls.txt 抓取，导出 md + html
#   bash scripts/run.sh --formats md,html      # 显式同时导出两种（默认值）
#   bash scripts/run.sh --formats md           # 只要 Markdown，公式转 LaTeX
#   bash scripts/run.sh --formats html         # 只要网页版 HTML
#   bash scripts/run.sh --formula svg          # Markdown 保留公式 SVG，不转 LaTeX
#   bash scripts/run.sh --refresh              # 已抓过的也重抓覆盖；默认跳过，PDF 保留
#   bash scripts/run.sh https://mp.weixin.qq.com/s/xxxx
#   PYTHON=<你的 Python 路径> bash scripts/run.sh
#
# 论文 PDF（先按 system_prompt.md 生成 output/paper_manifest.json）：
#   python scripts/download_papers.py --manifest output/paper_manifest.json --output output
#   python scripts/download_papers.py --manifest output/paper_manifest.json --dry-run

PYTHON="${PYTHON:-python}"
exec "$PYTHON" "$(dirname "$0")/crawl.py" "$@"
