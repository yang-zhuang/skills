#!/usr/bin/env python3
"""从已采集的 3052 条里筛「离职话题」全量，按内容分二级标签，出三件套。
零网络请求，纯离线。数据源：../老曾求职/data/videos.json（5 个职场号全量）。
"""
import json, csv, html
from pathlib import Path
from collections import Counter
from datetime import datetime

HERE = Path(__file__).resolve().parent          # output/离职话题_老曾/scripts
SCENE = HERE.parent                             # output/离职话题_老曾
SRC = SCENE.parent / "老曾求职" / "data" / "videos.json"

# 离职话题关键词（宽口径：主动离职 + 被裁 + 裸辞）
KW = ['离职', '辞职', '裸辞', '离开公司', '提离职', '离职原因',
      '为什么走', '为什么离开', '炒鱿鱼', '被裁', '裁员', 'N+1', '离职内幕', '离职真相']

# 二级标签（优先级从高到低，命中即归类）
# 面试场景优先：同时含"离职"和"面试/求职/HR"的，虽也讲离职，但本质是面试怎么答
RULES = [
    ("离职原因-面试怎么答", ["离职原因", "面试", "怎么说", "如何回答", "怎么回答", "要不要说实话", "要说真话", "装孙子", "试用期"]),
    ("提离职怎么说", ["提离职", "怎么开口", "怎么说不伤", "不伤和气", "怎么提", "开口辞职", "怎么说比较合适", "怎么辞职", "辞职比较合适", "离职要说有下家", "老板反而更能接受", "愚蠢真诚"]),
    ("要不要离职", ["要不要离职", "该不该离职", "想离职", "离职吗", "别急着辞职", "不是让你辞职", "离职最好的时机", "沉没成本", "根本不想走", "不是想离职"]),
    ("被裁/裁员", ["裁员", "被裁", "N+1", "炒鱿鱼"]),
    ("名人/大厂离职内幕", ["林俊旸", "Meta", "新东方", "7.5万字", "离职被骂", "离职的事", "离职内幕", "离职的觉醒", "发文辞职"]),
]
LABELS = [x[0] for x in RULES] + ["其他离职场景"]


def classify(title):
    t = str(title or "")
    # 面试场景特殊规则：含"面试"+离职关键词 → 归到面试怎么答（最高优先级）
    if any(k in t for k in ["面试", "求职", "找工作"]) and any(k in t for k in KW):
        if any(k in t for k in ["离职原因", "被裁", "试用期", "怎么说", "回答", "真话", "装孙子", "解释"]):
            return "离职原因-面试怎么答"
    for cat, kws in RULES:
        if any(k in t for k in kws):
            return cat
    return "其他离职场景"


def load():
    rows = json.load(open(SRC, encoding="utf-8"))
    hit = [r for r in rows if any(k in r["title"] for k in KW)]
    for r in hit:
        r["l2"] = classify(r["title"])
    # 时间倒序，组内也按时间
    hit.sort(key=lambda r: (r["l2"] not in LABELS, LABELS.index(r["l2"]) if r["l2"] in LABELS else 99,
                            "".join(chr(255 - ord(c)) for c in r["pubdate"])))
    return hit


def dump_md(rows, path):
    lines = ["# 老曾系 UP 主 · 离职话题视频清单", "",
             f"共 **{len(rows)}** 条，来自 5 个职场号（产品老曾 + 老曾聊商业常识 + 职场干货 + 助理-阿硕 + 职场方法论）。",
             "按二级标签分组，组内发布时间倒序。全部为元数据，未下载任何视频。", ""]
    for lab in LABELS:
        grp = [r for r in rows if r["l2"] == lab]
        if not grp:
            continue
        lines += [f"## {lab}（{len(grp)} 条）", "",
                  "| 发布时间 | 标题 | UP 主 | 时长 | BV | 链接 |",
                  "|---|---|---|---|---|---|"]
        for r in grp:
            t = html.escape(str(r["title"])).replace("|", "\\|")
            lines.append(f"| {r['pubdate']} | {t} | {r['up']} | {r['duration']} | "
                         f"{r['bvid']} | [打开]({r['url']}) |")
        lines.append("")
    Path(path).write_text("\n".join(lines), encoding="utf-8")


