r"""render_html.py -- 缩编稿 markdown → 自包含交互 HTML（双语提示词切换呈现）。

用法:
    python render_html.py <缩编稿.md> <输出.html> [--source-lang en] [--title 标题]

    <md>            最终定稿 markdown（缩编稿/中文缩编稿.md），审计正典，本脚本不改写其内容
    <out_html>      产出 HTML，约定落在同目录（缩编稿/中文缩编稿.html），
                    图片引用 assets/ 相对路径原样可用
    --source-lang   原文语言（en/zh），取自任务包 meta.json 的 source_lang 字段；
                    只影响页首说明与标题缺省值，不影响切换默认值——切换默认恒为原文
    --title         页面标题；缺省取 md 第一个一级标题，再缺省用输出文件名

机制（方针 B8 + references/presentation.md）:
    - md 里的"原文围栏 + 中文参考翻译围栏（```zh）"配对，渲染成带切换按钮的双语组件：
      默认显示原文，块内可切，页首一个「全部切换」总开关。
    - 其余围栏（代码 / 命令 / JSON / 无标记文本）按普通代码块渲染，不配翻译。
    - 严格配对校验不在这里——那是 verify_blocks.py 的职责（配对断裂它直接 FAIL）；
      本脚本只做宽容渲染：zh 围栏前面没有原文围栏时按普通代码块渲染并在 stdout 警告。
    - 自包含单文件：无外部 CDN、无网络请求，离线可开。
"""
import argparse
import re
import sys
from pathlib import Path

import markdown

PRE_RE = re.compile(r"<pre><code( class=\"language-[^\"]*\")?>.*?</code></pre>",
                    re.DOTALL)
LANG_RE = re.compile(r"<pre><code class=\"language-([^\"]*)\">")
CODE_INNER_RE = re.compile(r"<pre><code[^>]*>(.*?)</code></pre>", re.DOTALL)
H1_RE = re.compile(r"<h1[^>]*>(.*?)</h1>", re.DOTALL)

CSS = """
:root { --fg:#1f2328; --muted:#59636e; --border:#d1d9e0; --card:#f6f8fa; --accent:#0969da; }
* { box-sizing: border-box; }
body { margin: 0; background: #ffffff; color: var(--fg);
       font: 15px/1.75 -apple-system, "Segoe UI", "Microsoft YaHei", sans-serif; }
main { max-width: 860px; margin: 0 auto; padding: 24px 20px 80px; }
h1, h2, h3, h4 { line-height: 1.4; margin: 1.6em 0 0.6em; }
h1 { font-size: 1.6em; } h2 { font-size: 1.35em; border-bottom: 1px solid var(--border); padding-bottom: 6px; }
p { margin: 0.8em 0; }
img { max-width: 100%; }
table { border-collapse: collapse; margin: 1em 0; width: 100%; }
th, td { border: 1px solid var(--border); padding: 6px 10px; text-align: left; vertical-align: top; }
th { background: var(--card); }
blockquote { margin: 1em 0; padding: 2px 14px; color: var(--muted); border-left: 3px solid var(--border); }
a { color: var(--accent); }
code { font-family: ui-monospace, Consolas, "Courier New", monospace; font-size: 0.88em;
       background: var(--card); border-radius: 4px; padding: 1px 5px; }
pre { background: var(--card); border: 1px solid var(--border); border-radius: 8px;
      padding: 12px 14px; overflow-x: auto; }
pre code { background: none; padding: 0; white-space: pre-wrap; word-break: break-word; }
.topbar { position: sticky; top: 0; background: #ffffffee; backdrop-filter: blur(4px);
          border-bottom: 1px solid var(--border); z-index: 9; }
.topbar-inner { max-width: 860px; margin: 0 auto; padding: 10px 20px;
                display: flex; align-items: center; gap: 12px; justify-content: space-between; }
.topbar .meta { font-size: 13px; color: var(--muted); }
button { font: inherit; font-size: 13px; cursor: pointer; color: var(--fg);
         background: #ffffff; border: 1px solid var(--border); border-radius: 999px; padding: 4px 14px; }
button:hover { border-color: var(--accent); color: var(--accent); }
.bilingual { border: 1px solid var(--border); border-radius: 8px; margin: 1em 0; overflow: hidden; }
.bi-head { display: flex; align-items: center; justify-content: space-between;
           padding: 6px 12px; background: var(--card); border-bottom: 1px solid var(--border); }
.bi-label { font-size: 12px; color: var(--muted); }
.bi-switch { display: inline-flex; border: 1px solid var(--border); border-radius: 999px; overflow: hidden; }
.bi-switch button { border: none; border-radius: 0; padding: 3px 12px; }
.bi-switch button.on { background: var(--accent); color: #ffffff; }
.bilingual .bi-pane { margin: 0; }
.bilingual pre { border: none; border-radius: 0; margin: 0; }
.bilingual pre[data-pane="zh"] { background: #fffdf6; }
"""

