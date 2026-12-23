# -*- coding: utf-8 -*-
"""
平台适配器：llms.txt / _llms 索引 + .md 直出的文档站。

覆盖 4 个来源（配置见 SOURCES）：
- langchain / langgraph / deepagents：共用 docs.langchain.com 的
  /_llms/agent-runtime/build/python.txt 索引，按 URL 前缀筛出各框架页面。
  分类 = 索引里的 #### 标题（与官网侧边栏分组一一对应）；无 #### 的页面归 "Overview"。
- deepseek-harness：自带 llms.txt，链接是相对路径，拼站域名即为 .md 原文。
  分类 = 索引里每条链接的 description 标签（官网给的分类标签，如"入门"/"SDK"）。

官网机制：
1. 页面清单 = 索引文件里每行 "- [标题](url.md): 简介"。
2. 页面正文 = 该 .md 链接本身（markdown 原文，含官方 frontmatter，不改写）。
3. 目录结构 = 官网分类目录 + 剩余 URL 路径层级：
   docs/<source>/<NN_分类>/<去掉框架前缀和分类段后的路径>
   分类目录带两位序号，按官网出现顺序，打开文件夹即官网侧边栏结构。

输出：
  docs/<source>/<NN_分类>/...          纯官网 markdown 镜像（按官网分类分组）
  state/<source>.manifest.json          URL 主键的增量状态（每页 sha256 + 落盘路径 + category）
  state/<source>.INDEX.md               按官网分类分组的索引（链接相对 state/）

用法：
  python crawlers/llms_txt_docs.py langchain        [--force] [--workers 6]
  python crawlers/llms_txt_docs.py langgraph        [--force] [--workers 6]
  python crawlers/llms_txt_docs.py deepagents       [--force] [--workers 6]
  python crawlers/llms_txt_docs.py deepseek-harness [--force] [--workers 6]
"""

import argparse
import hashlib
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[3] / "资料" / "文档镜像"
STATE_DIR = ROOT / "state"

# 唯一权威配置：source -> 索引 URL、链接前缀（用于筛选与去路径）、相对链接的站域名、分类来源
# category_from: "heading" = 取 #### 标题；"description" = 取链接行末尾的简介标签
SOURCES = {
    "langchain": {
        "index_url": "https://docs.langchain.com/_llms/agent-runtime/build/python.txt",
        "link_prefix": "https://docs.langchain.com/oss/python/langchain/",
        "site_base": "",
        "category_from": "heading",
    },
    "langgraph": {
        "index_url": "https://docs.langchain.com/_llms/agent-runtime/build/python.txt",
        "link_prefix": "https://docs.langchain.com/oss/python/langgraph/",
        "site_base": "",
        "category_from": "heading",
    },
    "deepagents": {
        "index_url": "https://docs.langchain.com/_llms/agent-runtime/build/python.txt",
        "link_prefix": "https://docs.langchain.com/oss/python/deepagents/",
        "site_base": "",
        "category_from": "heading",
    },
    "deepseek-harness": {
        "index_url": "https://deepseek-harness.github.io/deepseek-harness/llms.txt",
        "link_prefix": "/deepseek-harness/",
        "site_base": "https://deepseek-harness.github.io",
        "category_from": "description",
    },
}

LINK_RE = re.compile(r"^- \[(.*?)\]\(([^)]+\.md)\)(?::\s*(.*))?$")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) agent-docs-mirror/1.0",
    "Cache-Control": "no-cache",
    "Pragma": "no-cache",
}


def fetch(url: str, retries: int = 4, timeout: int = 45) -> str | None:
    for attempt in range(1, retries + 1):
        try:
            r = requests.get(url, headers=HEADERS, timeout=timeout)
            if r.status_code == 200:
                r.encoding = "utf-8"
                return r.text
            print(f"    HTTP {r.status_code} (第 {attempt} 次尝试)")
        except requests.RequestException as e:
            print(f"    请求异常: {type(e).__name__} (第 {attempt} 次尝试)")
        if attempt < retries:
            time.sleep(2 * attempt)
    return None


def resolve_url(link: str, site_base: str) -> str:
    """把索引里的链接解析成可下载的绝对 URL。"""
    if link.startswith("http://") or link.startswith("https://"):
        return link
    return site_base + link


def slugify(text: str) -> str:
    """分类名转目录名：小写、空格/连字符->下划线、去掉其它标点。中文原样保留。"""
    text = text.strip().lower()
    text = re.sub(r"[\s/]+", "_", text)
    text = re.sub(r"[^\w\u4e00-\u9fff-]", "", text)
    return text.strip("_") or "misc"


def fetch_page_list(cfg: dict) -> list[dict]:
    text = fetch(cfg["index_url"])
    if text is None:
        sys.exit(f"FATAL: 无法获取索引 {cfg['index_url']}")

    raw = []
    seen = set()
    heading4 = None
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("#"):
            if cfg["category_from"] == "heading":
                # 进入新的一级区块（### xxx）时重置四级分类，避免跨框架污染
                if s.startswith("### ") and not s.startswith("####"):
                    heading4 = None
                # 只取恰好四级标题（#### xxx），排除 #####/###### 等更深层级
                elif s.startswith("#### ") and not s.startswith("#####"):
                    heading4 = s[5:].strip()
            continue
        m = LINK_RE.match(s)
        if not m:
            continue
        title, link, desc = m.group(1), m.group(2), (m.group(3) or "")
        if not link.startswith(cfg["link_prefix"]):
            continue
        url = resolve_url(link, cfg["site_base"])
        if url in seen:
            continue
        seen.add(url)

        if cfg["category_from"] == "heading":
            category = heading4 or "Overview"
        else:
            category = desc or "其它"
        rel_path = link[len(cfg["link_prefix"]):]
        raw.append({
            "title": title,
            "url": url,
            "description": desc,
            "path": rel_path,
            "category": category,
        })

    if not raw:
        sys.exit("FATAL: 索引里没有解析到 .md 页面链接，站点格式可能已变化")

    # 分类按官网首次出现顺序编号；序号写进目录名，打开文件夹即官网顺序
    cat_order = {}
    for page in raw:
        if page["category"] not in cat_order:
            cat_order[page["category"]] = len(cat_order)
    for page in raw:
        page["cat_dir"] = f"{cat_order[page['category']]:02d}_{slugify(page['category'])}"
    return pages_with_paths(raw)