def dump_csv(rows, path):
    cols = ["l2", "pubdate", "title", "up", "duration", "bvid", "url", "source"]
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)


def dump_html(rows, path):
    data = json.dumps(rows, ensure_ascii=False)
    tpl = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>老曾系 · 离职话题视频清单</title>
<style>
body{font-family:-apple-system,"Microsoft YaHei",sans-serif;margin:24px;color:#222;background:#fafafa}
h1{font-size:22px} .bar{margin:14px 0 20px;padding:12px;background:#fff;border:1px solid #ddd;border-radius:8px}
button{padding:6px 12px;margin:0 6px 6px 0;border:1px solid #888;background:#fff;border-radius:16px;cursor:pointer;font-size:14px}
button.on{background:#2b6cb0;color:#fff;border-color:#2b6cb0}
table{border-collapse:collapse;width:100%;background:#fff;font-size:14px}
th,td{border:1px solid #ddd;padding:7px 9px;text-align:left;vertical-align:top}
th{background:#f0f4f8;position:sticky;top:0}
a{color:#2b6cb0;text-decoration:none} .cnt{color:#666;font-size:13px}
.badge{padding:2px 7px;border-radius:10px;font-size:12px;color:#fff;background:#718096}
.b1{background:#c05621}.b2{background:#2b6cb0}.b3{background:#2f855a}.b4{background:#6b46c1}.b5{background:#b7791f}
</style></head><body>
<h1>老曾系 · 离职话题视频清单 <span class="cnt" id="cnt"></span></h1>
<div class="bar"><b>二级标签</b><div id="btns"></div></div>
<table><thead><tr><th>发布时间</th><th>标题</th><th>UP 主</th><th>标签</th><th>时长</th><th>链接</th></tr></thead>
<tbody id="tb"></tbody></table>
<script>
const ROWS = __DATA__;
const LABELS = __LABELS__;
let f = "全部";
function render(){
  const rr = ROWS.filter(r=>f==="全部"||r.l2===f);
  document.getElementById("cnt").textContent=`共 ${rr.length} 条`;
  const cls = {"离职原因-面试怎么答":"b1","提离职怎么说":"b2","要不要离职":"b3","被裁/裁员":"b4","名人/大厂离职内幕":"b5"};
  document.getElementById("tb").innerHTML = rr.map(r=>{
    const t = String(r.title).replace(/[&<>]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;"}[c]));
    return `<tr><td>${r.pubdate}</td><td>${t}</td><td>${r.up}</td>`+
      `<td><span class="badge ${cls[r.l2]||""}">${r.l2}</span></td>`+
      `<td>${r.duration}</td><td><a href="${r.url}" target="_blank">打开</a></td></tr>`;
  }).join("");
  const box=document.getElementById("btns"); box.innerHTML="";
  ["全部",...LABELS].forEach(v=>{const b=document.createElement("button");b.textContent=v;
    if(v===f)b.className="on";b.onclick=()=>{f=v;render();};box.appendChild(b);});
}
render();
</script></body></html>"""
    tpl = tpl.replace("__DATA__", data).replace("__LABELS__", json.dumps(LABELS, ensure_ascii=False))
    Path(path).write_text(tpl, encoding="utf-8")


def main():
    rows = load()
    print(f"筛选结果: {len(rows)} 条")
    c = Counter(r["l2"] for r in rows)
    for lab in LABELS:
        print(f"  {lab:<20} {c.get(lab,0):3d}")
    print(f"  空链接={sum(1 for r in rows if not r['url'])} 空标题={sum(1 for r in rows if not r['title'])}")
    with open(SCENE / "data" / "videos.json", "w", encoding="utf-8") as fh:
        json.dump(rows, fh, ensure_ascii=False, indent=2)
    dump_md(rows, SCENE / "清单.md")
    dump_csv(rows, SCENE / "清单.csv")
    dump_html(rows, SCENE / "清单.html")
    print("已生成 data/videos.json + 清单.md/.csv/.html")


if __name__ == "__main__":
    main()
