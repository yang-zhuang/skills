#!/usr/bin/env python3
"""抓取微信公众号文章，导出 Markdown / HTML 版本，公式可选转成 LaTeX。"""

import argparse
import html as html_lib
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

import requests
from bs4 import BeautifulSoup, NavigableString, Tag

sys.path.insert(0, str(Path(__file__).resolve().parent))
from svg_to_latex import svg_to_latex  # noqa: E402

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
BASE_HEADERS = {"User-Agent": USER_AGENT, "Accept-Language": "zh-CN,zh;q=0.9"}
REFERER = "https://mp.weixin.qq.com/"
BEIJING = timezone(timedelta(hours=8))

SKIP_TAGS = {"script", "style", "noscript", "iframe"}
HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
SVG_SHAPE_TAGS = {
    "g", "path", "rect", "circle", "line", "polyline", "polygon",
    "defs", "clippath", "lineargradient", "use", "text", "tspan",
}
EXT_BY_MIME = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/gif": ".gif",
    "image/webp": ".webp",
    "image/svg+xml": ".svg",
}
CLEAN_HTML_CSS = """
body { font-family: -apple-system, "Segoe UI", "Microsoft YaHei", sans-serif;
       line-height: 1.8; color: #222; max-width: 860px; margin: 40px auto; padding: 0 20px; }
h1 { font-size: 26px; line-height: 1.4; }
.meta { color: #666; font-size: 14px; border-bottom: 1px solid #eee;
        padding-bottom: 12px; margin-bottom: 28px; }
.meta p { margin: 4px 0; }
img, svg { max-width: 100%; height: auto; }
blockquote { border-left: 4px solid #ddd; margin: 16px 0; padding: 8px 16px;
             color: #555; background: #fafafa; }
pre { background: #f6f6f6; padding: 12px; overflow: auto; }
a { color: #1677ff; }
"""


def now_text():
    return datetime.now(BEIJING).strftime("%Y-%m-%d %H:%M:%S")


def read_urls(path):
    urls = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            urls.append(line)
    return urls


def canonical_url(url):
    """同一篇文章可能带不同查询参数，去参数后作为去重键。"""
    parts = urlsplit(url.strip())
    path = parts.path.rstrip("/")
    return f"{parts.scheme.lower()}://{parts.netloc.lower()}{path}"


def safe_component(value, fallback="unknown"):
    text = re.sub(r'[\\/:*?"<>|\r\n\t]+', "-", (value or "").strip())
    text = re.sub(r"\s+", " ", text).strip(" .-")
    return text[:80] or fallback


def article_dir_name(title, published, crawled, account, month, used):
    """生成 公众号/月份/日期_标题 三段路径，并保证同批次内不重名。"""
    date_text = published[:10] if re.match(r"^\d{4}-\d{2}-\d{2}", published or "") else crawled[:10]
    slug = safe_component(title, "article")
    slug = re.sub(r"[^A-Za-z0-9\u4e00-\u9fff]+", "-", slug).strip("-")[:60].strip("-") or "article"
    base = f"{date_text}_{slug}"
    name = base
    number = 2
    while (safe_component(account, "unknown"), month, name) in used:
        name = f"{base}-{number}"
        number += 1
    used.add((safe_component(account, "unknown"), month, name))
    return f"{safe_component(account, 'unknown')}/{month}/{name}"


def clean_ws(value):
    return re.sub(r"[ \t\r\n\f\v]+", " ", value)


def fetch_html(session, url, retries):
    last_error = None
    for attempt in range(retries + 1):
        try:
            resp = session.get(url, timeout=45)
            resp.raise_for_status()
            resp.encoding = "utf-8"
            return resp.text
        except Exception as exc:
            last_error = exc
            if attempt < retries:
                time.sleep(2 ** attempt)
    raise RuntimeError(f"抓取失败（重试 {retries} 次）：{last_error}")


def node_text(soup, selector):
    node = soup.select_one(selector)
    return node.get_text(" ", strip=True) if node else ""


