# -*- coding: utf-8 -*-
"""build_doc.py -- 把粗读稿打包成自包含 HTML 交付物（机制脚本）

用法:
    python build_doc.py <task_dir> <md_file> [output_html]

做什么:
  1. 解析粗读稿 markdown（标题/块/表格/图片/列表/粗体/围栏代码块）
  2. 图片（assets/*.png|svg）读出后 base64 内嵌 —— 单文件交付，无相对路径断链
  3. 数学公式渲染：内嵌 KaTeX（vendor/katex/dist，woff2 字体 base64
     内嵌进 CSS），渲染 $...$ 行内公式与 $$...$$ 块级公式 —— 离线可开，不依赖 CDN
  4. 输出移动端可读的 HTML（大字号、行距、表格边框、块间距、h1/h2/h3 三级标题）
  5. v3.0：渲染时同步产出 structure-report.json —— 每个 <p> 的源行号/字符数/角色标签，
     作为段落结构唯一真值源；verify_structure.py 直接读它做硬校验（不再自己模拟拼接）

不做什么:
  - 不改稿子内容（markdown 是唯一事实源，HTML 只是渲染）
  - 不联网（全部本地资源）
"""
import base64
import html as html_mod
import json
import os
import re
import sys

IMG_RE = re.compile(r"!\[([^\]]*)\]\(([^)]+)\)")
H1_RE = re.compile(r"^#\s+(.+?)\s*$")
H2_RE = re.compile(r"^##\s+(.+?)\s*$")
H3_RE = re.compile(r"^###\s+(.+?)\s*$")
H4_RE = re.compile(r"^####\s+(.+?)\s*$")
LI_RE = re.compile(r"^[-*]\s+(.*)$")
OLI_RE = re.compile(r"^\d+[.、]\s+(.*)$")
BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
# v3.0 角色标签：段首形如 "**定义**：" / "**走例**：" / "**Finding**：" / "警示："
ROLE_RE = re.compile(r"^\s*\*{0,2}(定义|走例|Finding|警示|反例|类比|机制|特征风险|分界线|好类比)\*{0,2}\s*[：:]")

KATEX_DIST = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "vendor", "katex", "dist",
)

KATEX_INIT_JS = """
document.addEventListener("DOMContentLoaded", function() {
  renderMathInElement(document.body, {
    delimiters: [
      {left: "$$", right: "$$", display: true},
      {left: "\\\\[", right: "\\\\]", display: true},
      {left: "$", right: "$", display: false},
      {left: "\\\\(", right: "\\\\)", display: false}
    ],
    throwOnError: false
  });
});
"""


def _katex_css() -> str:
    """读 katex.min.css，把引用的 woff2 字体内嵌为 data URI，丢弃 woff/ttf 回退。"""
    with open(os.path.join(KATEX_DIST, "katex.min.css"), encoding="utf-8") as f:
        css = f.read()

    def repl_woff2(m):
        fname = m.group(1)
        fpath = os.path.join(KATEX_DIST, "fonts", fname)
        with open(fpath, "rb") as fh:
            b64 = base64.b64encode(fh.read()).decode("ascii")
        return f"url(data:font/woff2;base64,{b64}) format('woff2')"

    css = re.sub(r"url\(fonts/([^)]+\.woff2)\) format\(.woff2.\)", repl_woff2, css)
    css = re.sub(r",url\(fonts/[^)]+\.woff\) format\(.woff.\)", "", css)
    css = re.sub(r",url\(fonts/[^)]+\.ttf\) format\(.truetype.\)", "", css)
    return css


def katex_head() -> str:
    """拼出内嵌 KaTeX 的 <style>+<script> 段；vendor 缺失时降级为空并提示。"""
    js_path = os.path.join(KATEX_DIST, "katex.min.js")
    ar_path = os.path.join(KATEX_DIST, "contrib", "auto-render.min.js")
    if not (os.path.isfile(js_path) and os.path.isfile(ar_path)):
        print("WARN: 未找到 vendor/katex/dist，公式将不做 LaTeX 渲染 "
              "（恢复方法：从 npm 包 katex 复制 dist/katex.min.js、dist/katex.min.css、"
              "dist/contrib/auto-render.min.js、dist/fonts/*.woff2 到 scripts/vendor/katex/dist/）")
        return ""
    with open(js_path, encoding="utf-8") as f:
        katex_js = f.read()
    with open(ar_path, encoding="utf-8") as f:
        autorender_js = f.read()
    return (
        "<style>\n" + _katex_css() + "\n"
        ".katex-display { margin: 14px 0; overflow-x: auto; overflow-y: hidden; }\n"
        "</style>\n"
        "<script>" + katex_js + "</script>\n"
        "<script>" + autorender_js + "</script>\n"
        "<script>" + KATEX_INIT_JS + "</script>"
    )

