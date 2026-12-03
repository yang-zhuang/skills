#!/usr/bin/env python3
"""Download PDFs tracked in the CSV ledger.

Three download backends, selectable with --downloader or ARXIV_DOWNLOADER:
  curl      -> subprocess curl, fastest (5+ MB/s through proxy), default
  requests  -> requests library, with optional parallel HTTP ranges
  browser   -> open URL in Edge, copy the PDF out of its cache

Stages:
  preview  -> shortlisted rows, saved by arxiv_id into preview_pdfs/ for rendering
              (预览取件: 为看页面图而下载)
  approved -> approved rows, archived into pdfs/<category>/<year>/
              (入库: 放进最终目录；优先复用 preview_pdfs/ 里已有的 PDF，
               只有预览取件缺失时才联网下载)

Examples:
    python download_pdfs.py --stage preview --max 5
    python download_pdfs.py --stage preview --proxy http://127.0.0.1:7897
    ARXIV_DOWNLOADER=curl python download_pdfs.py --stage approved --max 5
    python download_pdfs.py --stage preview --downloader browser
"""

from __future__ import annotations

import argparse
import concurrent.futures
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import requests

from _config import (
    DEFAULT_LEDGER_NAME,
    DEFAULT_OUTPUT_DIR,
    DEFAULT_RATE_LIMIT_SECONDS,
    DEFAULT_TIMEOUT_SECONDS,
    USER_AGENT,
)
from arxiv import RateLimiter
from ledger import list_by_status, mark, stats

BACKENDS = ("curl", "requests", "browser")
EDGE_CACHE = Path(os.environ.get(
    "LOCALAPPDATA", ""
)) / "Microsoft" / "Edge" / "User Data" / "Default" / "Cache" / "Cache_Data"


def safe_filename(title: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*]', "_", str(title)).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    return (cleaned or "untitled")[:180]


def target_path(output_dir: Path, row: dict, stage: str) -> Path:
    if stage == "preview":
        name = (row.get("arxiv_id") or "unknown").replace("/", "_") + ".pdf"
        return output_dir / name
    category = row.get("category") or "misc"
    published = row.get("published") or ""
    year = published[:4] if len(published) >= 4 and published[:4].isdigit() else "unknown"
    name = safe_filename(row.get("title", "")) + ".pdf"
    return output_dir / category / year / name


def make_session(proxy: str) -> requests.Session:
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})
    if proxy:
        session.proxies.update({"http": proxy, "https": proxy})
    return session


def download_curl(url: str, dest: Path, proxy: str, timeout: int, label: str) -> int:
    """Download with curl. Single connection is already fast through proxy."""
    cmd = ["curl", "-sS", "-L", "--fail", "--max-time", str(timeout)]
    if proxy:
        cmd += ["-x", proxy]
    cmd += ["-o", str(dest), url]
    print("{}: curl {}".format(label, "via proxy" if proxy else "direct"), flush=True)
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError("curl failed ({}): {}".format(
            result.returncode, (result.stderr or "").strip()[:200]
        ))
    size = dest.stat().st_size
    print("{} -> {:.2f}MB".format(label, size / 1024 / 1024), flush=True)
    return size


def download_parallel(session, url: str, dest: Path, connections: int,
                      timeout: int, label: str) -> int:
    """Download a file using parallel HTTP byte ranges. Returns bytes written."""
    head = session.head(url, timeout=timeout, allow_redirects=True)
    head.raise_for_status()
    total = int(head.headers.get("Content-Length", "0"))
    if total <= 0 or head.headers.get("Accept-Ranges", "").lower() != "bytes":
        raise ValueError("server does not support byte ranges")

    span = total // connections
    ranges = []
    for i in range(connections):
        start = i * span
        end = (total - 1) if i == connections - 1 else (i + 1) * span - 1
        ranges.append((i, start, end))

    parts = [None] * connections
    segment_timeout = min(timeout, 20)

    def fetch(item):
        index, start, end = item
        last_error = ""
        for attempt in range(1, 4):
            worker = requests.Session()
            worker.headers.update({"User-Agent": USER_AGENT})
            if session.proxies:
                worker.proxies.update(session.proxies)
            try:
                response = worker.get(
                    url, headers={"Range": "bytes={}-{}".format(start, end)},
                    stream=True, timeout=segment_timeout,
                )
                response.raise_for_status()
                buf = bytearray()
                for chunk in response.iter_content(65536):
                    if chunk:
                        buf.extend(chunk)
                if len(buf) != end - start + 1:
                    raise ValueError("short: got {} want {}".format(len(buf), end - start + 1))
                return index, bytes(buf)
            except Exception as exc:
                last_error = str(exc)[:120]
                print("{}: range {} attempt {} failed: {}".format(
                    label, index, attempt, last_error
                ), file=sys.stderr, flush=True)
            finally:
                worker.close()
        raise ValueError("range {} gave up: {}".format(index, last_error))

    with concurrent.futures.ThreadPoolExecutor(max_workers=connections) as pool:
        futures = [pool.submit(fetch, item) for item in ranges]
        for future in concurrent.futures.as_completed(futures):
            index, data = future.result()
            parts[index] = data
            done = sum(len(p) for p in parts if p is not None)
            print("{} -> {:.1f}MB / {:.1f}MB ({:.0f}%)".format(
                label, done / 1024 / 1024, total / 1024 / 1024, done * 100 / total
            ), flush=True)

    with dest.open("wb") as handle:
        for part in parts:
            handle.write(part)
    return total


