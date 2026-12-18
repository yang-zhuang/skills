# -*- coding: utf-8 -*-
"""读 outline.json + transcript.json + frames/uniform → 生成 课程大纲.html（可跳转核对页）
   + 课程大纲.md（纯要点速查）+ 课程大纲图文.md（每节配画面、要点可点、全文折叠，适合阅读）

用法：
  python build_outline.py --root . --outline outline.json
  python build_outline.py --root . --outline outline.json --out-dir .

outline.json 结构（见 assets/outline.example.json）：
{
  "title": "课程大纲 · …",
  "meta": "视频 BVxxxx · 时长 30:54 · UP：xxx",
  "bv_url": "https://www.bilibili.com/video/BVxxxx",
  "search_placeholder": "搜索文稿关键词…",
  "interval": 20,                          // 可选，默认 20（均匀帧步长秒）
  "summary": {"title": "附：…", "text": "…"},   // 可选，MD 末尾的总结段
  "modules": [
    {"title": "模块一 …", "start": 0, "end": 246,
     "points": [[20, "要点文本"], ...]}     // 锚点秒数 + 文本，必须逐条对照 transcript.txt 校准
  ]
}
"""
import argparse
import glob
import json
import os
import re
import sys
import urllib.parse

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def fmt(t):
    m = int(t // 60)
    s = int(t % 60)
    return "%02d:%02d" % (m, s)


HTML_TEMPLATE = '''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>__TITLE__</title>
<style>
:root{--bg:#f6f7f9;--card:#fff;--ink:#1c2330;--sub:#5b6472;--line:#e3e7ee;--acc:#2563eb;--acc2:#0ea5e9;}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.75 "Microsoft YaHei","PingFang SC",sans-serif}
header{background:var(--card);border-bottom:1px solid var(--line);padding:18px 28px}
header h1{margin:0 0 6px;font-size:21px}
header .meta{color:var(--sub);font-size:13px}
header a{color:var(--acc);text-decoration:none}
.layout{display:grid;grid-template-columns:420px 1fr;gap:0;align-items:start}
.side{position:sticky;top:0;height:100vh;overflow-y:auto;padding:16px;border-right:1px solid var(--line);background:var(--card)}
.side video{width:100%;border-radius:8px;background:#000}
.status{font-size:12.5px;color:var(--sub);margin-top:8px;padding:6px 8px;border-radius:6px;background:#f2f5fa;border:1px solid var(--line)}
.status.warn{background:#fff4e5;border-color:#f0b37e;color:#8a4b00}
.jump{flex:none;color:var(--sub);text-decoration:none;font-size:12px;padding:0 4px;border-radius:4px}
.jump:hover{background:#eef4ff;color:var(--acc)}
nav{margin-top:14px;display:flex;flex-direction:column;gap:2px}
nav a{padding:6px 10px;border-radius:6px;color:var(--ink);text-decoration:none;font-size:13.5px}
nav a:hover{background:#eef4ff}
nav .rng{color:var(--sub);font-size:12px;float:right}
main{padding:20px 28px 60px;min-width:0}
.tocbar{display:flex;gap:10px;margin-bottom:18px}
input#q{flex:1;padding:9px 14px;border:1px solid var(--line);border-radius:8px;font-size:14px}
.mod{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px 22px;margin-bottom:22px}
.mod h2{margin:0 0 12px;font-size:17px}
.rng{color:var(--sub);font-weight:normal;font-size:13px}
.modgrid{display:grid;grid-template-columns:240px 1fr;gap:16px;align-items:start}
.framebox img{width:100%;border-radius:8px;cursor:pointer;border:1px solid var(--line)}
.framebox .cap{font-size:12px;color:var(--sub);text-align:center;margin-top:4px}
ul.pts{list-style:none;margin:0;padding:0}
ul.pts li{display:flex;gap:8px;margin-bottom:8px;align-items:flex-start}
.ts{flex:none;border:1px solid var(--line);background:#f0f6ff;color:var(--acc);border-radius:6px;padding:1px 8px;font-size:12.5px;cursor:pointer}
.ts:hover{background:var(--acc);color:#fff}
.ts.mini{font-size:11.5px;padding:0 6px;margin-top:2px}
.segs{margin-top:12px;border-top:1px dashed var(--line);padding-top:10px}
.segs summary{cursor:pointer;color:var(--sub);font-size:13px}
.segs p{margin:4px 0;display:flex;gap:8px;align-items:flex-start;font-size:14px}
.line span{flex:1}
.line.hit span{background:#fff3bf}
.hide{display:none}
.strip{display:flex;gap:6px;overflow-x:auto;padding:10px 2px}
.strip .cell{flex:none;width:150px;margin:0}
.strip img{width:100%;border-radius:6px;cursor:pointer;border:1px solid var(--line)}
.strip figcaption{font-size:11px;color:var(--sub);text-align:center}
@media(max-width:980px){.layout{grid-template-columns:1fr}.side{position:static;height:auto}}
</style>
</head>
<body>
<header>
  <h1>__TITLE__</h1>
  <div class="meta">__META__ · <a href="__BV__?t=0" target="_blank">在B站打开 ↗</a><br>
  <b>用法：双击本文件用浏览器打开（file://）即可点 ▶ 跳转</b>；或者用本 skill 自带的 Range 服务器打开（scripts/serve_range.py）。
  预览面板的静态服务器不支持断点续传，视频无法随机定位。每条末尾的 ↗ 可直接在B站打开该时刻作为兜底。</div>
</header>
<div class="layout">
<div class="side">
  <video id="v" src="__VIDEO__" controls preload="auto"></video>
  <div class="status" id="st">视频加载中…</div>
  <nav>__TOC__</nav>
  <div class="strip">__STRIP__</div>
</div>
<main>
  <div class="tocbar"><input id="q" placeholder="__PH__"></div>
__MODS__
</main>
</div>
<script>
var v=document.getElementById("v"), st=document.getElementById("st");
function mm(t){t=t||0;var m=Math.floor(t/60),s=Math.floor(t%60);return (m<10?"0":"")+m+":"+(s<10?"0":"")+s;}
v.addEventListener("loadedmetadata",function(){st.className="status";st.textContent="视频已加载 · 总时长 "+mm(v.duration)+" · 点任意 ▶ 即可跳到该时刻";});
v.addEventListener("error",function(){st.className="status warn";st.textContent="⚠ 本地视频未能加载。请双击本文件用浏览器打开（file://），或点每条后的 ↗ 在B站看对应时刻。";});
function seek(t){
  v.pause();
  try{v.currentTime=t;}catch(e){}
  var p=v.play(); if(p&&p.catch)p.catch(function(){});
  setTimeout(function(){
    var ok=v.readyState>=1&&Math.abs(v.currentTime-t)<3;
    if(!ok){st.className="status warn";st.textContent="⚠ 无法跳转：当前是从不支持断点续传的服务器打开。请双击本文件用浏览器打开（file://），或用 scripts/serve_range.py 起服务，或点 ↗ 到B站该时刻。";}
    else{st.className="status";st.textContent="已跳到 "+mm(t)+"（播放中）";}
  },600);
}
var q=document.getElementById("q");
q.addEventListener("input",function(){
  var k=q.value.trim().toLowerCase();
  document.querySelectorAll(".line").forEach(function(p){
    var hit=!k||p.dataset.txt.toLowerCase().indexOf(k)>=0;
    p.classList.toggle("hide",k&&!hit);p.classList.toggle("hit",!!k&&hit);
  });
  document.querySelectorAll(".segs").forEach(function(d){if(k)d.open=true;});
});
</script>
</body>
</html>'''


def esc(s):
    """HTML 属性/文本转义（保留中文原样）。"""
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--outline", default="")
    ap.add_argument("--out-dir", default="")
    ap.add_argument("--html-name", default="课程大纲.html")
    ap.add_argument("--md-name", default="课程大纲.md")
    ap.add_argument("--graphic-md-name", default="课程大纲图文.md", help="图文版 Markdown 文件名（每节插图+要点+全文折叠）")
    ap.add_argument("--interval", type=float, default=0, help="均匀帧步长秒（0=用 outline 里的 interval 或 20）")
    ap.add_argument("--video", default="", help="视频文件（默认取 <root>/video 下第一个 *.mp4）")
    args = ap.parse_args()

    root = os.path.abspath(args.root)
    out_dir = os.path.abspath(args.out_dir) if args.out_dir else root
    outline_path = args.outline or os.path.join(root, "outline.json")
    with open(outline_path, encoding="utf-8-sig") as f:
        outline = json.load(f)

    with open(os.path.join(root, "transcript.json"), encoding="utf-8") as f:
        segs = json.load(f)["segments"]

    interval = args.interval or outline.get("interval") or 20
    title = outline.get("title") or "课程大纲"
    meta = outline.get("meta") or ""
    bv_url = outline.get("bv_url") or ""
    ph = outline.get("search_placeholder") or "搜索文稿关键词…"
    modules = outline["modules"]

    for ch in modules:
        ch["segs"] = [s for s in segs if ch["start"] <= s["start"] < ch["end"]]
    covered = sum(len(ch["segs"]) for ch in modules)
    uncovered = [s for s in segs if not any(ch["start"] <= s["start"] < ch["end"] for ch in modules)]
    if uncovered:
        print("⚠ 覆盖检查：%d/%d 段文稿没落进任何模块（例如 t=%s）。检查模块 start/end 是否漏了区间。"
              % (len(uncovered), len(segs), ", ".join("%.1f" % s["start"] for s in uncovered[:8])))
        bad = [ch["title"] for ch in modules if not ch["segs"]]
        if bad:
            print("⚠ 这些模块没有任何文稿段落：", "；".join(bad))

    # 帧：u_0001.jpg -> t=0，步长 interval
    frames = []
    for p in sorted(glob.glob(os.path.join(root, "frames", "uniform", "u_*.jpg"))):
        m = re.search(r"u_(\d+)\.jpg$", p)
        if not m:
            continue
        t = (int(m.group(1)) - 1) * interval
        rel = os.path.relpath(p, out_dir).replace("\\", "/")
        frames.append((t, urllib.parse.quote(rel)))

    vpath = args.video
    if not vpath:
        cand = sorted(glob.glob(os.path.join(root, "video", "*.mp4"))) + sorted(glob.glob(os.path.join(root, "video", "*.webm")))
        vpath = cand[0] if cand else ""
    video_url = ""
    if vpath:
        video_url = urllib.parse.quote(os.path.relpath(os.path.abspath(vpath), out_dir).replace("\\", "/"))

    def point_html(t, text):
        return ('<li class="pt"><button class="ts" onclick="seek(%s)" title="跳到视频 %s 秒">▶ %s</button>'
                '<a class="jump" href="%s?t=%d" target="_blank" title="在B站打开这一时刻">↗</a>'
                '<span>%s</span></li>' % (t, t, fmt(t), bv_url, int(t), text))

    def seg_html(s):
        txt = esc(s["text"])
        return ('<p class="line" data-txt="%s"><button class="ts mini" onclick="seek(%.2f)">%s</button>'
                '<a class="jump" href="%s?t=%d" target="_blank">↗</a><span>%s</span></p>'
                % (txt, s["start"], fmt(s["start"]), bv_url, int(s["start"]), txt))

    mod_html = []
    for mi, ch in enumerate(modules):
        pts = "\n".join(point_html(t, x) for t, x in ch["points"])
        segs_html = "\n".join(seg_html(s) for s in ch["segs"])
        if frames:
            mid = (ch["start"] + ch["end"]) / 2
            best = min(frames, key=lambda f: abs(f[0] - mid))
            framebox = ('<div class="framebox"><img loading="lazy" src="%s" onclick="seek(%d)">'
                        '<div class="cap">画面 @ %s（点击跳转）</div></div>' % (best[1], best[0], fmt(best[0])))
        else:
            framebox = ""
        mod_html.append('''
<section class="mod" id="mod%d">
  <h2>%s <span class="rng">%s – %s</span></h2>
  <div class="modgrid">
    %s
    <ul class="pts">%s</ul>
  </div>
  <details open class="segs"><summary>本节完整文稿（%d 段）</summary>%s</details>
</section>''' % (mi, ch["title"], fmt(ch["start"]), fmt(ch["end"]), framebox, pts, len(ch["segs"]), segs_html))

    strip = "\n".join(
        '<figure class="cell"><img loading="lazy" src="%s" onclick="seek(%d)"><figcaption>%s</figcaption></figure>'
        % (u, t, fmt(t)) for t, u in frames)

    toc = "\n".join('<a href="#mod%d" onclick="seek(%s)">%s <span class="rng">%s</span></a>'
                    % (i, m["start"], m["title"], fmt(m["start"])) for i, m in enumerate(modules))

    html = (HTML_TEMPLATE
            .replace("__TITLE__", title)
            .replace("__META__", meta)
            .replace("__PH__", ph)
            .replace("__BV__", bv_url)
            .replace("__VIDEO__", video_url)
            .replace("__TOC__", toc)
            .replace("__STRIP__", strip)
            .replace("__MODS__", "\n".join(mod_html)))
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, args.html_name), "w", encoding="utf-8") as f:
        f.write(html)

    # ---------- Markdown ----------
    md = ["# %s" % title, "", "- %s" % meta, "- 视频：%s?t=0" % bv_url,
          "- 每条要点后括号为视频时间锚点，便于回看原文、提问溯源。",
          "- 配套文件：`transcript.txt`（完整带时间戳文稿）、`transcript.srt`（字幕）、`课程大纲.html`（视频+画面+文稿三合一核对页）。", ""]
    for ch in modules:
        md.append("## %s（%s–%s）" % (ch["title"], fmt(ch["start"]), fmt(ch["end"])))
        md.append("")
        for t, x in ch["points"]:
            md.append("- %s（%s）" % (x, fmt(t)))
        md.append("")
    summ = outline.get("summary")
    if summ:
        md.append("## %s" % summ.get("title", "附：总结"))
        md.append("")
        md.append(summ.get("text", ""))
    with open(os.path.join(out_dir, args.md_name), "w", encoding="utf-8") as f:
        f.write("\n".join(md))

    # ---------- Markdown 图文版（目录 + 每节画面 + 要点 + 全文折叠） ----------
    def link(t):
        return "[%s](%s?t=%d)" % (fmt(t), bv_url, int(t)) if bv_url else fmt(t)

    g = ["# %s" % title, "", "- %s" % meta, "- 视频：%s" % bv_url,
         "- 说明：时间码可点，直接打开B站该时刻；每节配 1 张章节中点画面（相对本文件的 `frames/uniform/` 路径，移动时连同作业目录一起移动）；全文文稿在折叠区（`<details>`，点开）。",
         "", "## 目录", ""]
    for i, ch in enumerate(modules):
        g.append("%d. [%s（%s–%s）](#mod-%d)" % (i + 1, ch["title"], fmt(ch["start"]), fmt(ch["end"]), i + 1))
    g.append("")
    for i, ch in enumerate(modules):
        g.append('<a id="mod-%d"></a>' % (i + 1))
        g.append("")
        g.append("## %s（%s–%s）" % (ch["title"], fmt(ch["start"]), fmt(ch["end"])))
        g.append("")
        if frames:
            mid = (ch["start"] + ch["end"]) / 2
            ft, furl = min(frames, key=lambda f: abs(f[0] - mid))
            g.append("![%s 画面 @ %s](%s)" % (ch["title"], fmt(ft), furl))
            g.append("")
            g.append("*画面 @ %s*" % link(ft))
            g.append("")
        g.append("**要点**")
        g.append("")
        for t, x in ch["points"]:
            g.append("- %s %s" % (link(t), x))
        g.append("")
        if ch["segs"]:
            g.append("<details>")
            g.append("<summary>本节完整文稿（%d 段，点开）</summary>" % len(ch["segs"]))
            g.append("")
            for s in ch["segs"]:
                g.append("- `%s` %s" % (fmt(s["start"]), s["text"]))
            g.append("")
            g.append("</details>")
            g.append("")
    if summ:
        g.append("## %s" % summ.get("title", "附：总结"))
        g.append("")
        g.append(summ.get("text", ""))
        g.append("")
    with open(os.path.join(out_dir, args.graphic_md_name), "w", encoding="utf-8") as f:
        f.write("\n".join(g))

    print("OK html=%s (%d bytes) md=%s graphic=%s modules=%d frames=%d"
          % (os.path.join(out_dir, args.html_name), len(html.encode("utf-8")),
             os.path.join(out_dir, args.md_name), os.path.join(out_dir, args.graphic_md_name), len(modules), len(frames)))


if __name__ == "__main__":
    main()