CSS = """
body { font-family: -apple-system, "PingFang SC", "Microsoft YaHei", sans-serif;
       max-width: 720px; margin: 0 auto; padding: 20px 18px 60px;
       font-size: 17px; line-height: 1.85; color: #1a1a1a; background: #fff; }
h1 { font-size: 24px; line-height: 1.4; margin: 18px 0 14px; }
h2 { font-size: 20px; margin: 34px 0 12px; padding-bottom: 6px;
     border-bottom: 2px solid #e5e5e5; }
h3 { font-size: 17px; margin: 26px 0 8px; color: #0b5394; }
h4 { font-size: 15px; margin: 18px 0 6px; color: #0b5394; font-weight: 600;
     padding-left: 8px; border-left: 3px solid #9dc3e6; }
hr { border: none; border-top: 1px solid #e5e5e5; margin: 24px 0; }
p { margin: 10px 0; }
.math-block { margin: 10px 0; }
table { border-collapse: collapse; width: 100%; margin: 14px 0; font-size: 15px; }
th, td { border: 1px solid #ccc; padding: 7px 10px; text-align: left; vertical-align: top; }
th { background: #f5f5f5; }
/* v3.2 窄屏宽表：仅 ≥4 列的 table.wide 转卡片式（每格带表头名）——
   三列速览卡等紧凑表保持原表格形态，避免被拆成"每格一块 + 空表头冒号"的假损坏 */
@media (max-width: 600px) {
  table.wide { display: block; width: 100%; }
  table.wide thead { display: none; }
  table.wide tbody, table.wide tr, table.wide td { display: block; width: 100%; }
  table.wide tr { border: 1px solid #ccc; margin-bottom: 12px; padding: 4px 0; }
  table.wide td { border: none; border-bottom: 1px dashed #e5e5e5; padding: 6px 10px; }
  table.wide td:last-child { border-bottom: none; }
  table.wide td::before { content: attr(data-label) "："; font-weight: 600; color: #0b5394; margin-right: 6px; }
}
img { max-width: 100%; height: auto; display: block; margin: 14px auto;
      border: 1px solid #e0e0e0; padding: 6px; box-sizing: border-box; }
ul, ol { padding-left: 24px; margin: 10px 0; }
li { margin: 6px 0; }
blockquote { border-left: 3px solid #ccc; margin: 12px 0; padding: 2px 14px; color: #555; }
code { background: #f4f4f4; padding: 1px 5px; border-radius: 3px; font-size: 0.9em; }
pre { background: #f7f7f9; border: 1px solid #e3e3e8; border-radius: 6px;
      padding: 12px 14px; overflow-x: auto; margin: 12px 0; line-height: 1.6; }
pre code { background: none; padding: 0; font-size: 14px; }
.meta { color: #888; font-size: 13px; margin-bottom: 22px; }
"""


def inline(text: str) -> str:
    """行内渲染：粗体、行内代码、转义。"""
    text = html_mod.escape(text)
    text = BOLD_RE.sub(r"<strong>\1</strong>", text)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    return text