def download_requests(session, url: str, dest: Path, connections: int,
                      timeout: int, label: str) -> int:
    """Download with requests, using parallel ranges when connections > 1."""
    if connections > 1:
        try:
            return download_parallel(session, url, dest, connections, timeout, label)
        except Exception as exc:
            print("{}: parallel failed ({}), single connection".format(
                label, str(exc)[:120]
            ), file=sys.stderr, flush=True)
    response = session.get(url, stream=True, timeout=timeout)
    response.raise_for_status()
    total_header = response.headers.get("Content-Length", "")
    total_bytes = int(total_header) if total_header.isdigit() else 0
    downloaded = 0
    next_report = 1 * 1024 * 1024
    with dest.open("wb") as handle:
        for chunk in response.iter_content(chunk_size=65536):
            if not chunk:
                continue
            handle.write(chunk)
            downloaded += len(chunk)
            if downloaded >= next_report:
                size_text = "{:.1f}MB".format(downloaded / 1024 / 1024)
                if total_bytes:
                    size_text += " / {:.1f}MB ({:.0f}%)".format(
                        total_bytes / 1024 / 1024, downloaded * 100 / total_bytes
                    )
                print("{} -> {}".format(label, size_text), flush=True)
                next_report = downloaded + 1 * 1024 * 1024
    return downloaded


def newest_pdf_in_cache(since: float, min_size: int = 100_000) -> Path | None:
    """Find the most recently written PDF in Edge's cache after `since`."""
    if not EDGE_CACHE.exists():
        return None
    best = None
    best_mtime = 0.0
    try:
        for path in EDGE_CACHE.iterdir():
            if not path.is_file():
                continue
            try:
                stat = path.stat()
                if stat.st_size < min_size or stat.st_mtime < since:
                    continue
                with path.open("rb") as handle:
                    if handle.read(5) != b"%PDF-":
                        continue
            except OSError:
                continue
            if stat.st_mtime > best_mtime:
                best = path
                best_mtime = stat.st_mtime
    except OSError:
        return None
    return best


def download_browser(url: str, dest: Path, timeout: int, label: str) -> int:
    """Open PDF in the default browser, then copy it out of Edge's cache."""
    since = time.time() - 1
    print("{}: opening in browser".format(label), flush=True)
    if sys.platform == "win32":
        os.startfile(url)  # type: ignore[attr-defined]
    else:
        subprocess.run(["xdg-open", url], check=False, capture_output=True)

    deadline = time.monotonic() + min(timeout, 60)
    found = None
    while time.monotonic() < deadline:
        found = newest_pdf_in_cache(since)
        if found is not None:
            # wait a moment for the write to finish
            time.sleep(0.5)
            break
        time.sleep(0.5)
    if found is None:
        raise RuntimeError("no PDF appeared in Edge cache within {}s".format(timeout))

    shutil.copyfile(found, dest)
    size = dest.stat().st_size
    print("{} -> {:.2f}MB (from cache)".format(label, size / 1024 / 1024), flush=True)
    return size


