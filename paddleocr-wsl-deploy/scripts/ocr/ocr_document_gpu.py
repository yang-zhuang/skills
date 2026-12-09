"""Layout-aware PaddleOCR-VL for multi-page PDF and scanned images, on GPU.

Bypasses paddlex's hanging pipeline.predict() while keeping its multi-page
post-processing (cross-page table merge + title relevel).

Pipeline implemented here:
    1. source        -> list of page images (PDF pages rendered via pypdfium2)
    2. PP-DocLayoutV4-> boxes per page (label / coordinate / reading order)
    3. crop + VLM    -> per-block text, prompt chosen by block label
    4. merge         -> merge_tables_across_pages + assign_levels_to_parsing_res
    5. markdown      -> one merged .md (or per-page files with --separate-pages)

Usage (inside WSL, venv activated):
    python ocr_document_gpu.py --input scan.pdf --out ./ocr_out
    python ocr_document_gpu.py --input page.png --out ./ocr_out
    python ocr_document_gpu.py --input scan.pdf --out ./ocr_out --pages 1-5
    python ocr_document_gpu.py --input scan.pdf --out ./ocr_out --no-merge-tables
"""

import argparse
import io
import os
import sys
import time
import urllib.request
from pathlib import Path

import numpy as np
import paddle
from PIL import Image

paddle.set_device("gpu:0")

from paddleocr import PaddleOCRVL  # noqa: E402

# 版本统一从 config/versions.env 读（升级时只改那个文件）
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _versions import PIPELINE_VERSION  # noqa: E402
from paddlex.inference.models.layout_analysis.processors import filter_boxes  # noqa: E402
from paddlex.inference.pipelines.components.common.page_rectify import (  # noqa: E402
    plan_page_correction,
)
from paddlex.inference.pipelines.layout_parsing.merge_table import (  # noqa: E402
    merge_tables_across_pages,
)
from paddlex.inference.pipelines.layout_parsing.title_level import (  # noqa: E402
    assign_levels_to_parsing_res,
)
from paddlex.inference.pipelines.paddleocr_vl.result import PaddleOCRVLBlock  # noqa: E402
from paddlex.inference.pipelines.paddleocr_vl.utils import (  # noqa: E402
    convert_otsl_to_html,
    truncate_repetitive_content,
)

DEFORM_CONF_THRESH = 0.9
DEFORM_MIN_ROLL = 2.0
DEFORM_MIN_SHEAR = 2.0
DEFORM_MIN_KEYSTONE = 2.0

IMAGE_LABELS = {"image", "figure", "seal"}
IGNORE_LABELS = {
    "number",
    "footnote",
    "header",
    "header_image",
    "footer",
    "footer_image",
    "aside_text",
}
TITLE_LABELS = {"doc_title", "paragraph_title"}


# ---------------------------------------------------------------- input loading
def _read_source(source):
    """Return (raw_bytes, is_pdf)."""
    if source.startswith(("http://", "https://")):
        with urllib.request.urlopen(source, timeout=90) as resp:
            payload = resp.read()
    else:
        with open(source, "rb") as f:
            payload = f.read()
    return payload, payload[:5] == b"%PDF-"


def load_pages(source, pages_filter=None, max_render_pixels=2000000):
    """Return [(page_index, rgb_ndarray), ...] for an image, PDF path or URL."""
    payload, is_pdf = _read_source(source)

    if not is_pdf:
        return [(0, np.array(Image.open(io.BytesIO(payload)).convert("RGB")))]

    import pypdfium2 as pdfium

    from paddlex.inference.utils.pdf_rendering import render_pdf_page_to_numpy

    doc = pdfium.PdfDocument(payload)
    total = len(doc)
    wanted = range(total) if pages_filter is None else pages_filter
    pages = []
    for idx in wanted:
        if 0 <= idx < total:
            arr = render_pdf_page_to_numpy(
                doc[idx], page_index=idx, max_pixels=max_render_pixels
            )
            pages.append((idx, arr))
    doc.close()
    print(f"[info] pdf pages total={total} rendered={len(pages)}", flush=True)
    return pages


def parse_page_range(text):
    if not text:
        return None
    out = []
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            out.extend(range(int(a) - 1, int(b)))
        else:
            out.append(int(part) - 1)
    return out


# ------------------------------------------------------------- block extraction
def prompt_for(label, use_chart, use_seal):
    if label == "table":
        return "Table Recognition:"
    if "formula" in label and label != "formula_number":
        return "Formula Recognition:"
    if label == "chart" and use_chart:
        return "Chart Recognition:"
    if label == "seal" and use_seal:
        return "Seal Recognition:"
    return "OCR:"