def embed_image(path: str) -> str:
    with open(path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("ascii")
    mime = "image/svg+xml" if path.lower().endswith(".svg") else "image/png"
    return f"data:{mime};base64,{b64}"


def scan_sections(md_text: str) -> list:
    """v3.1：按 h2/h3/h4 切节，统计每个标题**直接下属**的内容量。
    遇到下一个标题即结算——拆成 h4 后，原 h3 变轻、每个 h4 各自也轻，
    正好对应"章节堆积拆小节"的验收口径。只算非空内容行，空行不计入。"""
    sections = []
    cur = None
    for i, raw in enumerate(md_text.splitlines(), start=1):
        s = raw.strip()
        m = re.match(r"^(#{2,4})\s+(.+?)\s*$", raw)
        if m:
            if cur:
                sections.append(cur)
            cur = {"line": i, "level": len(m.group(1)), "title": m.group(2),
                   "lines": 0, "chars": 0, "items": 0}
            continue
        if cur is None or not s or s.startswith("#"):
            continue
        cur["lines"] += 1
        cur["chars"] += len(s)
        if LI_RE.match(s) or OLI_RE.match(s):
            cur["items"] += 1
    if cur:
        sections.append(cur)
    return sections


def render(md_text: str, task_dir: str, md_dir: str, report: dict = None) -> str:
    """渲染 HTML；report 非 None 时同步填充段落结构清单（v3.0 单一真值源，
    v3.1 追加 sections —— 章节内容量统计，供机检做章节堆积硬校验）。"""
    out = []
    in_table = False
    para_buf = []
    para_start = None

    def flush_para():
        nonlocal para_start
        if para_buf:
            text = " ".join(para_buf)
            # v3.3：整段是 $$...$$ 的公式块不是叙述段落——输出 div 且不进段落报告。
            # 否则 >120 字符的公式会被"长段无角色标签"误杀（公式没有角色，也不该拆）。
            # v3.4：必须转义 HTML——公式里的 `i<t` 会被浏览器当成标签起点，
            # 文本节点被切断后 $$ 配对失败、KaTeX 整块不渲染（task-008 实测）。
            if text.startswith("$$") and text.rstrip().endswith("$$"):
                out.append(f'<div class="math-block">{html_mod.escape(text)}</div>')
            else:
                out.append(f"<p>{inline(text)}</p>")
                if report is not None:
                    m = ROLE_RE.match(text)
                    report["paragraphs"].append({
                        "line": para_start,
                        "chars": len(text),
                        "role": m.group(1) if m else None,
                        "text": text[:90],
                    })
            para_buf.clear()
            para_start = None

    def close_table():
        nonlocal in_table
        if in_table:
            out.append("</tbody></table>")
            in_table = False

    lines = md_text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i].rstrip()
        # 围栏代码块（公式呈现用：``` ... ```）
        if line.strip().startswith("```"):
            flush_para(); close_table()
            buf = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                buf.append(lines[i])
                i += 1
            i += 1  # 跳过闭合 ```
            out.append("<pre><code>" + html_mod.escape("\n".join(buf)) + "</code></pre>")
            continue
        # 表格
        if line.startswith("|") and i + 1 < len(lines) and re.match(r"^\|[\s:|-]+\|?\s*$", lines[i + 1]):
            flush_para()
            close_table()
            cells = [c.strip() for c in line.strip("|").split("|")]
            table_cls = ' class="wide"' if len(cells) >= 4 else ""  # v3.2：仅宽表卡片化
            out.append(f"<table{table_cls}><thead><tr>" + "".join(f"<th>{inline(c)}</th>" for c in cells) + "</tr></thead><tbody>")
            table_headers = cells  # v3.2：窄屏卡片式表格给每个 td 带表头名
            in_table = True
            i += 2
            continue
        if in_table:
            if line.startswith("|"):
                cells = [c.strip() for c in line.strip("|").split("|")]
                tds = "".join(
                    f'<td data-label="{html_mod.escape(table_headers[k] if k < len(table_headers) else "")}">{inline(c)}</td>'
                    for k, c in enumerate(cells)
                )
                out.append("<tr>" + tds + "</tr>")
                i += 1
                continue
            close_table()
        # 图片（相对 md 目录解析，兜底 task_dir/input/）
        m = IMG_RE.search(line)
        if m:
            flush_para()
            alt, ref = m.group(1), m.group(2)
            cand = os.path.join(md_dir, ref)
            if not os.path.isfile(cand):
                cand = os.path.join(task_dir, "input", ref)
            if os.path.isfile(cand):
                out.append(f'<img src="{embed_image(cand)}" alt="{html_mod.escape(alt)}">')
            else:
                out.append(f"<p><em>[图片缺失：{html_mod.escape(ref)}]</em></p>")
            i += 1
            continue
        # 标题
        m = H1_RE.match(line)
        if m:
            flush_para(); close_table()
            out.append(f"<h1>{inline(m.group(1))}</h1>")
            i += 1
            continue
        m = H2_RE.match(line)
        if m:
            flush_para(); close_table()
            out.append(f"<h2>{inline(m.group(1))}</h2>")
            i += 1
            continue
        m = H3_RE.match(line)
        if m:
            flush_para(); close_table()
            out.append(f"<h3>{inline(m.group(1))}</h3>")
            i += 1
            continue
        m = H4_RE.match(line)
        if m:
            flush_para(); close_table()
            out.append(f"<h4>{inline(m.group(1))}</h4>")
            i += 1
            continue
        # 列表（无序 -/* 与有序 N. 皆支持；各自聚合成 ul/ol，类型切换时闭合重开）
        m_u = LI_RE.match(line.strip())
        m_o = OLI_RE.match(line.strip())
        if m_u or m_o:
            flush_para()
            is_ordered = m_o is not None
            tag = "ol" if is_ordered else "ul"
            if not (out and out[-1].endswith(f"</{tag}>")):
                out.append(f"<{tag}>")
            out.append(f"<li>{inline((m_o or m_u).group(1))}</li>")
            i += 1
            # 连续列表项合并进同一列表，类型切换时闭合重开
            while i < len(lines):
                m2u = LI_RE.match(lines[i].strip())
                m2o = OLI_RE.match(lines[i].strip())
                if not m2u and not m2o:
                    break
                m2_ordered = m2o is not None
                if m2_ordered != is_ordered:
                    out.append(f"</{tag}>")
                    is_ordered = m2_ordered
                    tag = "ol" if is_ordered else "ul"
                    out.append(f"<{tag}>")
                out.append(f"<li>{inline((m2o or m2u).group(1))}</li>")
                i += 1
            out.append(f"</{tag}>")
            continue
        # 空行 / 普通段落
        if not line.strip():
            flush_para()
            i += 1
            continue
        if not para_buf:
            para_start = i + 1
        para_buf.append(line.strip())
        i += 1

    flush_para()
    close_table()
    if report is not None:
        report["sections"] = scan_sections(md_text)
    return "\n".join(out)


