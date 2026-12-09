"""Official PaddleOCR-VL pipeline over a local vLLM server.

Why this is the preferred path on this machine:
    Paddle's *local* VLM inference stalls here (cuLibraryGetModule inside
    cudaLaunchKernel), but with `vl_rec_backend="vllm-server"` only the layout
    model runs in Paddle and every VLM call goes over HTTP. That keeps every
    official feature (layout, tables, cross-page merge, title relevel, image
    export) while avoiding the stall. Measured ~8x faster than the local driver.

Prereq: scripts/start_vllm.sh must be running first:
    bash scripts/start_vllm.sh        # serves on 127.0.0.1:8118
    curl http://127.0.0.1:8118/v1/models   # sanity check

Usage:
    python ocr_vllm.py --input scan.pdf --out ./ocr_out
    python ocr_vllm.py --input page.png --out ./ocr_out
    python ocr_vllm.py --input scan.pdf --out ./ocr_out --pages 1-5
    python ocr_vllm.py --input scan.pdf --out ./ocr_out --separate-pages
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

# 版本与地址统一从 config/versions.env 读（升级时只改那个文件）
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _versions import (  # noqa: E402
    CLIENT_CONCURRENCY,
    PIPELINE_VERSION,
    resolve_served_name,
    vllm_server_url,
)

DEFAULT_SERVER = vllm_server_url()


def _read_source(source):
    if source.startswith(("http://", "https://")):
        with urllib.request.urlopen(source, timeout=90) as resp:
            payload = resp.read()
    else:
        with open(source, "rb") as f:
            payload = f.read()
    return payload, payload[:5] == b"%PDF-"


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


def load_images(source, pages_filter=None, max_render_pixels=2000000):
    """Return (list_of_rgb_arrays, page_numbers) for PDF, image, or URL."""
    payload, is_pdf = _read_source(source)

    if not is_pdf:
        arr = np.array(Image.open(io.BytesIO(payload)).convert("RGB"))
        return [arr], [1]

    import pypdfium2 as pdfium

    from paddlex.inference.utils.pdf_rendering import render_pdf_page_to_numpy

    doc = pdfium.PdfDocument(payload)
    total = len(doc)
    wanted = range(total) if pages_filter is None else pages_filter
    images, numbers = [], []
    for idx in wanted:
        if 0 <= idx < total:
            images.append(
                render_pdf_page_to_numpy(
                    doc[idx], page_index=idx, max_pixels=max_render_pixels
                )
            )
            numbers.append(idx + 1)
    doc.close()
    print(f"[info] pdf pages total={total} selected={len(numbers)}", flush=True)
    return images, numbers


def save_page(page, out_dir, name):
    path = os.path.join(out_dir, name)
    os.makedirs(path, exist_ok=True)

    # Official save handles image export (imgs/*.jpg) but picks its own filename,
    # so write the markdown ourselves for a predictable name.
    page.save_to_markdown(save_path=path)
    md = ""
    if hasattr(page, "_to_markdown"):
        md = (page._to_markdown() or {}).get("markdown_texts", "") or ""
    if not md:
        md = page.get("markdown", "") or ""

    md_path = os.path.join(path, f"{name}.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(md)

    # Drop the auto-named markdown written by save_to_markdown to avoid duplicates.
    for entry in os.listdir(path):
        full = os.path.join(path, entry)
        if os.path.isfile(full) and entry.endswith(".md") and entry != f"{name}.md":
            try:
                os.remove(full)
            except OSError:
                pass

    imgs = 0
    img_dir = os.path.join(path, "imgs")
    if os.path.isdir(img_dir):
        imgs = len(os.listdir(img_dir))
    print(f"[file] {md_path} ({len(md.encode('utf-8'))} bytes, {imgs} images)", flush=True)
    return md_path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, help="PDF path, image path or URL")
    parser.add_argument("--out", required=True)
    parser.add_argument("--server", default=DEFAULT_SERVER)
    parser.add_argument("--pages", default=None, help="Page range, 1-based, e.g. 1-5,8")
    parser.add_argument("--max-render-pixels", type=int, default=2000000)
    parser.add_argument("--concurrency", type=int, default=CLIENT_CONCURRENCY)
    parser.add_argument("--use-layout-deform", action="store_true")
    parser.add_argument("--separate-pages", action="store_true")
    parser.add_argument("--no-merge-tables", action="store_true")
    parser.add_argument("--no-relevel-titles", action="store_true")
    args = parser.parse_args()

    served = resolve_served_name(args.server)
    print(
        f"[info] device={paddle.device.get_device()} backend={args.server} "
        f"pipeline={PIPELINE_VERSION} model={served}",
        flush=True,
    )
    t0 = time.perf_counter()
    pipeline = PaddleOCRVL(
        pipeline_version=PIPELINE_VERSION,
        device="gpu:0",
        vl_rec_backend="vllm-server",
        vl_rec_server_url=args.server,
        vl_rec_api_model_name=served,
        vl_rec_max_concurrency=args.concurrency,
    )
    print(f"[info] pipeline ready {time.perf_counter() - t0:.1f}s", flush=True)

    images, numbers = load_images(
        args.input, parse_page_range(args.pages), args.max_render_pixels
    )
    if not images:
        print("[FAIL] no pages to process", flush=True)
        return 1

    t0 = time.perf_counter()
    try:
        pages = list(
            pipeline.predict(
                images,
                use_layout_deform=args.use_layout_deform,
            )
        )
    except Exception as exc:
        print(f"[FAIL] predict error: {type(exc).__name__}: {exc}", flush=True)
        pipeline.close()
        return 1
    print(
        f"[stage] predict {len(pages)} page(s) in {time.perf_counter() - t0:.1f}s",
        flush=True,
    )

    os.makedirs(args.out, exist_ok=True)
    stem = os.path.splitext(os.path.basename(args.input.split("?")[0]))[0] or "document"

    t_total = time.perf_counter()

    if len(pages) > 1 and not args.separate_pages:
        # Official multi-page restructuring: cross-page tables + title levels.
        t0 = time.perf_counter()
        try:
            restructured = list(
                pipeline.paddlex_pipeline.restructure_pages(
                    pages,
                    merge_tables=not args.no_merge_tables,
                    relevel_titles=not args.no_relevel_titles,
                    concatenate_pages=True,
                    use_doc_postprocess=False,
                )
            )
            print(
                f"[stage] restructure {time.perf_counter() - t0:.1f}s "
                f"-> {len(restructured)} doc(s)",
                flush=True,
            )
            save_page(restructured[0], args.out, stem)
        except Exception as exc:
            print(
                f"[warn] restructure failed ({type(exc).__name__}: {exc}); "
                "falling back to per-page output",
                flush=True,
            )
            for page, num in zip(pages, numbers):
                save_page(page, args.out, f"{stem}_p{num}")
    else:
        for page, num in zip(pages, numbers):
            name = stem if len(pages) == 1 else f"{stem}_p{num}"
            save_page(page, args.out, name)

    print(f"[timing] total={time.perf_counter() - t_total:.1f}s", flush=True)
    pipeline.close()
    print("[done]", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