JS = """
(function () {
  function setPane(box, which) {
    box.dataset.show = which;
    box.querySelectorAll('.bi-pane').forEach(function (p) {
      p.hidden = p.dataset.pane !== which;
    });
    box.querySelectorAll('.bi-switch button').forEach(function (b) {
      b.classList.toggle('on', b.dataset.pane === which);
    });
  }
  document.addEventListener('click', function (e) {
    var btn = e.target.closest('.bi-switch button');
    if (btn) { setPane(btn.closest('.bilingual'), btn.dataset.pane); return; }
    if (e.target.closest('#toggle-all')) {
      var boxes = document.querySelectorAll('.bilingual');
      if (!boxes.length) return;
      var to = boxes[0].dataset.show === 'src' ? 'zh' : 'src';
      boxes.forEach(function (b) { setPane(b, to); });
    }
  });
})();
"""


def _wrap_pair(src_html: str, zh_html: str, label: str) -> str:
    """把一对原文/翻译 <pre><code>…</code></pre> 片段包成双语切换组件。
    剥掉各自外层 <pre>（HTML 不允许 pre 嵌套，解析器会自动断开导致组件散架），
    只保留内层 <code> 放进 pane。内容字符一个不改。"""
    src_inner = CODE_INNER_RE.search(src_html)
    zh_inner = CODE_INNER_RE.search(zh_html)
    src_code = src_inner.group(1) if src_inner else src_html
    zh_code = zh_inner.group(1) if zh_inner else zh_html
    return (
        f'<div class="bilingual" data-show="src">'
        f'<div class="bi-head"><span class="bi-label">{label}</span>'
        f'<span class="bi-switch">'
        f'<button data-pane="src" class="on">原文</button>'
        f'<button data-pane="zh">中文翻译</button>'
        f'</span></div>'
        f'<pre class="bi-pane" data-pane="src"><code>{src_code}</code></pre>'
        f'<pre class="bi-pane" data-pane="zh" hidden><code>{zh_code}</code></pre>'
        f'</div>'
    )


def render(md_path: Path, out_path: Path, source_lang: str, title: str | None) -> int:
    text = md_path.read_text(encoding="utf-8")
    body = markdown.markdown(text, extensions=["fenced_code", "tables", "sane_lists"])

    # 逐段扫 <pre>：zh 围栏只与"紧邻的前一个 <pre> + 之间有「中文参考翻译」标记"配对
    # （与 references/presentation.md 的 md 契约一致；严格拦截归 verify_blocks.py）
    pairs = 0
    unpaired_zh = 0
    out, last_src, last_src_end = [], None, 0   # last_src = 尚未配走的原文 <pre> 片段及其终点
    pos = 0
    for m in PRE_RE.finditer(body):
        segment = body[pos:m.start()]     # 本围栏之前的文本（last_src 待配对时 = 配对间隙）
        pos = m.end()
        lang_m = LANG_RE.match(m.group(0))
        lang = lang_m.group(1).lower() if lang_m else ""
        if lang == "zh" and last_src is not None and "中文参考翻译" in segment:
            # 配对成功：剔除 md 层的「中文参考翻译：」标签段落（组件头已有同义说明，避免重复）
            segment = re.sub(r"<p[^>]*>\s*<strong[^>]*>\s*中文参考翻译[：:]?\s*</strong>\s*</p>\s*",
                             "", segment)
            out.append(segment)
            out.append(_wrap_pair(last_src, m.group(0),
                                  "提示词 · 原文与中文参考翻译"))
            last_src = None
            pairs += 1
        elif lang == "zh":
            out.append(segment)
            if last_src is not None:
                out.append(last_src)       # 原文块没等到带标记的翻译围栏，原样放行
                last_src = None
            out.append(m.group(0))
            unpaired_zh += 1
        else:
            out.append(segment)
            if last_src is not None:
                out.append(last_src)       # 上一原文块没等到翻译围栏，原样放行
            last_src = m.group(0)
            last_src_end = pos
    if last_src is not None:
        out.append(last_src)
    out.append(body[pos:])
    body = "".join(out)

    if not title:
        h1 = H1_RE.search(body)
        title = (re.sub(r"<[^>]+>", "", h1.group(1)).strip() if h1
                 else md_path.stem)
    lang_note = "原文语言：中文" if source_lang == "zh" else "原文语言：英文（提示词默认显示原文，可切中文翻译）"

    html = f"""<!DOCTYPE html>
<html lang="zh">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>{CSS}</style>
</head>
<body>
<div class="topbar"><div class="topbar-inner">
  <span class="meta">{lang_note}</span>
  <button id="toggle-all">全部切换</button>
</div></div>
<main>
{body}
</main>
<script>{JS}</script>
</body>
</html>
"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html, encoding="utf-8")
    print(f"done: {out_path}（双语组件 {pairs} 组，未配对 zh 围栏 {unpaired_zh} 个"
          f"{' —— 前面没有原文围栏，已按普通代码块渲染' if unpaired_zh else ''}，"
          f"source_lang={source_lang}）")
    return 1 if unpaired_zh else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("md", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--source-lang", default="en", choices=["en", "zh"])
    ap.add_argument("--title", default=None)
    args = ap.parse_args()
    if not args.md.is_file():
        sys.exit(f"文件不存在: {args.md}")
    sys.exit(render(args.md, args.out, args.source_lang, args.title))


if __name__ == "__main__":
    main()