def parse_article(html, url):
    soup = BeautifulSoup(html, "html.parser")
    content = soup.select_one("#js_content")
    if content is None:
        raise ValueError("页面没有正文（#js_content），可能是验证页或文章已删除")

    title = node_text(soup, "#activity-name") or node_text(soup, "h1")
    account = node_text(soup, "#js_name")
    author = node_text(soup, "#js_author_name") or account
    published = ""
    match = re.search(r'(?:var\s+ct\s*=\s*["\x27]?|"ct"\s*:\s*["\x27]?)(\d{10})', html)
    if match:
        published = datetime.fromtimestamp(int(match.group(1)), BEIJING).strftime(
            "%Y-%m-%d %H:%M:%S"
        )
    return {
        "title": title,
        "account": account,
        "author": author,
        "published": published,
        "content_node": content,
    }


class ImageSaver:
    """下载正文图片，返回 Markdown 里使用的相对路径。"""

    def __init__(self, session, out_dir, rel_dir, enabled=True):
        self.session = session
        self.out_dir = out_dir
        self.rel_dir = rel_dir
        self.enabled = enabled
        self.count = 0
        self.failed = 0
        self.svg_count = 0
        self.sources = {}
        self.display = {}

    def __call__(self, src, alt="", fmt=""):
        self.count += 1
        if not self.enabled or not src.startswith(("http://", "https://")):
            return src

        name = f"img_{self.count:03d}"
        ext = self._guess_ext(fmt, src)
        path = self.out_dir / (name + ext)
        try:
            resp = self.session.get(src, headers={"Referer": REFERER}, timeout=40)
            resp.raise_for_status()
            ctype = resp.headers.get("Content-Type", "").split(";")[0].strip().lower()
            real_ext = EXT_BY_MIME.get(ctype, ext)
            if real_ext != ext:
                path = self.out_dir / (name + real_ext)
            path.write_bytes(resp.content)
            rel = f"{self.rel_dir}/{path.name}"
            self.sources[src] = rel
            return rel
        except Exception as exc:
            self.failed += 1
            print(f"    图片下载失败，保留原链接：{src[:80]}（{exc}）")
            return src

    @staticmethod
    def _guess_ext(fmt, src):
        candidates = [fmt.lower()]
        wx_fmt = re.search(r"wx_fmt=([a-zA-Z0-9]+)", src)
        if wx_fmt:
            candidates.insert(0, wx_fmt.group(1).lower())
        candidates.append(Path(src.split("?", 1)[0]).suffix.lstrip(".").lower())
        for item in candidates:
            if item in ("jpg", "jpeg"):
                return ".jpg"
            if item in ("png", "gif", "webp", "svg"):
                return "." + item
        return ".jpg"

    def save_svg(self, node):
        """把 MathJax 公式 SVG 存成本地文件，返回 Markdown 可用的相对路径。"""
        if not self.enabled:
            return ""
        self.svg_count += 1
        name = f"formula_{self.svg_count:03d}.svg"
        path = self.out_dir / name
        try:
            # HTML 解析器会把 viewBox 写成小写；独立 SVG（含嵌套 svg）必须改回正确大小写
            dup = BeautifulSoup(str(node), "html.parser")
            for tag in dup.find_all("svg"):
                tag.attrs.pop("style", None)
                tag_viewbox = tag.attrs.pop("viewbox", None)
                if tag_viewbox:
                    tag["viewBox"] = tag_viewbox
            root = dup.svg
            root["xmlns"] = "http://www.w3.org/2000/svg"
            viewbox = root.get("viewBox", "")
            numbers = [
                float(x) for x in re.sub(r"[,\s]+", " ", viewbox or "").split()
            ]
            is_display = False
            if len(numbers) == 4 and numbers[2] > 0 and numbers[3] > 0:
                width, height = numbers[2], numbers[3]
                is_display = width / height >= 5 or width >= 6000
                if width / height >= 5:
                    pixel_w = min(720, max(160, int(width / 20)))
                    pixel_h = max(12, round(pixel_w * height / width))
                else:
                    pixel_h = 24
                    pixel_w = max(12, round(pixel_h * width / height))
                root["width"] = str(pixel_w)
                root["height"] = str(pixel_h)
            xml = '<?xml version="1.0" encoding="UTF-8"?>\n' + str(root)
            path.write_text(xml, encoding="utf-8")
            rel = f"{self.rel_dir}/{name}"
            self.display[rel] = is_display
            return rel
        except Exception as exc:
            print(f"    公式保存失败，已跳过：{exc}")
            return ""