def main() -> int:
    if len(sys.argv) < 3:
        print("用法: python build_doc.py <task_dir> <md_file> [output_html]")
        return 1
    task_dir, md_path = os.path.abspath(sys.argv[1]), sys.argv[2]
    if not os.path.isfile(md_path):
        print(f"FAIL: 找不到 {md_path}")
        return 1
    md_dir = os.path.dirname(os.path.abspath(md_path))
    out_path = sys.argv[3] if len(sys.argv) > 3 else os.path.join(task_dir, "output", "skim-report.html")

    with open(md_path, encoding="utf-8") as f:
        md_text = f.read()
    meta_path = os.path.join(task_dir, "meta.json")
    meta = {}
    if os.path.isfile(meta_path):
        with open(meta_path, encoding="utf-8") as f:
            meta = json.load(f)

    report = {"paragraphs": []}
    body = render(md_text, task_dir, md_dir, report=report)
    katex = katex_head()
    title = "粗读文档"
    m = re.search(r"^#\s+(.+?)\s*$", md_text, re.MULTILINE)
    if m:
        title = m.group(1)
    meta_line = " / ".join(
        f"{k} {meta[k]}" for k in ("type", "page_count") if k in meta
    )

    html_doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html_mod.escape(title)}</title>
<style>{CSS}</style>
{katex}
</head>
<body>
<div class="meta">{html_mod.escape(meta_line)}</div>
{body}
</body>
</html>"""

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html_doc)
    report_path = os.path.join(os.path.dirname(out_path), "structure-report.json")
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    size_kb = os.path.getsize(out_path) // 1024
    imgs = len(IMG_RE.findall(md_text))
    print(f"OK: {out_path}（{size_kb} KB，内嵌图片 {imgs} 张，"
          f"KaTeX {'已内嵌' if katex else '未启用'}）")
    print(f"OK: {report_path}（{len(report['paragraphs'])} 段渲染实况，段落结构唯一真值源）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