def sort_by_reading_order(boxes):
    """Order boxes by the model's `order` field, slotting unordered ones by y."""
    ordered = [b for b in boxes if b.get("order") is not None]
    unordered = [b for b in boxes if b.get("order") is None]
    ordered.sort(key=lambda b: b["order"])

    def y_center(box):
        _x1, y1, _x2, y2 = box["coordinate"]
        return (y1 + y2) / 2

    result = list(ordered)
    for box in unordered:
        yc = y_center(box)
        pos = len(result)
        for idx, cand in enumerate(result):
            if y_center(cand) > yc:
                pos = idx
                break
        result.insert(pos, box)
    return result


def crop_box(image, coordinate):
    h, w = image.shape[:2]
    x1, y1, x2, y2 = [int(round(v)) for v in coordinate]
    x1, y1 = max(0, x1), max(0, y1)
    x2, y2 = min(w, x2), min(h, y2)
    if x2 - x1 < 2 or y2 - y1 < 2:
        return None
    return image[y1:y2, x1:x2]


def run_vlm(vl, block_img, prompt, max_pixels, max_new_tokens):
    processor = vl.processor
    model = vl.infer
    pre = processor.preprocess(
        [{"image": block_img, "query": prompt}], max_pixels=max_pixels
    )
    payload = {key: pre[key] for key in pre.keys()}
    payload["max_new_tokens"] = max_new_tokens
    payload["use_cache"] = True
    with paddle.no_grad():
        generated = model.generate(payload)
    texts = processor.postprocess(
        generated, skip_special_tokens=prompt != "Table Recognition:"
    )
    return "\n".join(t for t in texts if isinstance(t, str))


def ocr_page(inner, vl, image, args, page_no, total_pages):
    layout_model = inner.layout_det_model
    det = list(layout_model(image, threshold=args.threshold))
    res = det[0]
    boxes = sort_by_reading_order(filter_boxes(res["boxes"], "rect"))

    # Official cropper: handles quad/polygon shapes and optional page rectification.
    crop_kwargs = {}
    if args.use_layout_deform:
        warp = res.get("warp_params")
        if warp is not None:
            correction = plan_page_correction(
                image.shape,
                warp,
                DEFORM_CONF_THRESH,
                DEFORM_MIN_ROLL,
                DEFORM_MIN_SHEAR,
                DEFORM_MIN_KEYSTONE,
            )
            if correction is not None:
                crop_kwargs = {
                    "page_homography": correction.homography,
                    "rot90_k": correction.rot90_k,
                }
                print(
                    f"[page {page_no}] page rectification applied "
                    f"(rot90_k={correction.rot90_k})",
                    flush=True,
                )

    cropped = inner.crop_by_boxes(image, boxes, "rect", **crop_kwargs)
    print(
        f"[page {page_no}/{total_pages}] layout {len(boxes)} boxes, "
        f"{len(cropped)} cropped",
        flush=True,
    )

    blocks = []
    for idx, item in enumerate(cropped):
        label = item.get("label", "")
        coord = item.get("box", [0, 0, 0, 0])
        crop = item.get("img")

        if label in IMAGE_LABELS and not (label == "seal" and args.use_seal):
            if label in IGNORE_LABELS:
                continue
            blk = PaddleOCRVLBlock(label=label, bbox=coord, content="")
            blk.image = {"path": f"imgs/{label}_{page_no}_{idx}.jpg", "img": None}
            blocks.append(blk)
            continue
        if label in IGNORE_LABELS:
            continue
        if crop is None or getattr(crop, "size", 0) == 0:
            continue

        prompt = prompt_for(label, args.use_chart, args.use_seal)
        t0 = time.perf_counter()
        try:
            text = run_vlm(vl, crop, prompt, args.max_pixels, args.max_new_tokens)
        except Exception as exc:
            print(f"  [{idx + 1}/{len(cropped)}] {label}: VLM error {exc}", flush=True)
            continue
        text = truncate_repetitive_content(
            text, min_count=5000 if label == "table" else 50
        )
        if label == "table":
            html = convert_otsl_to_html(text)
            if html:
                text = html
        print(
            f"  [{idx + 1}/{len(cropped)}] {label}: {time.perf_counter() - t0:.2f}s "
            f"{len(text)} chars",
            flush=True,
        )
        blocks.append(PaddleOCRVLBlock(label=label, bbox=coord, content=text))
    return blocks


