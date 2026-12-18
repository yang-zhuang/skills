#!/usr/bin/env python3
"""最终清单 v2：4个职场号全量2423条，两级标签（求职/职场 -> 二级），发布时间倒序。

输出三种形式：Markdown（速览）+ CSV（可筛选）+ HTML（点选筛选）。
零网络请求，纯离线，从 collected/ 原始 JSON 重新生成（不依赖 v1 产物）。
"""
import json, csv, html
from pathlib import Path
from collections import Counter

HERE = Path(__file__).resolve().parent          # output/老曾求职/scripts
SCENE = HERE.parent                             # output/老曾求职
DATA = SCENE / "data"
COL = DATA / "collected"

JOBS = {"产品老曾", "老曾职场干货", "老曾助理-阿硕", "老曾职场方法论", "老曾聊商业常识"}

# 二级分类规则（关键词），优先级从高到低。冲突时"简历"优先。
RULES = [
    ("求职简历", ["简历", "求职信"]),
    ("求职面试", ["面试", "offer", "谈薪", "压薪", "薪资", "薪酬", "校招", "秋招", "春招"]),
    ("转岗跳槽", ["转岗", "跳槽", "离职", "活水", "换行", "跨行"]),
    ("晋升发展", ["晋升", "升职", "提拔", "述职", "答辩", "升加薪", "涨薪", "加薪", "职级", "P7", "P8", "P9"]),
    ("管理带团队", ["管理", "下属", "带团队", "团队", "威信", "领导力", "空降", "新晋管理者", "管理者", "老板", "向上管理", "刺头"]),
    ("职场综合", ["职场", "工作", "同事", "领导", "公司", "打工", "沟通", "汇报", "资源", "话语权"]),
]
# 二级 -> 一级
L1_OF = {
    "求职简历": "求职", "求职面试": "求职", "转岗跳槽": "求职",
    "晋升发展": "职场", "管理带团队": "职场", "职场综合": "职场",
    "其他": "其他",
}
L1_ORDER = ["求职", "职场", "其他"]


def classify(title):
    t = str(title or "")
    for cat, kws in RULES:
        if any(k in t for k in kws):
            return cat
    return "其他"


def fmt_dur(val):
    if val is None or val == "":
        return ""
    if isinstance(val, str) and ":" in val:
        parts = val.strip().split(":")
        try:
            nums = [int(p) for p in parts]
        except ValueError:
            return val.strip()
        if len(nums) == 2:
            m, s = nums
        elif len(nums) == 3:
            m, s = nums[0] * 60 + nums[1], nums[2]
        else:
            return val.strip()
    else:
        try:
            sec = int(val)
        except (TypeError, ValueError):
            return str(val)
        m, s = sec // 60, sec % 60
    h, m = m // 60, m % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def fmt_date(ts):
    import datetime
    try:
        return datetime.datetime.fromtimestamp(int(ts)).strftime("%Y-%m-%d")
    except (TypeError, ValueError, OSError):
        return ""


def load_all():
    rows = []
    seen = set()
    for f in sorted(COL.glob("*.json")):
        if f.name.endswith("_videos.json"):
            continue
        d = json.load(open(f, encoding="utf-8"))
        mid, name = str(d.get("mid", "")), d.get("name", "")
        if name not in JOBS:
            continue  # 只保留4个职场号
        for s in d.get("seasons", []) or []:
            sname = s.get("title", "")
            for v in s.get("videos", []) or []:
                bv = v.get("bvid")
                if not bv or (mid, bv) in seen:
                    continue
                seen.add((mid, bv))
                cat = classify(v.get("title"))
                rows.append(make_row(bv, v, name, mid, f"合集:{sname}", cat))
        vf = COL / f"{mid}_videos.json"
        if vf.exists():
            for v in json.load(open(vf, encoding="utf-8")):
                bv = v.get("bvid")
                if not bv or (mid, bv) in seen:
                    continue
                seen.add((mid, bv))
                cat = classify(v.get("title"))
                rows.append(make_row(bv, v, name, mid, "投稿", cat))
    return rows


def make_row(bv, v, up, mid, source, cat):
    return {
        "l1": L1_OF[cat],
        "l2": cat,
        "title": v.get("title") or "",
        "bvid": bv,
        "url": f"https://www.bilibili.com/video/{bv}",
        "up": up,
        "mid": mid,
        "duration": fmt_dur(v.get("duration")),
        "pubdate": fmt_date(v.get("pubdate")),
        "source": source,
    }


def dump_md(rows, path):
    lines = ["# 老曾职场号视频清单（两级标签 · 发布时间倒序）", "",
             f"共 **{len(rows)}** 条，来自 5 个职场号。一级标签：求职 / 职场 / 其他；二级标签见下表。", ""]
    for l1 in L1_ORDER:
        sub = [r for r in rows if r["l1"] == l1]
        if not sub:
            continue
        lines += [f"## {l1}（{len(sub)} 条）", ""]
        for l2 in [k for k, v in L1_OF.items() if v == l1]:
            grp = [r for r in sub if r["l2"] == l2]
            if not grp:
                continue
            lines += [f"### {l2}（{len(grp)} 条）", "",
                      "| 发布时间 | 标题 | UP 主 | 时长 | BV | 链接 |",
                      "|---|---|---|---|---|---|"]
            for r in grp:
                t = html.escape(str(r["title"])).replace("|", "\\|")
                lines.append(f"| {r['pubdate']} | {t} | {r['up']} | {r['duration']} | "
                             f"{r['bvid']} | [打开]({r['url']}) |")
            lines.append("")
    Path(path).write_text("\n".join(lines), encoding="utf-8")


