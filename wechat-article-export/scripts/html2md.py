#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Rebuild article.restored.md from article.html (lossless formulas).

Why: crawl.py converts MathJax SVG glyph paths back to LaTeX, which mangles
structural symbols (radical -> "sqrt", sub/sup swaps). The HTML keeps the
authoring LaTeX in every mjx-container's data-formula attribute, so rebuilding
from HTML is lossless where the SVG path walk is not.

Usage:
    python scripts/html2md.py <article_dir> [...]
    python scripts/html2md.py --root output
"""

import argparse
import pathlib
import re
import sys

try:
    from bs4 import BeautifulSoup, NavigableString, Tag
except ImportError:
    sys.exit("need beautifulsoup4: pip install beautifulsoup4 -i https://mirrors.aliyun.com/pypi/simple/")

HEADINGS = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6}
BLOCK = {"section", "div", "p", "ul", "ol", "li", "blockquote", "figure",
         "table", "thead", "tbody", "tr", "td", "th", "pre", "h1", "h2",
         "h3", "h4", "h5", "h6"}
SKIP = {"script", "style", "noscript"}


def hidden(el):
    st = (el.get("style") or "").replace(" ", "").lower()
    return "display:none" in st


def formula_of(el):
    """Return (latex, is_block) for a formula wrapper, else None."""
    fn = el.get("data-formula")
    if not fn:
        return None
    typ = (el.get("data-formula-type") or "").lower()
    disp = str(el.get("display")).lower()
    if not typ and not el.get("display"):
        inner = el.find(attrs={"data-formula-type": True}) or el.find(attrs={"display": True})
        if inner is not None:
            typ = (inner.get("data-formula-type") or "").lower()
            disp = str(inner.get("display")).lower()
    is_block = typ.startswith("block") or disp == "true"
    return fn.strip(), is_block


def inline_text(el):
    out = []
    for c in el.children:
        if isinstance(c, NavigableString):
            out.append(str(c))
        elif not isinstance(c, Tag):
            continue
        elif c.name in SKIP or hidden(c):
            continue
        elif c.name == "br":
            out.append("\n")
        elif c.name == "img":
            out.append("\n\n![图片](%s)\n\n" % (c.get("data-src") or c.get("src") or ""))
        else:
            f = formula_of(c)
            if f:
                latex, is_block = f
                out.append("\n\n$$%s$$\n\n" % latex if is_block else "$%s$" % latex)
            else:
                out.append(inline_text(c))
    return "".join(out)


def has_block_child(el):
    for c in el.children:
        if isinstance(c, Tag) and c.name in BLOCK and not formula_of(c):
            return True
    return False


def clean(text):
    text = text.replace("\xa0", " ").replace("\u200b", "")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    return text.strip()


def push_para(blocks, text, kind="p"):
    """Emit paragraphs; a paragraph that is exactly one formula becomes a block formula.

    WeChat wraps almost every formula in an inline <span data-formula>, so the
    display/inline distinction survives only as layout: a paragraph whose whole
    content is the formula is a display equation.
    """
    for para in text.split("\n\n"):
        p = clean(para)
        if not p:
            continue
        m = re.fullmatch(r"\$([^$\n]+)\$", p)
        if m:
            blocks.append(("formula", m.group(1).strip()))
        else:
            blocks.append((kind, p))


def walk(el, blocks, list_depth=0):
    buf = []

    def flush():
        t = clean("".join(buf))
        buf.clear()
        if t:
            push_para(blocks, t)

    for c in el.children:
        if isinstance(c, NavigableString):
            if str(c).strip():
                buf.append(str(c))
            continue
        if not isinstance(c, Tag) or c.name in SKIP or hidden(c):
            continue

        f = formula_of(c)
        if f:
            latex, is_block = f
            if is_block:
                flush()
                blocks.append(("formula", latex))
            else:
                buf.append("$%s$" % latex)
            continue

        name = c.name
        if name in HEADINGS:
            flush()
            t = clean(inline_text(c))
            if t:
                blocks.append(("h%d" % HEADINGS[name], t))
        elif name == "img":
            flush()
            src = c.get("data-src") or c.get("src") or ""
            if src:
                blocks.append(("img", src))
        elif name == "li":
            flush()
            t = clean(inline_text(c))
            if t:
                blocks.append(("li", t))
        elif name in ("ul", "ol"):
            flush()
            ordered = name == "ol"
            n = 0
            for li in c.find_all("li", recursive=False):
                n += 1
                t = clean(inline_text(li))
                if t:
                    marker = "%d. " % n if ordered else "- "
                    blocks.append(("li", marker + t, list_depth))
        elif name in ("p", "blockquote", "figure", "td"):
            if has_block_child(c):
                flush()
                walk(c, blocks, list_depth)
            else:
                flush()
                t = clean(inline_text(c))
                if t:
                    kind = "quote" if name == "blockquote" else "p"
                    push_para(blocks, t, kind)
        else:
            if has_block_child(c):
                flush()
                walk(c, blocks, list_depth + (1 if name == "section" else 0))
            else:
                t = clean(inline_text(c))
                if t:
                    buf.append(t if not buf else "\n" + t)

    flush()


def render(blocks):
    out = []
    for b in blocks:
        kind, text = b[0], b[1]
        if kind == "h1":
            out.append("# " + text)
        elif kind == "h2":
            out.append("## " + text)
        elif kind == "h3":
            out.append("### " + text)
        elif kind.startswith("h"):
            out.append("#### " + text)
        elif kind == "formula":
            out.append("$$\n%s\n$$" % text)
        elif kind == "img":
            out.append("![图片](%s)" % text)
        elif kind == "li":
            depth = b[2] if len(b) > 2 else 0
            out.append("  " * depth + text)
        elif kind == "quote":
            out.append("> " + text.replace("\n", "\n> "))
        else:
            out.append(text)
    return "\n\n".join(out)


def dedupe(blocks):
    out = []
    for b in blocks:
        if out and out[-1][0] == b[0] and out[-1][1] == b[1]:
            continue
        out.append(b)
    return out


def front_matter(md_path):
    if not md_path.exists():
        return ""
    t = md_path.read_text(encoding="utf-8")
    m = re.match(r"^---\n.*?\n---\n", t, re.S)
    return m.group(0) if m else ""


def article_title(soup, md_path):
    """WeChat puts the title outside #js_content, so it must be fetched separately."""
    for sel in ({"class": "rich_media_title"}, {"id": "activity-name"}, {"class": "rich_media_title_wrp"}):
        el = soup.find(attrs=sel)
        if el and el.get_text(strip=True):
            return el.get_text(" ", strip=True)
    if md_path.exists():
        m = re.search(r"^# (.+)$", md_path.read_text(encoding="utf-8"), re.M)
        if m:
            return m.group(1).strip()
    return ""


