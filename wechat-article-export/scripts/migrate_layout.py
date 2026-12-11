#!/usr/bin/env python3
"""把旧版 articles/images/papers 平铺目录迁成 公众号/月份/文章 结构。

默认先整目录备份，再移动文件、改写 index.json / paper_manifest.json /
papers_index.json，最后逐项校验。只处理本 skill 自己的 output 目录。
"""

import argparse
import json
import re
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from crawl import article_dir_name, record_current  # noqa: E402

BEIJING = timezone(timedelta(hours=8))
LINK_RE = re.compile(r"!\[[^\]]*\]\(([^)]+)\)")


def timestamp():
    return datetime.now(BEIJING).strftime("%Y%m%d_%H%M%S")


def read_json(path):
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, data):
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def move_contents(src, dest):
    """逐个文件移动，目标目录已存在时也能合并，不覆盖同名文件。"""
    if not src.is_dir():
        return 0
    dest.mkdir(parents=True, exist_ok=True)
    moved = 0
    for item in src.iterdir():
        target = dest / item.name
        if item.is_file():
            if target.exists():
                print(f"    跳过同名文件：{target}")
                continue
            shutil.move(str(item), str(target))
            moved += 1
        elif item.is_dir():
            moved += move_contents(item, target)
    try:
        src.rmdir()
    except OSError:
        pass
    return moved


def build_parser():
    parser = argparse.ArgumentParser(description="迁移旧版平铺目录到归档结构")
    parser.add_argument("--output", default="output", help="输出目录（默认 output）")
    parser.add_argument("--no-backup", action="store_true", help="不备份（不建议）")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    base = Path(__file__).resolve().parent.parent
    out = Path(args.output)
    if not out.is_absolute():
        out = base / out
    out = out.resolve()
    index_path = out / "index.json"
    index = read_json(index_path)
    if not index or not isinstance(index.get("articles"), list):
        print(f"找不到有效的 index.json：{index_path}")
        return 1

    if not args.no_backup:
        backup = out.parent / f"{out.name}_backup_{timestamp()}"
        number = 2
        while backup.exists():
            backup = out.parent / f"{out.name}_backup_{timestamp()}_{number}"
            number += 1
        shutil.copytree(out, backup)
        print(f"已备份：{backup}")

    used = set()
    legacy_map = {}
    for record in index["articles"]:
        rel_dir = record.get("dir", "")
        if record_current(record, out):
            parts = tuple(Path(rel_dir).parts)
            if len(parts) == 3:
                used.add(parts)

    mapping = {}
    for record in index["articles"]:
        if record_current(record, out):
            continue
        old_file = record.get("file", "")
        old_stem = Path(old_file).stem if old_file else ""
        title = record.get("title") or old_stem or "article"
        account = record.get("account") or "unknown"
        published = record.get("published") or ""
        crawled = record.get("crawled") or ""
        date_text = published[:10] if re.match(r"^\d{4}-\d{2}-\d{2}", published) else crawled[:10] or timestamp()[:10]
        month = date_text[:7]
        rel_dir = article_dir_name(title, published, crawled, account, month, used)
        used.add(tuple(Path(rel_dir).parts))
        article_dir = out / rel_dir
        article_dir.mkdir(parents=True, exist_ok=True)

        if old_file and (out / old_file).is_file():
            shutil.move(str(out / old_file), str(article_dir / "article.md"))
        html_file = record.get("html_file", "")
        if html_file and (out / html_file).is_file():
            shutil.move(str(out / html_file), str(article_dir / "article.html"))
        raw_src = out / "articles" / f"{old_stem}.raw.html"
        if raw_src.is_file():
            shutil.move(str(raw_src), str(article_dir / "article.raw.html"))
        move_contents(out / "images" / old_stem, article_dir / "images")
        move_contents(out / "papers" / old_stem, article_dir / "papers")

        record["dir"] = rel_dir
        record["file"] = f"{rel_dir}/article.md" if (article_dir / "article.md").is_file() else ""
        record["html_file"] = f"{rel_dir}/article.html" if (article_dir / "article.html").is_file() else ""
        if old_stem:
            mapping[old_stem] = rel_dir
            legacy_map[old_stem] = rel_dir
        print(f"迁移：{old_stem or title} → {rel_dir}")

    index["layout"] = "account/month/article"
    write_json(index_path, index)

    manifest_path = out / "paper_manifest.json"
    manifest = read_json(manifest_path)
    if manifest:
        for record in manifest.get("articles", []):
            value = record.get("article", "")
            stem = Path(value).stem
            if stem in mapping:
                record["article"] = mapping[stem]
        write_json(manifest_path, manifest)

    papers_index_path = out / "papers_index.json"
    papers_index = read_json(papers_index_path)
    if papers_index:
        for record in papers_index.get("records", []):
            stem = Path(record.get("article", "")).stem
            if stem not in mapping:
                continue
            rel_dir = mapping[stem]
            record["article"] = rel_dir
            old_path = record.get("file", "")
            prefix = f"papers/{stem}/"
            if old_path.startswith(prefix):
                record["file"] = f"{rel_dir}/papers/{old_path[len(prefix):]}"
            elif old_path.startswith("papers/"):
                record["file"] = f"{rel_dir}/{old_path}"
        write_json(papers_index_path, papers_index)

    # 旧文件里的图片路径是 ../images/<旧目录>/，搬到新结构后改成同目录 images/
    rewritten = 0
    for record in index["articles"]:
        rel_dir = record.get("dir", "")
        for name in ("article.md", "article.html", "article.raw.html"):
            path = out / rel_dir / name
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8")
            updated = text
            for old_stem in legacy_map:
                updated = updated.replace(f"../images/{old_stem}/", "images/")
            if updated != text:
                path.write_text(updated, encoding="utf-8")
                rewritten += 1
    print(f"改写图片路径：{rewritten} 个文件")

    for leftover in ("articles", "images", "papers"):
        path = out / leftover
        if path.is_dir() and not any(path.iterdir()):
            path.rmdir()

    problems = []
    for record in index["articles"]:
        if record.get("status") != "ok":
            continue
        rel_dir = record.get("dir", "")
        article_dir = out / rel_dir
        md = article_dir / "article.md"
        if not md.is_file():
            problems.append(f"缺少 Markdown：{rel_dir}")
            continue
        for match in LINK_RE.finditer(md.read_text(encoding="utf-8")):
            rel = match.group(1)
            if rel.startswith(("http://", "https://")):
                continue
            if not (md.parent / rel).resolve().exists():
                problems.append(f"失效图片：{rel_dir}/{rel}")
    if papers_index:
        for record in papers_index.get("records", []):
            rel = record.get("file", "")
            if rel and not (out / rel).is_file():
                problems.append(f"失效 PDF：{rel}")

    print(f"校验：迁移 {len(mapping)} 篇，问题 {len(problems)} 个")
    for problem in problems[:20]:
        print("  ", problem)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