def main() -> None:
    parser = argparse.ArgumentParser(description="Download arXiv PDFs tracked in a CSV ledger")
    parser.add_argument("--stage", choices=("preview", "approved"), default="approved")
    parser.add_argument("--ledger", default=str(DEFAULT_OUTPUT_DIR / DEFAULT_LEDGER_NAME))
    parser.add_argument("--output", default="", help="override output directory")
    parser.add_argument("--category", default="", help="only rows of this category")
    parser.add_argument("--max", type=int, default=None)
    parser.add_argument("--retry-failed", action="store_true")
    parser.add_argument("--rate-limit", type=float, default=DEFAULT_RATE_LIMIT_SECONDS)
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SECONDS)
    parser.add_argument("--proxy", default="", help="proxy URL, e.g. http://127.0.0.1:7897")
    parser.add_argument("--downloader", choices=BACKENDS,
                        default=os.environ.get("ARXIV_DOWNLOADER", "curl"),
                        help="download backend: curl (default), requests, browser")
    parser.add_argument("--connections", type=int, default=8,
                        help="parallel HTTP ranges for requests backend (1 = single)")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    output_dir = Path(args.output) if args.output else DEFAULT_OUTPUT_DIR / (
        "preview_pdfs" if args.stage == "preview" else "pdfs"
    )
    statuses = ("shortlisted",) if args.stage == "preview" else ("approved",)
    if args.retry_failed:
        statuses = statuses + ("failed",)
    rows = list_by_status(args.ledger, statuses, args.category, args.max)
    if not rows:
        print("nothing to download; ledger stats: {}".format(stats(args.ledger)))
        return

    output_dir.mkdir(parents=True, exist_ok=True)
    limiter = RateLimiter(args.rate_limit)
    session = make_session(args.proxy)
    print("downloader: {}{}".format(
        args.downloader, " (proxy {})".format(args.proxy) if args.proxy else ""
    ), flush=True)

    ok = failed = 0
    for index, row in enumerate(rows, 1):
        pdf_path = target_path(output_dir, row, args.stage)
        key = row.get("arxiv_id") or row.get("pdf_url")
        rel = pdf_path.relative_to(output_dir).as_posix()
        if pdf_path.exists() and pdf_path.stat().st_size > 0:
            mark(args.ledger, key, "previewed" if args.stage == "preview" else "completed", pdf_file=rel)
            print("[{}/{}] already in {}, marked: {}".format(
                index, len(rows), "preview_pdfs" if args.stage == "preview" else "pdfs", row.get("title")))
            ok += 1
            continue
        # 入库阶段：优先复用预览取件，避免重复向 arXiv 请求
        if args.stage == "approved":
            preview = DEFAULT_OUTPUT_DIR / "preview_pdfs" / (
                (row.get("arxiv_id") or "unknown").replace("/", "_") + ".pdf"
            )
            if preview.exists() and preview.stat().st_size > 0:
                pdf_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(preview, pdf_path)
                mark(args.ledger, key, "completed", pdf_file=rel)
                print("[{}/{}] archived from preview: {}".format(index, len(rows), row.get("title")))
                ok += 1
                continue
        if args.dry_run:
            print("[{}/{}] would download {} -> {}".format(index, len(rows), key, pdf_path))
            continue

        pdf_path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = pdf_path.with_name(pdf_path.name + ".part")
        message = ""
        for attempt in range(1, 4):
            try:
                limiter.wait()  # once per paper
                label = "[{}/{}] {}".format(index, len(rows), key)
                timeout = max(args.timeout, 120)
                if args.downloader == "curl":
                    download_curl(row["pdf_url"], temp_path, args.proxy, timeout, label)
                elif args.downloader == "browser":
                    download_browser(row["pdf_url"], temp_path, timeout, label)
                else:
                    download_requests(
                        session, row["pdf_url"], temp_path, args.connections, timeout, label
                    )
                if temp_path.stat().st_size == 0:
                    raise ValueError("empty PDF")
                os.replace(temp_path, pdf_path)
                mark(
                    args.ledger, key,
                    "previewed" if args.stage == "preview" else "completed",
                    pdf_file=rel,
                )
                print("[{}/{}] ok: {}".format(index, len(rows), row.get("title")))
                ok += 1
                break
            except Exception as exc:
                message = str(exc)[:300]
                if temp_path.exists():
                    temp_path.unlink()
                if attempt < 3:
                    print(
                        "[{}/{}] retry {}: {}".format(index, len(rows), attempt, message),
                        file=sys.stderr,
                    )
        else:
            mark(args.ledger, key, "failed", error=message)
            print(
                "[{}/{}] FAIL: {} ({})".format(index, len(rows), row.get("title"), message),
                file=sys.stderr,
            )
            failed += 1

    print("download done: {} ok, {} failed".format(ok, failed))
    print("ledger stats: {}".format(stats(args.ledger)))


if __name__ == "__main__":
    main()