def dump_csv(rows, path):
    cols = ["l1", "l2", "pubdate", "title", "up", "duration", "bvid", "url", "source"]
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)


def dump_html(rows, path):
    data = json.dumps(rows, ensure_ascii=False)
    tpl = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>老曾职场号视频清单</title>
<style>
body{font-family:-apple-system,"Microsoft YaHei",sans-serif;margin:24px;color:#222;background:#fafafa}
h1{font-size:22px} .bar{margin:14px 0 20px;padding:12px;background:#fff;border:1px solid #ddd;border-radius:8px}
button{padding:6px 12px;margin:0 6px 6px 0;border:1px solid #888;background:#fff;border-radius:16px;cursor:pointer;font-size:14px}
button.on{background:#2b6cb0;color:#fff;border-color:#2b6cb0}
table{border-collapse:collapse;width:100%;background:#fff;font-size:14px}
th,td;border:1px solid #ddd;padding:7px 9px;text-align:left;vertical-align:top}
th{background:#f0f4f8;position:sticky;top:0}
a{color:#2b6cb0;text-decoration:none} .cnt{color:#666;font-size:13px}
.badge{padding:2px 7px;border-radius:10px;font-size:12px;color:#fff;background:#718096}
.badge.qz{background:#c05621} .badge.zc{background:#2f855a}
</style></head><body>
<h1>老曾职场号视频清单 <span class="cnt" id="cnt"></span></h1>
<div class="bar"><b>一级标签</b><div id="l1btns"></div><b>二级标签</b><div id="l2btns"></div></div>
<table><thead><tr><th>发布时间</th><th>标题</th><th>UP 主</th><th>二级标签</th><th>时长</th><th>链接</th></tr></thead>
<tbody id="tb"></tbody></table>
<script>
const ROWS = __DATA__;
const L1_ORDER = ["求职","职场","其他"];
const L1_OF = {"求职简历":"求职","求职面试":"求职","转岗跳槽":"求职","晋升发展":"职场","管理带团队":"职场","职场综合":"职场","其他":"其他"};
let f1 = "全部", f2 = "全部";
function mkBtns(box, vals, cur, cb){
  box.innerHTML="";
  ["全部",...vals].forEach(v=>{
    const b=document.createElement("button"); b.textContent=v; if(v===cur)b.className="on";
    b.onclick=()=>cb(v); box.appendChild(b);
  });
}
function render(){
  const rr = ROWS.filter(r=>(f1==="全部"||r.l1===f1)&&(f2==="全部"||r.l2===f2));
  document.getElementById("cnt").textContent=`共 ${rr.length} 条`;
  const cls = {"求职":"qz","职场":"zc","其他":""};
  document.getElementById("tb").innerHTML = rr.map(r=>{
    const t = String(r.title).replace(/[&<>]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;"}[c]));
    return `<tr><td>${r.pubdate}</td><td>${t}</td><td>${r.up}</td>`+
      `<td><span class="badge ${cls[r.l1]||""}">${r.l1}/${r.l2}</span></td>`+
      `<td>${r.duration}</td><td><a href="${r.url}" target="_blank">打开</a></td></tr>`;
  }).join("");
  mkBtns(document.getElementById("l1btns"), L1_ORDER, f1, v=>{f1=v; if(f2!=="全部"&&L1_OF[f2]!==f1&&f1!=="全部")f2="全部"; render();});
  const l2s = f1==="全部" ? Object.keys(L1_OF) : Object.keys(L1_OF).filter(k=>L1_OF[k]===f1);
  mkBtns(document.getElementById("l2btns"), l2s, f2, v=>{f2=v; render();});
}
render();
</script></body></html>"""
    Path(path).write_text(tpl.replace("__DATA__", data), encoding="utf-8")


def verify(rows):
    bvs = [r["bvid"] for r in rows]
    print(f"[校验] 行数={len(rows)} 唯一bvid={len(set(bvs))} "
          f"空链接={sum(1 for r in rows if not r['url'])} "
          f"空标题={sum(1 for r in rows if not r['title'])} "
          f"空时间={sum(1 for r in rows if not r['pubdate'])}")
    print("[一级标签分布]", dict(Counter(r["l1"] for r in rows)))
    print("[二级标签分布]", dict(Counter(r["l2"] for r in rows)))
    # 时间是否倒序
    dts = [r["pubdate"] for r in rows]
    print("[时间倒序]", all(a >= b for a, b in zip(dts, dts[1:])))


def main():
    rows = load_all()
    rows.sort(key=lambda r: r["pubdate"], reverse=True)
    verify(rows)
    dump_json(DATA / "videos.json", rows)
    dump_md(rows, SCENE / "清单.md")
    dump_csv(rows, SCENE / "清单.csv")
    dump_html(rows, SCENE / "清单.html")
    print("已生成 data/videos.json + 清单.md/.csv/.html（场景根目录）")


def dump_json(p, rows):
    json.dump(rows, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
