#!/usr/bin/env python3
"""Render shortlisted PDFs into page images for visual screening.

Default rule: first 8 pages + last 3 pages (a 20-page paper needs 11 images),
plus a contact sheet of all pages. All pages are rendered when the paper is
shorter than head + tail.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw

from _config import DEFAULT_LEDGER_NAME, DEFAULT_OUTPUT_DIR
from ledger import list_by_status, mark, stats


def selected_pages(total: int, head: int, tail: int) -> list[int]:
    if total <= head + tail:
        return list(range(total))
    return list(range(head)) + list(range(total - tail, total))


def build_contact_sheet(images: list[Path], out: Path, columns: int = 4) -> None:
    thumbs = []
    for path in images:
        img = Image.open(path).convert("RGB")
        img.thumbnail((240, 320))
        thumbs.append((path, img.copy()))
    rows = (len(thumbs) + columns - 1) // columns
    cell_w, cell_h = 250, 350
    sheet = Image.new("RGB", (cell_w * columns, cell_h * rows), "white")
    draw = ImageDraw.Draw(sheet)
    for index, (path, img) in enumerate(thumbs):
        x = (index % columns) * cell_w + 5
        y = (index // columns) * cell_h + 5
        sheet.paste(img, (x, y))
        draw.text((x, y + 325), path.stem, fill="black")
    sheet.save(out, quality=85)


def main() -> None:
    parser = argparse.ArgumentParser(description="Render PDF pages to images")
    parser.add_argument("--ledger", default=str(DEFAULT_OUTPUT_DIR / DEFAULT_LEDGER_NAME))
    parser.add_argument("--preview-dir", default=str(DEFAULT_OUTPUT_DIR / "preview_pdfs"))
    parser.add_argument("--pdfs-dir", default=str(DEFAULT_OUTPUT_DIR / "pdfs"),
                        help="fallback for archived PDFs: when preview_pdfs/<id>.pdf is gone, "
                             "re-render from the PDF文件 path recorded in the ledger")
    parser.add_argument("--status", default="previewed",
                        help="comma separated ledger statuses to render (default: previewed); "
                             "use completed to re-render already-archived papers")
    parser.add_argument("--render-dir", default=str(DEFAULT_OUTPUT_DIR / "rendered"))
    parser.add_argument("--head", type=int, default=8)
    parser.add_argument("--tail", type=int, default=3)
    parser.add_argument("--dpi", type=int, default=120)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--ids", default="",
                        help="comma separated arXiv IDs to restrict rendering")
    args = parser.parse_args()

    # Filter by --ids BEFORE applying --limit, so a limit counts only the
    # selected papers (otherwise early-test rows in the ledger can crowd out
    # the intended ones).
    statuses = tuple(s.strip() for s in args.status.split(",") if s.strip())
    rows = list_by_status(args.ledger, statuses)
    if args.ids:
        wanted = {x.strip() for x in args.ids.split(",") if x.strip()}
        rows = [r for r in rows if r.get("arxiv_id") in wanted]
    if args.limit is not None:
        rows = rows[: args.limit]
    if not rows:
        print("no previewed papers; ledger stats: {}".format(stats(args.ledger)))
        return

    preview_dir = Path(args.preview_dir)
    pdfs_dir = Path(args.pdfs_dir)
    render_root = Path(args.render_dir)
    zoom = args.dpi / 72.0

    for index, row in enumerate(rows, 1):
        arxiv_id = row.get("arxiv_id") or "unknown"
        pdf_path = preview_dir / (arxiv_id.replace("/", "_") + ".pdf")
        source = "preview"
        if not pdf_path.exists():
            # Preview copy was cleaned up after archiving; re-render from the
            # archived PDF recorded in the ledger instead of hitting arXiv again.
            archived = row.get("pdf_file") or ""
            candidate = pdfs_dir / archived if archived else None
            if candidate and candidate.exists():
                pdf_path = candidate
                source = "pdfs"
            else:
                print("[{}/{}] missing PDF (no preview copy, no archived copy): {}".format(
                    index, len(rows), arxiv_id))
                continue
        out_dir = render_root / arxiv_id.replace("/", "_")
        out_dir.mkdir(parents=True, exist_ok=True)
        try:
            doc = pymupdf.open(pdf_path)
            total = doc.page_count
            picked = selected_pages(total, args.head, args.tail)
            page_files = []
            for page_no in picked:
                page = doc[page_no]
                pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
                target = out_dir / "page_{:02d}.jpg".format(page_no + 1)
                pix.save(str(target))
                page_files.append(target.as_posix())
            doc.close()
            contact = out_dir / "contact_sheet.jpg"
            build_contact_sheet([Path(p) for p in page_files], contact)
            manifest = {
                "arxiv_id": arxiv_id,
                "total_pages": total,
                "head": args.head,
                "tail": args.tail,
                "pages": [Path(p).name for p in page_files],
                "contact_sheet": contact.name,
            }
            (out_dir / "manifest.json").write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            print("[{}/{}] {} from={} pages={} rendered={}".format(
                index, len(rows), arxiv_id, source, total, len(page_files)
            ))
        except Exception as exc:
            print("[{}/{}] render FAIL {}: {}".format(index, len(rows), arxiv_id, exc))

    print("render done; ledger stats: {}".format(stats(args.ledger)))


if __name__ == "__main__":
    main()
