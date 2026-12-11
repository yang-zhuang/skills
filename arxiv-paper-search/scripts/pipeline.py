#!/usr/bin/env python3
"""Run the daily arXiv screening pipeline, with cleanup at the end by default.

All steps are ordinary deterministic script calls. LLM steps still use a
fresh conversation per paper through their own prompt files.

    python pipeline.py --keywords "agent,reasoning"
    python pipeline.py --steps render,visual,download --limit 5
    python pipeline.py --steps search --dry-run
    python pipeline.py --keywords "agent" --skip-cleanup   # keep page images
"""

from __future__ import annotations

import argparse
import shlex
import subprocess
import sys
import time
from pathlib import Path

from _config import (
    DEFAULT_LEDGER_NAME,
    DEFAULT_OUTPUT_DIR,
    DEFAULT_RATE_LIMIT_SECONDS,
)
from llm_client import health

SCRIPTS = Path(__file__).resolve().parent
ALL_STEPS = ("search", "metadata", "preview", "render", "visual", "download", "cleanup", "report")
LLM_STEPS = ("metadata", "visual", "report")


def script(name: str) -> str:
    return str(SCRIPTS / name)


def build_commands(args, steps: list[str]) -> dict[str, list[str]]:
    py = sys.executable
    ledger = args.ledger
    commands: dict[str, list[str]] = {}

    if "search" in steps:
        if not (args.keywords or args.any_keywords or args.title):
            raise ValueError("search step needs --keywords, --any-keywords or --title")
        cmd = [
            py, script("search_arxiv.py"), "--format", "table",
            "--bundle", args.bundle,
            "--max", str(args.search_max),
            "--rate-limit", str(args.rate_limit),
        ]
        if args.keywords:
            cmd += ["--keywords", args.keywords]
        if args.any_keywords:
            cmd += ["--any-keywords", args.any_keywords]
        if args.title:
            cmd += ["--title", args.title]
        if args.days is not None:
            cmd += ["--days", str(args.days)]
        if args.date:
            cmd += ["--date", args.date]
        if args.max_age_months is not None:
            cmd += ["--max-age-months", str(args.max_age_months)]
        if args.pages is not None:
            cmd += ["--pages", str(args.pages)]
        commands["search"] = cmd

    if "metadata" in steps:
        commands["metadata"] = [
            py, script("screen_metadata.py"),
            "--bundle", args.bundle,
            "--ledger", ledger, "--limit", str(args.limit),
            "--min-score", str(args.min_score),
        ]

    download_extra = []
    if args.proxy:
        download_extra += ["--proxy", args.proxy]
    if args.downloader:
        download_extra += ["--downloader", args.downloader]

    if "preview" in steps:
        commands["preview"] = [
            py, script("download_pdfs.py"), "--stage", "preview",
            "--ledger", ledger, "--max", str(args.limit),
            "--output", args.preview_dir, "--rate-limit", str(args.rate_limit),
        ] + download_extra

    if "render" in steps:
        commands["render"] = [
            py, script("render_pages.py"),
            "--ledger", ledger, "--preview-dir", args.preview_dir,
            "--render-dir", args.render_dir, "--limit", str(args.limit),
            "--head", str(args.head), "--tail", str(args.tail),
            "--dpi", str(args.dpi),
        ]

    if "visual" in steps:
        commands["visual"] = [
            py, script("screen_visual.py"),
            "--ledger", ledger, "--render-dir", args.render_dir,
            "--limit", str(args.limit), "--max-images", str(args.max_images),
        ]

    if "download" in steps:
        commands["download"] = [
            py, script("download_pdfs.py"), "--stage", "approved",
            "--ledger", ledger, "--max", str(args.limit),
            "--rate-limit", str(args.rate_limit),
        ] + download_extra

    if "cleanup" in steps:
        commands["cleanup"] = [
            py, script("cleanup.py"),
            "--ledger", ledger,
            "--preview-dir", args.preview_dir,
            "--render-dir", args.render_dir,
            "--apply",
        ]

    if "report" in steps:
        commands["report"] = [
            py, script("report.py"),
            "--ledger", ledger,
            "--output-dir", str(Path(ledger).parent / "reports"),
        ]

    return commands


