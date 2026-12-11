#!/usr/bin/env python3
"""按论文清单分组下载 PDF，并生成 papers_index.json。"""

import argparse
import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Lock

import requests

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
HEADERS = {"User-Agent": USER_AGENT, "Accept": "application/pdf,*/*"}
BEIJING = timezone(timedelta(hours=8))
VALID_KINDS = {"none", "single", "multiple"}
MIN_PDF_BYTES = 8 * 1024


def now_text():
    return datetime.now(BEIJING).strftime("%Y-%m-%d %H:%M:%S")


def safe_slug(text, index):
    slug = re.sub(r"[^A-Za-z0-9]+", "-", text or "").strip("-")[:60].strip("-")
    return f"{index:02d}_{slug or 'paper'}"


def load_manifest(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    articles = data.get("articles")
    if not isinstance(articles, list):
        raise ValueError("清单里缺少 articles 数组")
    return articles


def fetch_chunk(session, url, start, end, part, timeout, retries):
    """下载一个 Range 区间并写入预分配文件的对应偏移。"""
    last = "unknown error"
    for attempt in range(1, retries + 1):
        try:
            resp = session.get(
                url,
                headers={**HEADERS, "Range": f"bytes={start}-{end}"},
                timeout=timeout,
                stream=True,
            )
            if resp.status_code != 206:
                last = f"Range 请求返回 HTTP {resp.status_code}"
                resp.close()
            else:
                buf = bytearray()
                for chunk in resp.iter_content(65536):
                    if chunk:
                        buf.extend(chunk)
                resp.close()
                expected = end - start + 1
                if len(buf) != expected:
                    last = f"分段长度不符：期望 {expected}，实际 {len(buf)}"
                else:
                    with open(part, "r+b") as fh:
                        fh.seek(start)
                        fh.write(buf)
                    return True, ""
        except Exception as exc:
            last = str(exc)[:180]
        if attempt < retries:
            time.sleep(1.0 * attempt)
    return False, last


def download_single(session, url, dest, part, timeout, retries):
    """不支持 Range 时的整文件下载，写入 part 文件。"""
    last = "unknown error"
    for attempt in range(1, retries + 1):
        try:
            resp = session.get(url, headers=HEADERS, timeout=timeout, stream=True)
            if resp.status_code != 200:
                last = f"HTTP {resp.status_code}"
                resp.close()
            else:
                with open(part, "wb") as fh:
                    for chunk in resp.iter_content(65536):
                        if chunk:
                            fh.write(chunk)
                resp.close()
                return True, ""
        except Exception as exc:
            last = str(exc)[:180]
        if attempt < retries:
            time.sleep(1.0 * attempt)
    return False, last


def download_pdf(session, url, dest, timeout, retries, connections):
    """分段并发 + 断点续传，返回 (status, bytes, note)。"""
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    state = dest.with_name(dest.name + ".chunks.json")
    try:
        head = session.head(url, headers=HEADERS, timeout=timeout, allow_redirects=True)
        total = int(head.headers.get("Content-Length") or 0)
        ranged = head.headers.get("Accept-Ranges", "").lower() == "bytes"
        head.close()
    except Exception as exc:
        return "error", 0, f"HEAD 失败：{str(exc)[:120]}"

    if total and total < MIN_PDF_BYTES:
        return "error", total, f"PDF 过小（{total} bytes）"

    if not ranged or not total:
        ok, note = download_single(session, url, dest, part, timeout, retries)
        if not ok:
            return "error", 0, note
    else:
        done = []
        if state.exists():
            try:
                saved = json.loads(state.read_text(encoding="utf-8"))
                if saved.get("url") == url and saved.get("total") == total:
                    done = saved.get("done", [])
            except Exception:
                done = []
        step = max(65536, (total + connections - 1) // connections)
        ranges = [
            (start, min(start + step - 1, total - 1))
            for start in range(0, total, step)
        ]
        if len(done) != len(ranges):
            with open(part, "wb") as fh:
                fh.truncate(total)
            todo = [i for i in range(len(ranges)) if i not in done]
            lock = Lock()
            with ThreadPoolExecutor(max_workers=connections) as pool:
                futures = {
                    pool.submit(
                        fetch_chunk, session, url, ranges[i][0], ranges[i][1],
                        part, timeout, retries
                    ): i
                    for i in todo
                }
                failures = []
                for future in futures:
                    i = futures[future]
                    ok, note = future.result()
                    with lock:
                        if ok:
                            done.append(i)
                            state.write_text(
                                json.dumps({"url": url, "total": total, "done": done}),
                                encoding="utf-8",
                            )
                        else:
                            failures.append(f"分段{i}:{note[:50]}")
            if failures:
                return "error", 0, "; ".join(failures[:3])

    raw = part.read_bytes()
    if not raw.startswith(b"%PDF-"):
        return "error", 0, "返回内容不是 PDF（缺少 %PDF 文件头）"
    if len(raw) < MIN_PDF_BYTES:
        return "error", len(raw), f"PDF 过小（{len(raw)} bytes）"
    os.replace(part, dest)
    state.unlink(missing_ok=True)
    return "downloaded", len(raw), ""


def build_parser():
    parser = argparse.ArgumentParser(
        description="按文章分组下载论文 PDF，结果写入 papers_index.json"
    )
    parser.add_argument("--manifest", default="paper_manifest.json", help="清单 JSON 路径")
    parser.add_argument("--output", default=None, help="输出根目录，默认取清单所在目录")
    parser.add_argument("--timeout", type=float, default=45.0, help="单次请求超时秒数")
    parser.add_argument("--retries", type=int, default=2, help="失败重试次数")
    parser.add_argument("--connections", type=int, default=6, help="分段并发数，服务器不支持 Range 时无效")
    parser.add_argument("--force", action="store_true", help="已存在的 PDF 也重新下载")
    parser.add_argument("--dry-run", action="store_true", help="只列出计划，不下载")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    manifest = Path(args.manifest).resolve()
    if not manifest.exists():
        print(f"清单不存在：{manifest}")
        return 1

    output = Path(args.output).resolve() if args.output else manifest.parent.resolve()
    try:
        articles = load_manifest(manifest)
    except Exception as exc:
        print(f"清单读取失败：{exc}")
        return 1

    records = []
    session = requests.Session()
    for item in articles:
        article = item.get("article", "").strip("/")
        kind = item.get("kind", "")
        reason = item.get("reason", "")
        if not article:
            records.append({
                "article": "", "kind": kind, "title": "", "pdf_url": "",
                "status": "error", "file": "", "bytes": 0,
                "note": "清单缺少 article 字段",
            })
            continue
        group = output / article / "papers"
        if kind not in VALID_KINDS:
            records.append({
                "article": article, "kind": kind, "title": "", "pdf_url": "",
                "status": "error", "file": "", "bytes": 0,
                "note": f"无效 kind：{kind}",
            })
            continue
        if kind == "none":
            records.append({
                "article": article, "kind": kind, "title": "", "pdf_url": "",
                "status": "skipped", "file": "", "bytes": 0,
                "note": reason or "非论文讲解，不下载",
            })
            continue

        papers = item.get("papers") or []
        if not papers:
            records.append({
                "article": article, "kind": kind, "title": "", "pdf_url": "",
                "status": "error", "file": "", "bytes": 0,
                "note": f"kind={kind} 但 papers 为空",
            })
            continue

        seen = set()
        for idx, paper in enumerate(papers, 1):
            title = paper.get("title", "")
            url = (paper.get("pdf_url") or "").strip()
            evidence = paper.get("evidence", "")
            source = paper.get("source", "")
            record = {
                "article": article, "kind": kind, "title": title, "pdf_url": url,
                "evidence": evidence, "source": source, "status": "", "file": "",
                "bytes": 0, "note": "",
            }
            if not url:
                record["status"] = "unresolved"
                record["note"] = evidence or "未找到权威 PDF 链接"
            elif not url.lower().startswith(("http://", "https://")):
                record["status"] = "error"
                record["note"] = "pdf_url 不是 http(s) 链接"
            elif url in seen:
                record["status"] = "skipped"
                record["note"] = "同一文章内重复链接"
            else:
                seen.add(url)
                dest = group / (safe_slug(title or Path(url).stem, idx) + ".pdf")
                rel = dest.relative_to(output).as_posix()
                if dest.exists() and not args.force:
                    record["status"] = "skipped"
                    record["file"] = rel
                    record["bytes"] = dest.stat().st_size
                    record["note"] = "文件已存在，未覆盖（用 --force 强制重下）"
                elif args.dry_run:
                    record["status"] = "planned"
                    record["file"] = rel
                    record["note"] = "dry-run，未下载"
                else:
                    status, size, note = download_pdf(
                        session, url, dest, args.timeout, args.retries, args.connections
                    )
                    record["status"] = status
                    record["bytes"] = size
                    record["note"] = note
                    record["file"] = rel if status == "downloaded" else ""
            records.append(record)
            print(f"  {article} | {title[:48]} | {record['status']} | {record['note'][:60]}")

    counts = {}
    for rec in records:
        counts[rec["status"]] = counts.get(rec["status"], 0) + 1
    index = {
        "generated": now_text(),
        "manifest": str(manifest),
        "summary": counts,
        "records": records,
    }
    if not args.dry_run:
        (output / "papers_index.json").write_text(
            json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    print("汇总：", ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    if args.dry_run:
        print("索引：dry-run 未写入")
    else:
        print("索引：", output / "papers_index.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
