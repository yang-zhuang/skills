#!/usr/bin/env python3
"""Search arXiv and write a candidate list. The CSV ledger is NOT touched here.

Papers are registered into the ledger only when the first screening runs, so
the ledger contains only papers that actually entered the workflow.

Examples:
    python search_arxiv.py --title "Attention Is All You Need" --max 5
    python search_arxiv.py --keywords "reinforcement,reasoning" --categories cs.AI,cs.CL --date 2025 --pages 3
    python search_arxiv.py --authors "Hinton" --days 7 --sort submittedDate --format md
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests
from dateutil.relativedelta import relativedelta

from _config import (
    API_ENDPOINT,
    DEFAULT_LEDGER_NAME,
    DEFAULT_OUTPUT_DIR,
    DEFAULT_PAGE_SIZE,
    DEFAULT_RATE_LIMIT_SECONDS,
    DEFAULT_TIMEOUT_SECONDS,
    MAX_SLICE,
    USER_AGENT,
)
from arxiv import (
    RateLimiter,
    build_params,
    build_search_query,
    normalize_arxiv_id,
    parse_feed,
    split_list,
)
from ledger import upsert_candidates


def write_output(papers: list[dict], fmt: str, output: Path) -> None:
    if fmt == "json":
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            json.dumps(papers, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    elif fmt == "csv":
        output.parent.mkdir(parents=True, exist_ok=True)
        fields = ["arxiv_id", "title", "authors", "category", "published", "pdf_url"]
        with output.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
            writer.writeheader()
            for paper in papers:
                row = dict(paper)
                row["authors"] = "; ".join(paper.get("authors", []))
                writer.writerow(row)
    elif fmt == "md":
        output.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            "| # | arXiv ID | 标题 | 年份 | 类别 |",
            "|---:|---|---|---:|---|",
        ]
        for i, paper in enumerate(papers, 1):
            title = paper.get("title", "").replace("|", "/")
            lines.append(
                "| {} | {} | {} | {} | {} |".format(
                    i,
                    paper.get("arxiv_id", ""),
                    title,
                    paper.get("year", ""),
                    paper.get("category", ""),
                )
            )
        output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    elif fmt == "bundle":
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("w", encoding="utf-8") as handle:
            for paper in papers:
                handle.write(json.dumps(paper, ensure_ascii=False) + "\n")
    elif fmt == "table":
        for i, paper in enumerate(papers, 1):
            print(
                "{:>3}. [{}] {} ({})".format(
                    i,
                    paper.get("year", "N/A"),
                    paper.get("title", "N/A"),
                    paper.get("arxiv_id", "N/A"),
                )
            )
    else:
        raise ValueError("unknown format: {}".format(fmt))


def build_raw_query(args) -> str:
    """Record exactly what the user typed, before any query expansion.

    Keeps the original words (e.g. RSI) and the original parameter shape
    (keywords=AND vs any-keywords=OR) so the ledger can show what was asked,
    separate from the machine-built arXiv query.
    """
    fields = (
        ("title", "title"),
        ("keywords", "keywords"),
        ("any_keywords", "any-keywords"),
        ("authors", "authors"),
        ("exclude", "exclude"),
        ("categories", "categories"),
    )
    parts = []
    for attr, label in fields:
        value = getattr(args, attr, "")
        if value:
            parts.append("{}={}".format(label, value))
    if args.id_list:
        parts.append("id-list={}".format(args.id_list))
    if args.date:
        parts.append("date={}".format(args.date))
    elif args.days is not None:
        parts.append("days={}".format(args.days))
    return " | ".join(parts)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Search arXiv using its official API, with explicit paging and a CSV ledger."
    )
    parser.add_argument("--title", help="title-only search (ti:)")
    parser.add_argument("--keywords", help="all of these terms in title OR abstract (AND)")
    parser.add_argument("--any-keywords", help="any of these terms in title OR abstract (OR)")
    parser.add_argument("--exclude", help="exclude terms (ANDNOT)")
    parser.add_argument("--authors", help="author names, OR-combined (au:)")
    parser.add_argument("--categories", help="arXiv categories, comma separated (cat:)")
    parser.add_argument("--date", help="2025 / 2024-2025 / 2025-03 / 2025-03-2025-06")
    parser.add_argument("--days", type=int, help="papers submitted in the last N days")
    parser.add_argument("--id-list", default="", help="comma separated arXiv ids")
    parser.add_argument("--sort", default="submittedDate", choices=("relevance", "lastUpdatedDate", "submittedDate"))
    parser.add_argument("--order", default="descending", choices=("ascending", "descending"))
    parser.add_argument("--start", type=int, default=0, help="0-based result index")
    parser.add_argument("--page-size", type=int, default=DEFAULT_PAGE_SIZE,
                        help="max_results per request (client-side batch size, not an arXiv parameter)")
    parser.add_argument("--pages", type=int, default=1,
                        help="how many successive requests to send (client-side batches; arXiv has no page parameter); 0 = until exhausted")
    parser.add_argument("--max", type=int, default=30, help="cap on total returned papers")
    parser.add_argument("--max-age-months", type=int, default=3,
                        help="hard recency cap for keyword discovery searches; 0 disables")
    parser.add_argument("--format", default="table",
                        choices=("table", "json", "csv", "md", "bundle"))
    parser.add_argument("--output", default="", help="output file for json/csv/md")
    parser.add_argument("--bundle", default=str(DEFAULT_OUTPUT_DIR / "metadata_bundle.jsonl"),
                        help="candidate list consumed by the first screening")
    parser.add_argument("--ledger", default=str(DEFAULT_OUTPUT_DIR / DEFAULT_LEDGER_NAME))
    parser.add_argument("--write-ledger", action="store_true",
                        help="also register candidates into the ledger at search time (normally done by screening)")
    parser.add_argument("--rate-limit", type=float, default=DEFAULT_RATE_LIMIT_SECONDS)
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SECONDS)
    parser.add_argument("--endpoint", default=API_ENDPOINT)
    parser.add_argument("--dry-run", action="store_true", help="print the URL only, no network call")
    args = parser.parse_args()

    raw_query = build_raw_query(args)
    print("user input: {}".format(raw_query))

    id_list = ",".join(split_list(args.id_list))
    discovery = bool(
        args.keywords or args.any_keywords or args.title or args.authors
    )
    if discovery and not args.date and not args.days:
        args.days = 7
        print("discovery mode: default --days 7 applied")

    try:
        query = build_search_query(
            categories=args.categories,
            keywords=args.keywords,
            any_keywords=args.any_keywords,
            title=args.title,
            authors=args.authors,
            exclude=args.exclude,
            date=args.date,
            days=args.days,
        )
    except ValueError as exc:
        if id_list:
            query = ""
        else:
            print("query error: {}".format(exc), file=sys.stderr)
            sys.exit(2)

    if not query and not id_list:
        print("error: provide at least one search condition or --id-list", file=sys.stderr)
        sys.exit(2)

    if discovery and not args.date and not id_list and args.max_age_months > 0:
        now = datetime.now(timezone.utc)
        lower = (now - relativedelta(months=args.max_age_months)).strftime("%Y%m%d0000")
        upper = (now + timedelta(days=1)).strftime("%Y%m%d2359")
        query += " AND (submittedDate:[{} TO {}])".format(lower, upper)
        print("recency cap: {} months -> submittedDate >= {}".format(args.max_age_months, lower))

    if args.page_size < 1 or args.page_size > MAX_SLICE:
        print("error: --page-size must be 1..{}".format(MAX_SLICE), file=sys.stderr)
        sys.exit(2)
    if args.pages < 0:
        print("error: --pages cannot be negative", file=sys.stderr)
        sys.exit(2)

    print("search_query: {}".format(query))
    if id_list:
        print("id_list: {}".format(id_list))

    limiter = RateLimiter(args.rate_limit)
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})

    if args.dry_run:
        batch = min(args.page_size, args.max) if args.max else args.page_size
        dry_params = build_params(
            query, args.start, batch, args.sort, args.order, id_list
        )
        prepared = requests.Request("GET", args.endpoint, params=dry_params).prepare()
        print("[dry-run] {}".format(prepared.url))
        print("dry-run only: no papers fetched, ledger untouched")
        return

    papers: list[dict] = []
    seen: set[str] = set()
    start = args.start
    page_no = 1
    remaining = args.max

    while True:
        if args.pages and page_no > args.pages:
            break
        batch = min(args.page_size, remaining) if remaining is not None else args.page_size
        if batch <= 0:
            break
        try:
            params = build_params(
                query, start, batch, args.sort, args.order, id_list
            )
        except ValueError as exc:
            print("parameter error: {}".format(exc), file=sys.stderr)
            sys.exit(2)

        prepared = requests.Request("GET", args.endpoint, params=params).prepare()
        print("[url] {}".format(prepared.url))

        last_error = ""
        content = None
        for attempt in range(1, 4):
            try:
                limiter.wait()
                response = session.get(args.endpoint, params=params, timeout=args.timeout)
                response.raise_for_status()
                content = response.content
                break
            except Exception as exc:
                last_error = str(exc)
                if attempt < 3:
                    print("  request failed ({}): {}".format(attempt, exc), file=sys.stderr)
                    time.sleep(5 * attempt if "429" in last_error else 2 ** attempt)
        if content is None:
            print("request failed after 3 attempts: {}".format(last_error), file=sys.stderr)
            sys.exit(1)

        entries = parse_feed(content)
        print(
            "[batch {}] start={} max_results={} got={}".format(
                page_no, start, batch, len(entries)
            )
        )
        for paper in entries:
            key = paper.get("arxiv_id") or paper.get("pdf_url")
            if key in seen:
                continue
            seen.add(key)
            papers.append(paper)
            if remaining is not None and len(papers) >= remaining:
                break

        start += len(entries)
        page_no += 1
        if not entries or len(entries) < batch:
            break
        if remaining is not None and len(papers) >= remaining:
            break
        if not args.pages and page_no > 100:
            print("stopped at 100 pages; narrow the query or raise --pages")
            break

    if remaining is not None:
        papers = papers[:remaining]

    if args.write_ledger:
        added = upsert_candidates(args.ledger, papers, query, raw_query=raw_query)
        print("ledger: +{} new, {} total candidates".format(added, len(papers)))
    else:
        print("ledger untouched: papers are registered when first screening runs")

    bundle = Path(args.bundle)
    bundle.parent.mkdir(parents=True, exist_ok=True)
    with bundle.open("w", encoding="utf-8") as handle:
        search_date = date.today().isoformat()
        for paper in papers:
            row = dict(paper)
            if query and not row.get("query"):
                row["query"] = query
            if raw_query:
                row["raw_query"] = raw_query
            row["search_date"] = search_date
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    print("bundle: {} ({} candidates)".format(bundle.resolve(), len(papers)))

    if args.format == "table":
        write_output(papers, "table", Path(args.output) if args.output else Path("stdout"))
    else:
        output = Path(args.output) if args.output else DEFAULT_OUTPUT_DIR / ("search_results." + args.format)
        write_output(papers, args.format, output)
        print("output: {}".format(output.resolve()))

    print("done: {} papers".format(len(papers)))


if __name__ == "__main__":
    main()