# ------------------------------------------------------------------ markdown out
def block_to_markdown(block):
    label = block.label
    content = (block.content or "").strip()

    if label in IMAGE_LABELS:
        path = None
        if isinstance(getattr(block, "image", None), dict):
            path = block.image.get("path")
        return f"![]({path})" if path else ""

    if not content:
        return ""

    if label in TITLE_LABELS:
        level = getattr(block, "title_level", None)
        if level is None:
            level = 0 if label == "doc_title" else 1
        hashes = "#" * min(max(int(level) + 1, 1), 6)
        return f"{hashes} {content}"
    if label == "table":
        return content
    if "formula" in label:
        if content.startswith("$$") or content.startswith("\\["):
            return content
        return f"$$\n{content}\n$$"
    return content


def pages_to_markdown(blocks_by_page, page_offset=1, annotate_pages=True):
    parts = []
    multi = len(blocks_by_page) > 1
    for page_idx, blocks in enumerate(blocks_by_page):
        if multi and annotate_pages:
            parts.append(f"<!-- page {page_idx + page_offset} -->")
        for block in blocks:
            md = block_to_markdown(block)
            if md:
                parts.append(md)
    return "\n\n".join(parts)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, help="PDF path, image path or URL")
    parser.add_argument("--out", required=True, help="Output directory")
    parser.add_argument("--pages", default=None, help="Page range, 1-based, e.g. 1-5,8")
    parser.add_argument("--threshold", type=float, default=0.3)
    parser.add_argument("--max-pixels", type=int, default=1000000)
    parser.add_argument("--max-new-tokens", type=int, default=1024)
    parser.add_argument("--max-render-pixels", type=int, default=2000000)
    parser.add_argument("--use-chart", action="store_true")
    parser.add_argument("--use-seal", action="store_true")
    parser.add_argument(
        "--use-layout-deform",
        action="store_true",
        help="Rectify tilted/curved pages using PP-DocLayoutV4 warp params",
    )
    parser.add_argument("--no-merge-tables", action="store_true")
    parser.add_argument("--no-relevel-titles", action="store_true")
    parser.add_argument("--separate-pages", action="store_true")
    args = parser.parse_args()

    print(f"[info] device={paddle.device.get_device()}", flush=True)
    t0 = time.perf_counter()
    pipeline = PaddleOCRVL(
        pipeline_version=PIPELINE_VERSION, device="gpu:0", vl_rec_max_concurrency=1
    )
    inner = pipeline.paddlex_pipeline
    vl = inner.vl_rec_model
    print(f"[info] models ready {time.perf_counter() - t0:.1f}s", flush=True)
    page_filter = parse_page_range(args.pages)
    t0 = time.perf_counter()
    pages = load_pages(args.input, page_filter, args.max_render_pixels)
    print(
        f"[info] loaded {len(pages)} page(s) in {time.perf_counter() - t0:.1f}s",
        flush=True,
    )
    if not pages:
        print("[FAIL] no pages to process", flush=True)
        return 1

    t_all = time.perf_counter()
    blocks_by_page = []
    for page_no, (_idx, image) in enumerate(pages, start=1):
        t0 = time.perf_counter()
        blocks = ocr_page(inner, vl, image, args, page_no, len(pages))
        blocks_by_page.append(blocks)
        print(
            f"[page {page_no}/{len(pages)}] done in {time.perf_counter() - t0:.1f}s",
            flush=True,
        )

    if len(blocks_by_page) > 1:
        if not args.no_merge_tables:
            t0 = time.perf_counter()
            blocks_by_page = merge_tables_across_pages(blocks_by_page)
            print(f"[stage] merge_tables {time.perf_counter() - t0:.1f}s", flush=True)
        if not args.no_relevel_titles:
            t0 = time.perf_counter()
            blocks_by_page = assign_levels_to_parsing_res(blocks_by_page)
            print(f"[stage] relevel_titles {time.perf_counter() - t0:.1f}s", flush=True)

    os.makedirs(args.out, exist_ok=True)
    stem = os.path.splitext(os.path.basename(args.input.split("?")[0]))[0] or "document"

    if args.separate_pages and len(blocks_by_page) > 1:
        for idx, blocks in enumerate(blocks_by_page):
            path = os.path.join(args.out, f"{stem}_p{idx + 1}.md")
            with open(path, "w", encoding="utf-8") as f:
                f.write(pages_to_markdown([blocks], annotate_pages=False))
        print(f"[file] {len(blocks_by_page)} per-page files under {args.out}", flush=True)
    else:
        md = pages_to_markdown(blocks_by_page)
        path = os.path.join(args.out, f"{stem}.md")
        with open(path, "w", encoding="utf-8") as f:
            f.write(md)
        print(f"[file] {path} ({os.path.getsize(path)} bytes)", flush=True)
        print(f"[preview] {md[:200]!r}", flush=True)

    print(
        f"[timing] total={time.perf_counter() - t_all:.1f}s pages={len(blocks_by_page)}",
        flush=True,
    )
    pipeline.close()
    print("[done]", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