def convert(article_dir):
    d = pathlib.Path(article_dir)
    html_path = d / "article.html"
    md_path = d / "article.md"
    if not html_path.exists():
        return None
    soup = BeautifulSoup(html_path.read_text(encoding="utf-8"), "html.parser")
    body = soup.find(id="js_content")
    if body is None:
        return None
    blocks = []
    walk(body, blocks)
    blocks = dedupe(blocks)
    title = article_title(soup, md_path)
    body_md = render(blocks)
    if title and not body_md.lstrip().startswith("# "):
        body_md = "# " + title + "\n\n" + body_md
    out_path = d / "article.restored.md"
    out_path.write_text(front_matter(md_path) + body_md + "\n", encoding="utf-8")
    n_formula = sum(1 for b in blocks if b[0] == "formula")
    n_inline = len(re.findall(r"(?<!\$)\$[^$\n]+\$(?!\$)", body_md))
    return {
        "dir": d.name,
        "blocks": len(blocks),
        "block_formula": n_formula,
        "inline_formula": n_inline,
        "sqrt_broken": body_md.count("\u221a"),
        "bytes": len(body_md.encode("utf-8")),
        "out": str(out_path),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dirs", nargs="*")
    ap.add_argument("--root", help="convert every */article.html under this root")
    args = ap.parse_args()

    targets = [pathlib.Path(p) for p in args.dirs]
    if args.root:
        targets += [p.parent for p in pathlib.Path(args.root).rglob("article.html")]
    if not targets:
        sys.exit("no target given")

    for t in targets:
        r = convert(t)
        if r:
            print("%-46s blocks=%4d  $$=%3d  $=%4d  broken_sqrt=%3d  %6d B" % (
                r["dir"][:46], r["blocks"], r["block_formula"],
                r["inline_formula"], r["sqrt_broken"], r["bytes"]))


if __name__ == "__main__":
    main()