def main() -> None:
    parser = argparse.ArgumentParser(description="Daily arXiv screening pipeline")
    parser.add_argument("--steps", default=",".join(ALL_STEPS),
                        help="comma separated subset of: " + ",".join(ALL_STEPS))
    parser.add_argument("--keywords", help="discovery keywords for the search step (ALL terms must match, AND)")
    parser.add_argument("--any-keywords", help="discovery keywords for the search step (ANY term matches, OR)")
    parser.add_argument("--title", help="title query for the search step")
    parser.add_argument("--days", type=int, default=None,
                        help="search papers submitted in the last N days (e.g. 30 for a month; default: search_arxiv's own default)")
    parser.add_argument("--date", help="search a fixed date range, e.g. 2025-10-2025-11")
    parser.add_argument("--max-age-months", type=int, default=None,
                        help="recency cap for keyword searches (default 3 in search_arxiv.py; 0 disables)")
    parser.add_argument("--pages", type=int, default=None,
                        help="how many 100-paper batches the search step fetches (0 = until exhausted)")
    parser.add_argument("--ledger", default=str(DEFAULT_OUTPUT_DIR / DEFAULT_LEDGER_NAME))
    parser.add_argument("--bundle", default=str(DEFAULT_OUTPUT_DIR / "metadata_bundle.jsonl"))
    parser.add_argument("--preview-dir", default=str(DEFAULT_OUTPUT_DIR / "preview_pdfs"))
    parser.add_argument("--render-dir", default=str(DEFAULT_OUTPUT_DIR / "rendered"))
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--search-max", type=int, default=30)
    parser.add_argument("--rate-limit", type=float, default=DEFAULT_RATE_LIMIT_SECONDS)
    parser.add_argument("--proxy", default="", help="proxy for PDF downloads, e.g. http://127.0.0.1:7897")
    parser.add_argument("--downloader", default="",
                        help="download backend: curl, requests, browser (default: env ARXIV_DOWNLOADER or curl)")
    parser.add_argument("--head", type=int, default=8)
    parser.add_argument("--tail", type=int, default=3)
    parser.add_argument("--dpi", type=int, default=120)
    parser.add_argument("--max-images", type=int, default=6)
    parser.add_argument("--min-score", type=int, default=5,
                        help="first-screening score below this drops the paper before the second screening")
    parser.add_argument("--dry-run", action="store_true", help="print commands only")
    parser.add_argument("--continue-on-error", action="store_true")
    parser.add_argument(
        "--skip-cleanup", action="store_true",
        help="do not delete preview PDFs and rendered page images after the pipeline",
    )
    args = parser.parse_args()

    steps = [s.strip() for s in args.steps.split(",") if s.strip()]
    unknown = [s for s in steps if s not in ALL_STEPS]
    if unknown:
        print("unknown steps: {}".format(unknown), file=sys.stderr)
        sys.exit(2)
    if args.skip_cleanup and "cleanup" in steps:
        print("--skip-cleanup conflicts with --steps containing cleanup", file=sys.stderr)
        sys.exit(2)
    if not args.skip_cleanup and "cleanup" not in steps:
        steps.append("cleanup")
    try:
        commands = build_commands(args, steps)
    except ValueError as exc:
        print("pipeline error: {}".format(exc), file=sys.stderr)
        sys.exit(2)

    if not args.dry_run and any(step in LLM_STEPS for step in steps):
        try:
            print("proxy health: {}".format(health()))
        except Exception as exc:
            print("Agnes proxy not reachable: {}".format(exc), file=sys.stderr)
            sys.exit(1)

    print("pipeline steps: {}".format(" -> ".join(steps)))
    failed: list[str] = []
    executed: set[str] = set()

    def run_step(step: str) -> bool:
        cmd = commands[step]
        print("\n[{}] {}".format(step, shlex.join(cmd)), flush=True)
        if args.dry_run:
            return True
        started = time.monotonic()
        result = subprocess.run(cmd, check=False)
        elapsed = time.monotonic() - started
        executed.add(step)
        print("[{}] exit={} elapsed={:.1f}s".format(step, result.returncode, elapsed), flush=True)
        if result.returncode != 0:
            failed.append(step)
            return False
        return True

    for step in steps:
        ok = run_step(step)
        if not ok and not args.continue_on_error:
            print("pipeline stopped at failed step: {}".format(step), file=sys.stderr)
            break

    # Cleanup must not be skipped just because an earlier step stopped the run.
    if not args.dry_run and "cleanup" in steps and "cleanup" not in executed:
        print("\n[cleanup] running after early stop", flush=True)
        run_step("cleanup")

    if args.dry_run:
        print("\ndry-run only: no commands executed")
    elif failed:
        print("\npipeline finished with failures: {}".format(failed), file=sys.stderr)
        sys.exit(1)
    else:
        print("\npipeline finished: {}".format(" -> ".join(steps)))


if __name__ == "__main__":
    main()
