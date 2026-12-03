"""CSV ledger for arXiv papers. No database, no global state.

Status flow:
    new -> shortlisted -> previewed -> approved -> completed
      \\-> dropped at any screening stage; failed for download errors.

The CSV header is Chinese and explicit (e.g. 初筛评分 / 初筛理由 / 复筛评分 /
复筛理由 / 水文风险). Internally this module uses English keys; the mapping
below converts on read/write so other scripts stay simple.
"""

from __future__ import annotations

import argparse
import csv
import os
import re
import tempfile
from datetime import date
from pathlib import Path

from _config import DEFAULT_LEDGER_NAME, DEFAULT_OUTPUT_DIR

# (English internal key, Chinese column header shown in Excel)
COLUMNS = [
    ("arxiv_id", "arXiv编号"),
    ("pdf_url", "PDF链接"),
    ("title", "论文标题"),
    ("abstract", "摘要"),
    ("authors", "作者"),
    ("category", "学科类别"),
    ("published", "提交时间"),
    ("status", "处理状态"),
    ("metadata_score", "初筛评分"),
    ("metadata_tags", "初筛标签"),
    ("metadata_note", "初筛理由"),
    ("visual_score", "复筛评分"),
    ("visual_tags", "复筛标签"),
    ("visual_note", "复筛理由"),
    ("water_risk", "水文风险"),
    ("pdf_file", "PDF文件"),
    ("error", "错误原因"),
    ("updated_at", "更新时间"),
    ("query", "来源查询"),
    ("raw_query", "用户原始查询"),
    ("search_date", "搜索日期"),
]
HEADERS = [cn for _, cn in COLUMNS]
KEY_TO_HEADER = dict(COLUMNS)
HEADER_TO_KEY = {cn: en for en, cn in COLUMNS}

VALID_STATUS = (
    "new", "shortlisted", "previewed", "approved", "completed", "dropped", "failed",
)
NEW_STATUS = ("new", "pending")


def _now() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _key(row: dict) -> str:
    raw = row.get("arxiv_id") or row.get("pdf_url") or ""
    return re.sub(r"v\d+$", "", str(raw).strip())


def ensure_ledger(path) -> Path:
    ledger = Path(path)
    ledger.parent.mkdir(parents=True, exist_ok=True)
    if not ledger.exists() or ledger.stat().st_size == 0:
        with ledger.open("w", encoding="utf-8-sig", newline="") as handle:
            csv.DictWriter(handle, fieldnames=HEADERS).writeheader()
    return ledger


def load_rows(path) -> list[dict]:
    """Read the CSV and return rows with English internal keys."""
    ledger = ensure_ledger(path)
    rows = []
    with ledger.open("r", encoding="utf-8-sig", newline="") as handle:
        for raw in csv.DictReader(handle):
            row = {}
            for en, cn in COLUMNS:
                value = raw.get(cn, "")
                if value is None:
                    value = ""
                # Accept an old English-header ledger during migration.
                if not value and en in raw:
                    value = raw.get(en) or ""
                row[en] = value
            rows.append(row)
    return rows


