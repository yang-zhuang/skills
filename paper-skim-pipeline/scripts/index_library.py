# -*- coding: utf-8 -*-
"""index_library.py -- 扫 runs/ 生成粗读库索引（本地粗读库的检索入口）

用法:
    python index_library.py <runs_dir> [输出路径，默认 <runs_dir>/INDEX.md]

为什么需要:
    方针说基石三通道的第一条是"本地粗读库已有报告，链接直用，零成本复利"，
    但库里从来没有索引——selector 只能靠猜或人肉记得跑过哪几篇，复利通道等于空转。

产出:
    按类型分组的 Markdown 表：论文标题 / 页数 / 完成日期 / 粗读档 / 单文件 HTML。
    只读不写任务包，可随时重生成（幂等）。
"""
import glob
import json
import os
import re
import sys
import time

TYPE_ORDER = ("survey", "method", "model", "dataset", "experiment", "uncertain")
H1_RE = re.compile(r"^#\s+(.+?)\s*$", re.MULTILINE)
BOOK_RE = re.compile(r"《(.+?)》")


def final_doc(task_dir):
    """终稿：revised 里轮次最大的一份；没有就 draft/draft.md；都没有返回 None。"""
    cands = [p for p in glob.glob(os.path.join(task_dir, "revised", "revised-r*.md"))
             if re.fullmatch(r"revised-r\d+\.md", os.path.basename(p))]
    if cands:
        cands.sort(key=lambda p: int(re.search(r"revised-r(\d+)", p).group(1)))
        return cands[-1]
    draft = os.path.join(task_dir, "draft", "draft.md")
    return draft if os.path.exists(draft) else None


def title_of(doc_path):
    try:
        with open(doc_path, encoding="utf-8") as f:
            head = f.read(4000)
    except OSError:
        return None
    m = H1_RE.search(head)
    if not m:
        return None
    raw = m.group(1).strip()
    b = BOOK_RE.search(raw)
    return (b.group(1) if b else raw.replace("粗读", "")).strip()


def collect(runs_dir):
    rows = []
    for task_dir in sorted(glob.glob(os.path.join(runs_dir, "task-*"))):
        if not os.path.isdir(task_dir):
            continue
        meta_path = os.path.join(task_dir, "meta.json")
        meta = {}
        if os.path.exists(meta_path):
            try:
                with open(meta_path, encoding="utf-8") as f:
                    meta = json.load(f)
            except json.JSONDecodeError:
                meta = {}
        doc = final_doc(task_dir)
        if not doc:
            continue
        html = os.path.join(task_dir, "output", "skim-report.html")
        rel = lambda p: os.path.relpath(p, runs_dir).replace("\\", "/")
        rows.append({
            "task": os.path.basename(task_dir),
            "type": meta.get("type") or "uncertain",
            "pages": meta.get("page_count") or "?",
            "title": title_of(doc) or os.path.basename(task_dir),
            "date": time.strftime("%Y-%m-%d", time.localtime(os.path.getmtime(doc))),
            "doc": rel(doc),
            "html": rel(html) if os.path.exists(html) else None,
        })
    return rows


def render(rows):
    counts = {}
    for r in rows:
        counts[r["type"]] = counts.get(r["type"], 0) + 1
    summary = " / ".join(f"{t} {counts[t]}" for t in TYPE_ORDER if t in counts)
    out = [
        "# 粗读库索引（自动生成）",
        "",
        f"> 由 `scripts/index_library.py` 扫描 `runs/` 生成，**勿手改**；重跑即刷新。共 {len(rows)} 篇：{summary}。",
        "> 用途：survey 基石层三通道的第①条——先查这里有没有已粗读过的论文，有就直用链接，不重复下载与粗读。",
        "",
    ]
    for t in TYPE_ORDER:
        group = [r for r in rows if r["type"] == t]
        if not group:
            continue
        group.sort(key=lambda r: r["date"], reverse=True)
        out += [f"## {t}（{len(group)}）", "",
                "| 论文 | 页数 | 完成 | 粗读档 | 单文件 |",
                "|---|---|---|---|---|"]
        for r in group:
            html = f"[html]({r['html']})" if r["html"] else "—"
            out.append(f"| {r['title']} | {r['pages']} | {r['date']} | [md]({r['doc']}) | {html} |")
        out.append("")
    return "\n".join(out).rstrip() + "\n"


def main():
    if len(sys.argv) not in (2, 3):
        print("用法: python index_library.py <runs_dir> [out.md]")
        return 1
    runs_dir = sys.argv[1].rstrip("/\\")
    if not os.path.isdir(runs_dir):
        print(f"FAIL: 不是目录：{runs_dir}")
        return 1
    out_path = sys.argv[2] if len(sys.argv) == 3 else os.path.join(runs_dir, "INDEX.md")
    rows = collect(runs_dir)
    if not rows:
        print(f"FAIL: {runs_dir} 下没有任何含终稿的任务包")
        return 1
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(render(rows))
    print(f"OK: {len(rows)} 篇 → {out_path}")
    for r in rows:
        print(f"  [{r['type']:8s}] {r['title'][:52]}（{r['pages']} 页，{r['date']}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
