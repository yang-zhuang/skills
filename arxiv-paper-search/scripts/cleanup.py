#!/usr/bin/env python3
"""Clean intermediate preview PDFs and rendered page images.

Safe by default: this script only prints what would be deleted. Pass --apply
(or let pipeline.py call it) to remove the files.

Only papers in a terminal state are cleaned:
    completed -> final PDF already downloaded
    dropped   -> rejected by one of the two screening steps

Active rows (new / shortlisted / previewed / approved) and failed rows keep
their intermediate files so the pipeline can still resume or retry.
"""

from __future__ import annotations

import argparse
import re
import shutil
from pathlib import Path

from _config import DEFAULT_LEDGER_NAME, DEFAULT_OUTPUT_DIR
from ledger import load_rows, stats

CLEAN_STATUSES = ("completed", "dropped")


def candidate_names(row: dict) -> set[str]:
    raw = str(row.get("arxiv_id") or "").strip()
    if not raw:
        return set()
    names = {raw.replace("/", "_")}
    base = re.sub(r"v\d+$", "", raw)
    if base and base != raw:
        names.add(base.replace("/", "_"))
    return {
        name for name in names
        if name and name not in (".", "..") and re.fullmatch(r"[A-Za-z0-9._-]+", name)
    }


def clean_intermediates(ledger, preview_dir, render_dir, apply: bool = False) -> dict:
    ledger_path = Path(ledger)
    preview_root = Path(preview_dir)
    render_root = Path(render_dir)

    rows = [
        row for row in load_rows(ledger_path)
        if row.get("status") in CLEAN_STATUSES
    ]

    files: list[Path] = []
    dirs: list[Path] = []
    for row in rows:
        for name in sorted(candidate_names(row)):
            candidate = preview_root / (name + ".pdf")
            if candidate.is_file():
                files.append(candidate)
            candidate_dir = render_root / name
            if candidate_dir.is_dir():
                dirs.append(candidate_dir)

    # A paper may have both versioned and unversioned files; delete each once.
    files = list(dict.fromkeys(files))
    dirs = list(dict.fromkeys(dirs))

    for path in files:
        print("cleanup file: {}".format(path), flush=True)
        if apply:
            path.unlink()
    for path in dirs:
        count = sum(1 for item in path.rglob("*") if item.is_file())
        print("cleanup dir: {} ({} files)".format(path, count), flush=True)
        if apply:
            shutil.rmtree(path)

    print("cleanup: {} files, {} dirs, apply={}".format(len(files), len(dirs), apply))
    print("ledger stats: {}".format(stats(ledger_path)))
    return {"files": len(files), "dirs": len(dirs), "apply": apply}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Clean preview PDFs and rendered images for terminal papers"
    )
    parser.add_argument("--ledger", default=str(DEFAULT_OUTPUT_DIR / DEFAULT_LEDGER_NAME))
    parser.add_argument("--preview-dir", default=str(DEFAULT_OUTPUT_DIR / "preview_pdfs"))
    parser.add_argument("--render-dir", default=str(DEFAULT_OUTPUT_DIR / "rendered"))
    parser.add_argument(
        "--apply", action="store_true",
        help="actually delete files; default is dry-run",
    )
    args = parser.parse_args()

    result = clean_intermediates(
        args.ledger, args.preview_dir, args.render_dir, apply=args.apply
    )
    if not result["apply"]:
        print("dry-run only: nothing deleted; add --apply to delete")


if __name__ == "__main__":
    main()