def wrap_inline(inner, marker):
    """加粗/斜体等标记时保留标签外面的空格。"""
    left = inner[: len(inner) - len(inner.lstrip())]
    right = inner[len(inner.rstrip()):]
    body = inner.strip()
    return left + marker + body + marker + right if body else inner


def render_list(node, ordered, save_image):
    lines = []
    number = 0
    for li in node.find_all("li", recursive=False):
        number += 1
        raw = "".join(render(child, save_image) for child in li.children)
        item = re.sub(r"\s*\n\s*", " ", raw).strip()
        if item:
            lines.append(f"{number}. {item}" if ordered else f"- {item}")
    return ("\n\n" + "\n".join(lines) + "\n\n") if lines else ""


def render_table(node, save_image):
    rows = []
    for tr in node.find_all("tr"):
        cells = []
        for cell in tr.find_all(["td", "th"], recursive=False):
            cells.append(re.sub(r"\s*\n\s*", " ", render(cell, save_image)).strip())
        rows.append(cells)
    if not rows:
        return ""
    width = max(len(row) for row in rows)
    rows = [row + [""] * (width - len(row)) for row in rows]
    lines = [
        "| " + " | ".join(rows[0]) + " |",
        "| " + " | ".join(["---"] * width) + " |",
    ]
    lines += ["| " + " | ".join(row) + " |" for row in rows[1:]]
    return "\n\n" + "\n".join(lines) + "\n\n"


def render(node, save_image):
    if isinstance(node, NavigableString):
        return clean_ws(str(node))
    if not isinstance(node, Tag):
        return ""

    name = node.name.lower()
    if name in SKIP_TAGS:
        return ""
    if name == "svg":
        text = "".join(
            item.get_text("", strip=True) for item in node.find_all("text")
        )
        if not node.find("path"):
            return text
        image = save_image.save_svg(node)
        return f"![公式]({image})" if image else ""
    if name in SVG_SHAPE_TAGS:
        return ""
    if name == "br":
        return "\n"
    if name == "img":
        src = node.get("data-src") or node.get("src") or ""
        alt = node.get("alt") or ""
        if not src:
            return ""
        rel = save_image(src, alt, node.get("data-type") or "")
        return f"![{alt or '图片'}]({rel})"
    if name in ("ul", "ol"):
        return render_list(node, name == "ol", save_image)
    if name == "table":
        return render_table(node, save_image)

    inner = "".join(render(child, save_image) for child in node.children)
    if name in HEADINGS:
        return f"\n\n{'#' * int(name[1])} {inner.strip()}\n\n"
    if name == "p":
        return f"\n\n{inner.strip()}\n\n"
    if name in ("div", "section", "article", "main"):
        return f"\n{inner.strip()}\n"
    if name == "blockquote":
        lines = [line.strip() for line in inner.split("\n") if line.strip()]
        return "\n\n" + "\n".join("> " + line for line in lines) + "\n\n"
    if name in ("strong", "b"):
        return wrap_inline(inner, "**")
    if name in ("em", "i"):
        return wrap_inline(inner, "*")
    if name == "a":
        href = (node.get("href") or "").strip()
        body = inner.strip()
        return f"[{body}]({href})" if href and body else inner
    if name == "code":
        return wrap_inline(inner, "`")
    if name == "pre":
        return "\n\n```\n" + inner.strip() + "\n```\n\n"
    if name == "hr":
        return "\n\n---\n\n"
    return inner


def to_markdown(content_node, save_image):
    raw = "".join(render(child, save_image) for child in content_node.children)
    raw = raw.replace("\xa0", " ")
    raw = re.sub(r"[ \t]+\n", "\n", raw)
    raw = re.sub(r"\n{3,}", "\n\n", raw)
    return raw.strip() + "\n"