def pages_with_paths(raw: list[dict]) -> list[dict]:
    """组装最终落盘路径：docs/<source>/<NN_分类>/<剩余路径>。

    path 是去掉框架前缀后的 URL 路径。若第一段与分类 slug 相同则去掉，
    避免 docs/langchain/03_frontend/frontend/... 这种重复；其余层级保留以避重名。
    """
    for page in raw:
        rest = page["path"]
        parts = rest.split("/")
        cat_slug = page["cat_dir"].split("_", 1)[1]
        if len(parts) > 1 and parts[0] == cat_slug:
            rest = "/".join(parts[1:])
        page["out_rel"] = f"{page['cat_dir']}/{rest}"
    return raw


def download(page: dict) -> tuple[dict, str | None, str]:
    content = fetch(page["url"])
    if content is None or not content.strip():
        return page, None, "下载失败"
    head = content.lstrip()[:200].lower()
    if head.startswith("<!doctype") or head.startswith("<html"):
        return page, None, "返回的是 HTML 而不是 markdown"
    return page, content, ""


def main():
    parser = argparse.ArgumentParser(description="llms.txt / _llms 索引文档站适配器（按官网分类分组）")
    parser.add_argument("source", choices=list(SOURCES), help="来源名")
    parser.add_argument("--force", action="store_true", help="强制重写所有文件")
    parser.add_argument("--workers", type=int, default=6, help="并发线程数，默认 6")
    args = parser.parse_args()

    cfg = SOURCES[args.source]
    source = args.source
    docs_dir = ROOT / "docs" / source
    manifest_path = STATE_DIR / f"{source}.manifest.json"
    index_path = STATE_DIR / f"{source}.INDEX.md"

    print(f"来源: {source} | 索引: {cfg['index_url']} | 分类来源: {cfg['category_from']} | 线程: {args.workers}")

    pages = fetch_page_list(cfg)
    cats = {}
    for p in pages:
        cats.setdefault(p["cat_dir"], p["category"])
    print(f"索引解析出 {len(pages)} 页，{len(cats)} 个分类:")
    for d, c in cats.items():
        print(f"    {d}: {c}")

    old = {}
    if manifest_path.exists():
        old = json.loads(manifest_path.read_text(encoding="utf-8")).get("files", {})

    new_files = {}
    n_new = n_updated = n_unchanged = n_failed = 0
    failures = []

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for i, (page, content, err) in enumerate(pool.map(download, pages), 1):
            print(f"[{i}/{len(pages)}] [{page['category']}] {page['title']}")
            if err:
                print(f"    FAILED: {err}")
                failures.append(page)
                n_failed += 1
                continue

            out_path = docs_dir / page["out_rel"]
            rel = out_path.relative_to(ROOT).as_posix()
            sha = hashlib.sha256(content.encode("utf-8")).hexdigest()
            new_files[page["url"]] = {
                "path": rel,
                "title": page["title"],
                "category": page["category"],
                "cat_dir": page["cat_dir"],
                "description": page["description"],
                "sha256": sha,
                "size": len(content.encode("utf-8")),
            }

            old_sha = old.get(page["url"], {}).get("sha256")
            old_path = old.get(page["url"], {}).get("path")
            if old_sha == sha and old_path == rel and not args.force:
                n_unchanged += 1
                print("    unchanged")
            else:
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_text(content, encoding="utf-8", newline="\n")
                if old_sha is None:
                    n_new += 1
                    print(f"    NEW -> {rel}")
                else:
                    n_updated += 1
                    print(f"    UPDATED/MOVED -> {rel}")

    removed = sorted(set(old) - set(new_files))

    lines = ["# " + source + " 文档索引", "",
             f"共 {len(new_files)} 页，{len(cats)} 个分类，同步时间: {datetime.now().isoformat(timespec='seconds')}"]
    for cat_dir in cats:
        cat_pages = [v for v in new_files.values() if v["cat_dir"] == cat_dir]
        lines.append(f"\n## {cats[cat_dir]} ({len(cat_pages)} 页)\n")
        for info in cat_pages:
            link = "../" + info["path"].replace(" ", "%20")
            lines.append(f"- [{info['title']}]({link})")
    lines.append("")
    index_path.parent.mkdir(parents=True, exist_ok=True)
    index_path.write_text("\n".join(lines), encoding="utf-8", newline="\n")

    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps({
        "source": source,
        "fetched_at": datetime.now().isoformat(timespec="seconds"),
        "index_url": cfg["index_url"],
        "category_from": cfg["category_from"],
        "pages_total": len(new_files),
        "categories": cats,
        "files": new_files,
    }, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")

    print("\n" + "=" * 50)
    print(f"完成: {n_new} 新增, {n_updated} 更新/移动, {n_unchanged} 未变, {n_failed} 失败")
    if removed:
        print("官网已删除（本地保留，未删除）:")
        for u in removed:
            print(f"  - {u}")
    if failures:
        print("失败页面:")
        for p in failures:
            print(f"  - {p['title']} ({p['url']})")
        sys.exit(1)


if __name__ == "__main__":
    main()
