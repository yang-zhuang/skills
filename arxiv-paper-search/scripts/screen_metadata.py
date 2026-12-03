#!/usr/bin/env python3
"""First screening: a fresh LLM conversation per paper, metadata only.

Papers are read from the search bundle. Each paper is registered into the CSV
ledger the moment it enters screening (status 'new'), then immediately updated
to shortlisted/dropped. Papers already screened are skipped, so an interrupted
run can be resumed safely.

System prompt comes from references/agent-metadata.md. No PDF, no web.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

from _config import DEFAULT_LEDGER_NAME, DEFAULT_OUTPUT_DIR, PACKAGE_ROOT
from ledger import find_row, mark, stats, upsert_candidates
from llm_client import DEFAULT_BASE, DEFAULT_MODEL, chat, extract_json, health


def build_card(row: dict) -> str:
    authors = row.get("authors", "") or []
    if isinstance(authors, (list, tuple)):
        authors_text = ", ".join(str(a) for a in authors) or "未知"
    else:
        authors_text = str(authors) or "未知"
    return (
        "标题: {title}\n作者: {authors}\n类别: {category}\n提交时间: {published}\n"
        "用户原词: {raw_query}\n检索式: {query}\n摘要: {abstract}\n"
        "当前日期: {today}\n"
        "注：本卡只有作者姓名，arXiv 元数据不含机构信息，不要猜测机构。\n"
    ).format(
        title=row.get("title", ""),
        authors=authors_text,
        category=row.get("category", ""),
        published=row.get("published", ""),
        raw_query=row.get("raw_query", "") or "（未记录）",
        query=row.get("query", ""),
        abstract=(row.get("abstract", "") or "")[:1500] or "无摘要",
        today=date.today().isoformat(),
    )


def strip_conclusion(note: str) -> str:
    """Drop trailing sentence(s) that restate keep/drop in prose.

    The LLM sometimes appends '判定为 drop' / '值得复筛' even when the prompt
    forbids it. Removing it keeps the four-part factual reasons and leaves the
    verdict to the structured field, so the ledger never contradicts itself.
    """
    parts = re.split(r"(?<=[。！？；])", note)
    conclusion_words = ("判定", "drop", "keep", "保留", "丢弃", "值得", "不值得", "进复筛", "复筛")
    kept = []
    for part in parts:
        if any(word in part.lower() for word in conclusion_words):
            continue
        kept.append(part)
    result = "".join(kept).strip()
    return result or note


def load_bundle(path: str) -> list[dict]:
    """Read the JSONL candidate list produced by search_arxiv.py."""
    source = Path(path)
    if not source.exists():
        raise FileNotFoundError(
            "bundle not found: {}. Run search_arxiv.py first.".format(source)
        )
    papers = []
    with source.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict):
                papers.append(row)
    return papers


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Metadata-only first screening; registers candidates on entry"
    )
    parser.add_argument("--bundle", default=str(DEFAULT_OUTPUT_DIR / "metadata_bundle.jsonl"))
    parser.add_argument("--ledger", default=str(DEFAULT_OUTPUT_DIR / DEFAULT_LEDGER_NAME))
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--prompt", default=str(PACKAGE_ROOT / "references" / "agent-metadata.md"))
    parser.add_argument("--min-score", type=int, default=5,
                        help="papers scoring below this are dropped even if the LLM keeps them; they never reach the second screening")
    parser.add_argument("--base", default=DEFAULT_BASE)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    args = parser.parse_args()

    try:
        print("proxy health: {}".format(health(args.base)))
    except Exception as exc:
        print("Agnes proxy not reachable: {}".format(exc), file=sys.stderr)
        print("start it with scripts/agnes/proxy.py --config scripts/agnes/keys.json", file=sys.stderr)
        sys.exit(1)

    system_prompt = open(args.prompt, encoding="utf-8").read()
    try:
        papers = load_bundle(args.bundle)
    except FileNotFoundError as exc:
        print(exc, file=sys.stderr)
        sys.exit(1)
    if not papers:
        print("bundle is empty: {}".format(args.bundle))
        return

    kept = dropped = skipped = registered = 0
    processed = 0
    for index, paper in enumerate(papers, 1):
        if processed >= args.limit:
            break
        key = paper.get("arxiv_id") or paper.get("pdf_url")
        if not key:
            continue
        existing = find_row(args.ledger, key)
        if existing and existing.get("status") not in ("new", "pending", ""):
            skipped += 1
            continue

        # Register at the moment the paper enters screening.
        if not existing:
            registered += upsert_candidates(
                args.ledger, [paper], paper.get("query", ""),
                raw_query=paper.get("raw_query", ""),
            )
            existing = find_row(args.ledger, key)
        card = existing or paper
        try:
            raw = chat(system_prompt, build_card(card),
                       base=args.base, model=args.model)
            result = extract_json(raw)
            verdict = str(result.get("verdict", "")).lower()
            if verdict not in ("keep", "drop"):
                raise ValueError("bad verdict: {}".format(verdict))
            score = max(0, min(10, int(result.get("score", 0))))
            below = score < args.min_score
            final_verdict = "keep" if verdict == "keep" and not below else "drop"
            note = str(result.get("note", ""))[:250]
            # Defensive check: the note must not restate the conclusion, because
            # a contradictory note (e.g. verdict=keep but note says "drop") is
            # confusing in the ledger and undermines trust in the record.
            conflict_stems = ("drop", "丢弃", "不值得", "不进复筛") if final_verdict == "keep" else (
                "keep", "保留", "值得复筛", "进复筛")
            hits = [s for s in conflict_stems if s in note.lower()]
            if hits:
                print("[{}/{}] note restates opposite conclusion ({}); stripping".format(
                    index, len(papers), ", ".join(hits)
                ), file=sys.stderr)
                note = strip_conclusion(note)
            if below and verdict == "keep":
                note = (note + "；分数低于阈值{}，不进复筛".format(args.min_score))[:250]
            mark(
                args.ledger, key,
                "shortlisted" if final_verdict == "keep" else "dropped",
                metadata_score=str(score),
                metadata_tags=str(result.get("tags", ""))[:200],
                metadata_note=note,
            )
            if final_verdict == "keep":
                kept += 1
            else:
                dropped += 1
            print("[{}/{}] {} {} | {} | {}{}".format(
                index, len(papers), key, final_verdict, score, result.get("note", ""),
                " (below min-score)" if below else ""
            ))
            processed += 1
        except Exception as exc:
            # Row stays 'new' -> a rerun will retry it.
            print("[{}/{}] FAIL {}: {}".format(index, len(papers), key, exc), file=sys.stderr)

    print("metadata screening done: {} registered, {} keep, {} drop, {} skipped".format(
        registered, kept, dropped, skipped
    ))
    print("ledger stats: {}".format(stats(args.ledger)))


if __name__ == "__main__":
    main()
