#!/usr/bin/env python3
"""Second screening: a fresh multimodal LLM conversation per paper.

Input is the rendered page images only (contact sheet + selected pages),
never the paper text. System prompt comes from references/agent-visual.md.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from _config import DEFAULT_LEDGER_NAME, DEFAULT_OUTPUT_DIR, PACKAGE_ROOT
from ledger import list_by_status, mark, stats
from llm_client import DEFAULT_BASE, DEFAULT_MODEL, chat, extract_json, health


def reconcile_visual(verdict: str, score: int, tags: str, note: str,
                     water: str) -> tuple[str, list[str]]:
    """Enforce the prompt's single hard rule: high water risk => drop.

    Only this one rule is deterministic. The screening sees just the first 8
    and last 3 pages, so a limitation mentioned in `note` may simply live in
    an unseen middle page. Inferring water_risk or score from note wording
    would turn partial observations into false certainties; leave those to
    the model's own judgement. Returns (verdict, changes[]).
    """
    changes: list[str] = []
    if water == "high" and verdict == "approve":
        verdict = "drop"
        changes.append("verdict approve->drop (water_risk=high)")
    return verdict, changes


def clip_note(text: str, limit: int = 2000) -> str:
    """Keep long notes intact; if a cap is needed, cut at a sentence end.

    The prompt no longer imposes a word limit, so a hard cut at 500 chars
    leaves the note ending mid-word and loses the closing judgement.
    """
    text = str(text)
    if len(text) <= limit:
        return text
    head = text[:limit]
    for punct in ("。", "；", "？", "！", ".", ";", "?", "!"):
        pos = head.rfind(punct)
        if pos >= limit // 2:
            return head[:pos + 1]
    return head.rstrip()


def load_images(render_dir: Path, max_images: int) -> list[Path]:
    contact = render_dir / "contact_sheet.jpg"
    images = [contact] if contact.exists() else []
    manifest = render_dir / "manifest.json"
    if not manifest.exists():
        # manifest is written last by render_pages.py; its absence means the
        # render was interrupted. Do not screen a half-rendered paper.
        return []
    raw_pages = [Path(p) for p in json.loads(manifest.read_text(encoding="utf-8")).get("pages", [])]
    pages = []
    for item in raw_pages:
        if item.is_absolute():
            pages.append(item)
            continue
        local = render_dir / item.name
        pages.append(local if local.exists() else item)
    images.extend(pages[: max(0, max_images - len(images))])
    return images


def main() -> None:
    parser = argparse.ArgumentParser(description="Visual second screening")
    parser.add_argument("--ledger", default=str(DEFAULT_OUTPUT_DIR / DEFAULT_LEDGER_NAME))
    parser.add_argument("--render-dir", default=str(DEFAULT_OUTPUT_DIR / "rendered"))
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--max-images", type=int, default=6)
    parser.add_argument("--prompt", default=str(PACKAGE_ROOT / "references" / "agent-visual.md"))
    parser.add_argument("--base", default=DEFAULT_BASE)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--ids", default="",
                        help="comma separated arXiv IDs to restrict screening")
    args = parser.parse_args()

    try:
        print("proxy health: {}".format(health(args.base)))
    except Exception as exc:
        print("Agnes proxy not reachable: {}".format(exc), file=sys.stderr)
        sys.exit(1)

    system_prompt = open(args.prompt, encoding="utf-8").read()
    # Filter by --ids BEFORE applying --limit, so a limit counts only the
    # selected papers (otherwise early-test rows in the ledger can crowd out
    # the intended ones).
    rows = list_by_status(args.ledger, ("previewed",))
    if args.ids:
        wanted = {x.strip() for x in args.ids.split(",") if x.strip()}
        rows = [r for r in rows if r.get("arxiv_id") in wanted]
    if args.limit is not None:
        rows = rows[: args.limit]
    if not rows:
        print("no previewed papers; ledger stats: {}".format(stats(args.ledger)))
        return

    approved = dropped = 0
    for index, row in enumerate(rows, 1):
        arxiv_id = row.get("arxiv_id") or "unknown"
        key = row.get("arxiv_id") or row.get("pdf_url")
        images = load_images(Path(args.render_dir) / arxiv_id.replace("/", "_"), args.max_images)
        if not images:
            print("[{}/{}] no rendered images for {}".format(index, len(rows), arxiv_id), file=sys.stderr)
            continue
        user_text = "标题: {}\n请按 system prompt，逐页读页面上的正文内容后输出 JSON。".format(row.get("title", ""))
        try:
            raw = chat(system_prompt, user_text, images=images,
                       base=args.base, model=args.model)
            result = extract_json(raw)
            verdict = str(result.get("verdict", "")).lower()
            if verdict not in ("approve", "drop"):
                raise ValueError("bad verdict: {}".format(verdict))
            score = max(0, min(10, int(result.get("score", 0))))
            tags = str(result.get("tags", ""))[:200]
            note = clip_note(result.get("note", ""))
            water = str(result.get("water_risk", ""))[:20]
            verdict, changes = reconcile_visual(verdict, score, tags, note, water)
            if changes:
                print("[{}/{}] guard: {}".format(index, len(rows), "; ".join(changes)),
                      file=sys.stderr, flush=True)
            mark(
                args.ledger, key,
                "approved" if verdict == "approve" else "dropped",
                visual_score=str(score),
                visual_tags=tags,
                visual_note=note,
                water_risk=water,
            )
            if verdict == "approve":
                approved += 1
            else:
                dropped += 1
            print("[{}/{}] {} verdict={} | score={} | water={} | tags={} | note={}".format(
                index, len(rows), arxiv_id, verdict, score, water, tags, note
            ))
        except Exception as exc:
            print("[{}/{}] FAIL {}: {}".format(index, len(rows), arxiv_id, exc), file=sys.stderr)

    print("visual screening done: {} approve, {} drop".format(approved, dropped))
    print("ledger stats: {}".format(stats(args.ledger)))


if __name__ == "__main__":
    main()
