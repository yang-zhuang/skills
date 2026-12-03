#!/usr/bin/env bash
# 日常刷论文流程备忘：在工作区根目录执行。
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="${PYTHON:-python}"
LEDGER="$SCRIPT_DIR/output/ledger.csv"
# PDF 下载：走代理最快（curl 5+ MB/s，直连 0.01 MB/s）；后端 curl/requests/browser
PROXY="http://127.0.0.1:7897"
DOWNLOADER="${ARXIV_DOWNLOADER:-curl}"

# 0. 启动多模态代理（只需一次，另开终端）
# "$PY" -u "$SCRIPT_DIR/agnes/proxy.py" --config "$SCRIPT_DIR/agnes/keys.json" --port 8765
curl -sS http://127.0.0.1:8765/_pool/health

# 0'. 一气呵成（或 --steps search,metadata 只跑几步）
#     默认最后自动清理终态论文的预览 PDF 和渲染页图；--skip-cleanup 可保留供人工回看
"$PY" "$SCRIPT_DIR/pipeline.py" --keywords "agent,reasoning" --limit 20 --proxy "$PROXY" --downloader "$DOWNLOADER"
# "$PY" "$SCRIPT_DIR/pipeline.py" --keywords "agent,reasoning" --skip-cleanup --proxy "$PROXY"

# 1. 搜索：关键词发现默认近 7 天 + 3 个月硬顶；只出清单，不写台账
"$PY" "$SCRIPT_DIR/search_arxiv.py" --keywords "agent,reasoning" --max 30
"$PY" "$SCRIPT_DIR/search_arxiv.py" --title "chain of thought" --dry-run

# 2. 初筛：全新 agent 只看元数据；此时才把论文登记进台账
"$PY" "$SCRIPT_DIR/screen_metadata.py" --limit 30

# 3. 预览 PDF + 渲染页面图（前 8 页 + 后 3 页）
"$PY" "$SCRIPT_DIR/download_pdfs.py" --stage preview --max 10 --proxy "$PROXY" --downloader "$DOWNLOADER"
"$PY" "$SCRIPT_DIR/render_pages.py" --limit 10 --head 8 --tail 3 --dpi 120

# 4. 复筛：全新多模态 agent 看正文整页图、读页面正文
"$PY" "$SCRIPT_DIR/screen_visual.py" --limit 10 --max-images 6

# 5. 只下载复筛通过的论文
"$PY" "$SCRIPT_DIR/download_pdfs.py" --stage approved --proxy "$PROXY" --downloader "$DOWNLOADER"

# 6. 清理终态论文中间产物（pipeline 已默认执行；单独跑时先看清单再删）
"$PY" "$SCRIPT_DIR/cleanup.py"
"$PY" "$SCRIPT_DIR/cleanup.py" --apply

# 7. 生成中文筛选报告（只读台账；pipeline 已默认执行）
"$PY" "$SCRIPT_DIR/report.py"
# "$PY" "$SCRIPT_DIR/report.py" --batch RSI --no-llm

# 台账
"$PY" "$SCRIPT_DIR/ledger.py" stats
"$PY" "$SCRIPT_DIR/ledger.py" list --status approved --limit 20