def write_rows(path, rows: list[dict]) -> None:
    """Atomic rewrite; writes Chinese headers, reads/writes English keys."""
    ledger = ensure_ledger(path)
    fd, temp_name = tempfile.mkstemp(
        prefix=ledger.name + ".", suffix=".tmp", dir=str(ledger.parent)
    )
    os.close(fd)
    try:
        with open(temp_name, "w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=HEADERS, extrasaction="ignore")
            writer.writeheader()
            for row in rows:
                writer.writerow(
                    {cn: row.get(en, "") for en, cn in COLUMNS}
                )
        os.replace(temp_name, ledger)
    finally:
        if os.path.exists(temp_name):
            os.remove(temp_name)


def upsert_candidates(
    path, papers: list[dict], query: str = "", raw_query: str = "",
    search_date: str = "",
) -> int:
    """Add new papers as 'new'. Existing rows keep their status untouched.

    `search_date` (YYYY-MM-DD) records which search run brought the paper in;
    it comes from the bundle entry, falling back to today when absent.
    """
    rows = load_rows(path)
    index = {_key(row): row for row in rows if _key(row)}
    added = 0
    for paper in papers:
        key = _key(paper)
        if not key or key in index:
            continue
        row = {
            "arxiv_id": paper.get("arxiv_id", ""),
            "pdf_url": paper.get("pdf_url", ""),
            "title": paper.get("title", ""),
            "abstract": paper.get("abstract", ""),
            "authors": "; ".join(paper.get("authors", [])) if isinstance(paper.get("authors"), list) else str(paper.get("authors", "")),
            "category": paper.get("category", ""),
            "published": paper.get("published", ""),
            "status": "new",
            "metadata_score": "",
            "metadata_tags": "",
            "metadata_note": "",
            "visual_score": "",
            "visual_tags": "",
            "visual_note": "",
            "water_risk": "",
            "pdf_file": "",
            "error": "",
            "updated_at": _now(),
            "query": query,
            "raw_query": paper.get("raw_query") or raw_query,
            "search_date": paper.get("search_date") or search_date
                           or date.today().isoformat(),
        }
        rows.append(row)
        index[key] = row
        added += 1
    if added:
        write_rows(path, rows)
    return added


def find_row(path, key: str) -> dict | None:
    """Look up one paper by arxiv_id (version stripped) or pdf_url."""
    target = _key({"arxiv_id": key})
    target_url = str(key).strip()
    for row in load_rows(path):
        if (target and _key(row) == target) or (
            target_url and str(row.get("pdf_url", "")).strip() == target_url
        ):
            return row
    return None


def list_by_status(
    path, statuses, category: str = "", limit: int | None = None
) -> list[dict]:
    wanted = set(statuses)
    rows = []
    for row in load_rows(path):
        if row.get("status") not in wanted:
            continue
        if category and row.get("category") != category:
            continue
        rows.append(row)
        if limit is not None and len(rows) >= limit:
            break
    return rows


def mark(
    path,
    key: str,
    status: str,
    pdf_file: str = "",
    error: str = "",
    metadata_score: str = "",
    metadata_tags: str = "",
    metadata_note: str = "",
    visual_score: str = "",
    visual_tags: str = "",
    visual_note: str = "",
    water_risk: str = "",
) -> bool:
    if status not in VALID_STATUS:
        raise ValueError("status must be one of {}".format(VALID_STATUS))
    rows = load_rows(path)
    target = _key({"arxiv_id": key})
    target_url = str(key).strip()
    changed = False
    for row in rows:
        matched = (target and _key(row) == target) or (
            target_url and str(row.get("pdf_url", "")).strip() == target_url
        )
        if not matched:
            continue
        row["status"] = status
        updates = {
            "pdf_file": pdf_file,
            "error": error,
            "metadata_score": metadata_score,
            "metadata_tags": metadata_tags,
            "metadata_note": metadata_note,
            "visual_score": visual_score,
            "visual_tags": visual_tags,
            "visual_note": visual_note,
            "water_risk": water_risk,
        }
        for field, value in updates.items():
            if value:
                row[field] = value
        row["updated_at"] = _now()
        changed = True
        break
    if changed:
        write_rows(path, rows)
    return changed


def stats(path) -> dict[str, int]:
    result = {status: 0 for status in VALID_STATUS}
    for row in load_rows(path):
        status = row.get("status", "")
        result[status] = result.get(status, 0) + 1
    return result


def review_card(row: dict, abstract_chars: int = 400) -> str:
    authors = row.get("authors", "") or "未知"
    abstract = (row.get("abstract", "") or "")[:abstract_chars]
    return (
        "[{id}] {title}\n"
        "  作者: {authors}\n"
        "  类别: {category} | 提交: {published}\n"
        "  摘要: {abstract}\n"
        "  链接: {url}"
    ).format(
        id=row.get("arxiv_id", ""),
        title=row.get("title", ""),
        authors=authors,
        category=row.get("category", ""),
        published=row.get("published", ""),
        abstract=abstract,
        url=row.get("pdf_url", ""),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="arXiv CSV ledger utility")
    parser.add_argument("command", choices=("init", "stats", "list", "review", "mark"))
    parser.add_argument("--ledger", default=str(DEFAULT_OUTPUT_DIR / DEFAULT_LEDGER_NAME))
    parser.add_argument("--status", default="new")
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--id", dest="row_id", default="", help="arxiv_id or pdf_url")
    parser.add_argument("--stage", choices=("", "metadata", "visual"), default="",
                        help="which screening stage the score/tags/note belong to")
    parser.add_argument("--score", default="")
    parser.add_argument("--water-risk", default="", choices=("", "high", "medium", "low"))
    parser.add_argument("--tags", default="")
    parser.add_argument("--note", default="")
    args = parser.parse_args()

    if args.command == "init":
        ensure_ledger(args.ledger)
        print("ledger ready: {}".format(Path(args.ledger).resolve()))
    elif args.command == "stats":
        for status, count in stats(args.ledger).items():
            print("{}: {}".format(status, count))
    elif args.command == "list":
        wanted = NEW_STATUS if args.status == "new" else (args.status,)
        rows = list_by_status(args.ledger, wanted, limit=args.limit)
        for row in rows:
            print("{} | {} | {}".format(row.get("arxiv_id"), row.get("status"), row.get("title")))
        print("total {}: {}".format(args.status, len(rows)))
    elif args.command == "review":
        wanted = NEW_STATUS if args.status == "new" else (args.status,)
        rows = list_by_status(args.ledger, wanted, limit=args.limit)
        for row in rows:
            print(review_card(row))
            print("-" * 60)
        print("total {}: {}".format(args.status, len(rows)))
    else:
        if not args.row_id:
            print("mark requires --id", file=__import__("sys").stderr)
            raise SystemExit(2)
        stage = args.stage or ("visual" if args.water_risk else "")
        kwargs = {"water_risk": args.water_risk}
        if stage:
            kwargs["{}_score".format(stage)] = args.score
            kwargs["{}_tags".format(stage)] = args.tags
            kwargs["{}_note".format(stage)] = args.note
        elif args.score or args.tags or args.note:
            print("--stage is required when setting --score/--tags/--note",
                  file=__import__("sys").stderr)
            raise SystemExit(2)
        ok = mark(args.ledger, args.row_id, args.status, **kwargs)
        print("marked {} -> {}: {}".format(args.row_id, args.status, ok))


if __name__ == "__main__":
    main()