def fix_svg_viewbox(soup):
    """HTML 解析器会小写 viewBox，独立查看时必须改回正确大小写。"""
    for tag in soup.find_all("svg"):
        viewbox = tag.attrs.pop("viewbox", None)
        if viewbox:
            tag["viewBox"] = viewbox


def unhide_content(soup):
    """微信正文根节点带 visibility:hidden / opacity:0，靠 JS 展开；本地页要去掉。"""
    for tag in soup.find_all(style=True):
        kept = []
        for part in tag["style"].split(";"):
            declaration = part.strip()
            if not declaration:
                continue
            name, _, value = declaration.partition(":")
            key, val = name.strip().lower(), value.strip().lower()
            if key == "visibility" and val == "hidden":
                continue
            if key == "opacity" and val in ("0", "0.0"):
                continue
            kept.append(declaration)
        tag["style"] = "; ".join(kept)


def build_clean_html(meta, url, crawled, saver):
    """生成一份干净、自包含的网页版，保留原文排版与内联公式。"""
    soup = BeautifulSoup(str(meta["content_node"]), "html.parser")
    unhide_content(soup)
    fix_svg_viewbox(soup)
    for tag in soup.find_all(["script", "style", "noscript"]):
        tag.decompose()
    for image in soup.find_all("img"):
        src = image.get("data-src") or image.get("src") or ""
        rel = saver.sources.get(src)
        if rel:
            image["src"] = rel
        elif image.get("data-src"):
            image["src"] = image["data-src"]
        image.attrs.pop("data-src", None)

    title = html_lib.escape(meta["title"])
    account = html_lib.escape(meta["account"])
    author = html_lib.escape(meta["author"])
    published = html_lib.escape(meta["published"])
    crawled_text = html_lib.escape(crawled)
    source = html_lib.escape(url, quote=True)
    content = str(soup)
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>{CLEAN_HTML_CSS}</style>
</head>
<body>
<div class="meta">
<h1>{title}</h1>
<p>公众号：{account} ｜ 作者：{author} ｜ 发布时间：{published}</p>
<p>原文：<a href="{source}">{source}</a> ｜ 抓取时间：{crawled_text}</p>
</div>
<div id="content">
{content}
</div>
</body>
</html>
"""


FORMULA_REF = re.compile(r"(\*\*)?!\[公式\]\(([^)]+)\)(\*\*)?")


def replace_formulas_with_latex(text, saver, article_dir):
    """把 Markdown 里的公式图链接换成 LaTeX；重建失败的保留原图。"""
    stats = {"converted": 0, "failed": 0}

    def replace(match):
        rel = match.group(2)
        svg_path = (article_dir / rel).resolve()
        if not svg_path.exists():
            stats["failed"] += 1
            return match.group(0)
        latex = svg_to_latex(svg_path.read_text(encoding="utf-8"))
        if not latex:
            stats["failed"] += 1
            return match.group(0)
        stats["converted"] += 1

        line_start = text.rfind("\n", 0, match.start()) + 1
        line_end = text.find("\n", match.end())
        if line_end == -1:
            line_end = len(text)
        alone = text[line_start:line_end].strip() == match.group(0)
        if alone and saver.display.get(rel, False):
            return "\n$$\n" + latex + "\n$$\n"
        return (match.group(1) or "") + "$" + latex + "$" + (match.group(3) or "")

    text = FORMULA_REF.sub(replace, text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text, stats


def build_parser():
    parser = argparse.ArgumentParser(
        description="抓取微信公众号文章，导出 Markdown / HTML 版本，公式可转 LaTeX"
    )
    parser.add_argument("urls", nargs="*", help="文章链接；不填则读取 urls.txt")
    parser.add_argument("--urls-file", default="urls.txt", help="链接列表文件（默认 urls.txt）")
    parser.add_argument("--output", default="output", help="输出目录（默认 output）")
    parser.add_argument("--delay", type=float, default=1.5, help="每篇之间的等待秒数（默认 1.5）")
    parser.add_argument("--retries", type=int, default=2, help="失败重试次数（默认 2）")
    parser.add_argument("--refresh", action="store_true",
                        help="已抓过的文章也重新抓取并覆盖；默认跳过，且保留 PDF")
    parser.add_argument("--no-images", action="store_true", help="不下载图片，保留远程链接")
    parser.add_argument("--formats", default="md,html", help="导出格式，逗号分隔：md,html（默认两者都导出）")
    parser.add_argument("--formula", choices=("latex", "svg"), default="latex",
                        help="Markdown 里的公式形式：latex（默认）或 svg 图片")
    parser.add_argument("--save-html", action="store_true",
                        help="兼容旧参数，等价于 --formats md,html")
    parser.add_argument("--save-raw-html", action="store_true", help="同时保存微信原始页面源码（文件较大）")
    return parser


def load_catalog(path):
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data.get("articles", [])
    except Exception as exc:
        print(f"警告：读取已有 index.json 失败，将重建索引：{exc}")
        return []


def record_current(record, out):
    """旧版 articles/ 布局的索引项不算有效，避免跳过迁移。"""
    rel_dir = record.get("dir")
    if not rel_dir or record.get("status") != "ok":
        return False
    article_dir = out / rel_dir
    if not article_dir.is_dir():
        return False
    md = record.get("file") or f"{rel_dir}/article.md"
    return (out / md).is_file()


def clear_generated_images(image_dir):
    if not image_dir.is_dir():
        return
    for path in image_dir.iterdir():
        if path.is_file() and (path.name.startswith("img_") or path.name.startswith("formula_")):
            path.unlink()


def main(argv=None):
    args = build_parser().parse_args(argv)
    formats = {item.strip() for item in args.formats.split(",") if item.strip()}
    if args.save_html:
        formats.add("html")
    invalid = formats - {"md", "html"}
    if invalid or not formats:
        print(f"不支持的导出格式：{sorted(invalid) or '空'}；可选 md、html")
        return 1
    base = Path(__file__).resolve().parent.parent
    urls = args.urls or read_urls(base / args.urls_file)
    if not urls:
        print("没有找到要抓取的链接")
        return 1

    out = Path(args.output)
    if not out.is_absolute():
        out = base / out
    out.mkdir(parents=True, exist_ok=True)

    catalog = load_catalog(out / "index.json")
    by_url = {}
    used_dirs = set()
    for pos, record in enumerate(catalog):
        key = canonical_url(record.get("source", ""))
        if key and record_current(record, out):
            by_url[key] = pos
        rel_dir = record.get("dir")
        if rel_dir and record.get("status") == "ok":
            parts = Path(rel_dir).parts
            if len(parts) == 3:
                used_dirs.add(parts)

    session = requests.Session()
    session.headers.update(BASE_HEADERS)
    stats = {"requested": len(urls), "fetched": 0, "skipped": 0, "refreshed": 0, "failed": 0}
    seen = set()

    for index, url in enumerate(urls, 1):
        key = canonical_url(url)
        if key in seen:
            print(f"[{index}/{len(urls)}] 跳过（本次重复）：{url}")
            stats["skipped"] += 1
            continue
        seen.add(key)

        existing_pos = by_url.get(key)
        if existing_pos is not None and not args.refresh:
            record = catalog[existing_pos]
            print(f"[{index}/{len(urls)}] 跳过（已抓取）：{url} → {record['dir']}")
            stats["skipped"] += 1
            continue

        if index > 1 and args.delay > 0:
            time.sleep(args.delay)
        action = "重抓" if existing_pos is not None else "抓取"
        print(f"[{index}/{len(urls)}] {action} {url}")
        item = {"source": url, "status": "ok", "error": ""}
        try:
            html = fetch_html(session, url, args.retries)
            meta = parse_article(html, url)
            published = meta["published"]
            crawled = now_text()
            date_text = published[:10] if re.match(r"^\d{4}-\d{2}-\d{2}", published) else crawled[:10]
            month = date_text[:7]
            old = catalog[existing_pos] if existing_pos is not None else None
            if old and record_current(old, out):
                dir_rel = old["dir"]
                used_dirs.add(tuple(Path(dir_rel).parts))
            else:
                dir_rel = article_dir_name(
                    meta["title"], published, crawled, meta["account"], month, used_dirs
                )
            article_dir = out / dir_rel
            article_dir.mkdir(parents=True, exist_ok=True)
            image_dir = article_dir / "images"
            image_dir.mkdir(parents=True, exist_ok=True)
            if args.refresh and not args.no_images:
                clear_generated_images(image_dir)

            saver = ImageSaver(session, image_dir, "images", enabled=not args.no_images)
            body = to_markdown(meta["content_node"], saver)
            words = len(re.sub(r"\s+", "", body))

            front_matter = [
                "---",
                "title: " + json.dumps(meta["title"], ensure_ascii=False),
                "account: " + json.dumps(meta["account"], ensure_ascii=False),
                "author: " + json.dumps(meta["author"], ensure_ascii=False),
                "published: " + json.dumps(meta["published"], ensure_ascii=False),
                "source: " + json.dumps(url, ensure_ascii=False),
                "crawled: " + json.dumps(crawled, ensure_ascii=False),
                "---",
                "",
                "# " + meta["title"],
                "",
            ]
            md_rel = f"{dir_rel}/article.md"
            html_rel = f"{dir_rel}/article.html"
            latex_stats = {"converted": 0, "failed": 0}
            if "md" in formats:
                md_body = body
                if args.formula == "latex":
                    md_body, latex_stats = replace_formulas_with_latex(body, saver, article_dir)
                (article_dir / "article.md").write_text(
                    "\n".join(front_matter) + md_body, encoding="utf-8"
                )
            elif old and old.get("file"):
                md_rel = old["file"]
            if "html" in formats:
                (article_dir / "article.html").write_text(
                    build_clean_html(meta, url, crawled, saver), encoding="utf-8"
                )
            elif old and old.get("html_file"):
                html_rel = old["html_file"]
            if args.save_raw_html:
                (article_dir / "article.raw.html").write_text(html, encoding="utf-8")

            item.update({
                "title": meta["title"],
                "account": meta["account"],
                "author": meta["author"],
                "published": published,
                "crawled": crawled,
                "dir": dir_rel,
                "file": md_rel if "md" in formats or (old and old.get("file")) else "",
                "html_file": html_rel if "html" in formats or (old and old.get("html_file")) else "",
                "words": words,
                "images": saver.count,
                "images_failed": saver.failed,
                "formulas": saver.svg_count,
                "latex_converted": latex_stats["converted"],
                "latex_failed": latex_stats["failed"],
            })
            if existing_pos is not None:
                catalog[existing_pos] = item
                stats["refreshed"] += 1
            else:
                catalog.append(item)
                by_url[key] = len(catalog) - 1
            stats["fetched"] += 1
            print(
                f"    完成：{meta['title'][:50]}（正文 {words} 字，图片 {saver.count} 张，"
                f"公式 {saver.svg_count} 个，转 LaTeX {latex_stats['converted']} 个）"
            )
        except Exception as exc:
            if existing_pos is not None and catalog[existing_pos].get("status") == "ok":
                print(f"    失败：{exc}（保留原有文件与索引）")
            else:
                item["status"] = "failed"
                item["error"] = str(exc)
                if existing_pos is not None:
                    catalog[existing_pos] = item
                else:
                    catalog.append(item)
                    by_url[key] = len(catalog) - 1
            stats["failed"] += 1
            print(f"    失败：{exc}")

    ok_count = sum(1 for record in catalog if record.get("status") == "ok")
    index_data = {
        "crawled_at": now_text(),
        "total": len(catalog),
        "succeeded": ok_count,
        "failed": len(catalog) - ok_count,
        "last_run": {
            "at": now_text(),
            "requested": stats["requested"],
            "fetched": stats["fetched"],
            "refreshed": stats["refreshed"],
            "skipped": stats["skipped"],
            "failed": stats["failed"],
        },
        "articles": catalog,
    }
    temp = out / "index.json.tmp"
    temp.write_text(
        json.dumps(index_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    os.replace(temp, out / "index.json")
    print(
        f"完成：索引共 {len(catalog)} 篇（成功 {ok_count}），本次抓取 {stats['fetched']}、"
        f"跳过 {stats['skipped']}、失败 {stats['failed']}；输出目录：{out}"
    )
    return 0 if stats["failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
