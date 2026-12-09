"""Test the official PaddleOCR-VL pipeline with vLLM as the VLM backend.

Pipeline no longer uses Paddle's local VLM path, which is what stalled on this
machine. Layout detection still runs locally; VLM calls go over HTTP.

Prereq: scripts/start_vllm.sh running on 127.0.0.1:8118.
"""

import os
import sys
import time
from pathlib import Path

import paddle

paddle.set_device("gpu:0")

from paddleocr import PaddleOCRVL  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _versions import PIPELINE_VERSION, vllm_server_url  # noqa: E402

SERVER = vllm_server_url()
IMAGE = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser("~/tiny_test.png")
OUT = sys.argv[2] if len(sys.argv) > 2 else os.path.expanduser("~/vllm_out")


def main():
    print(f"[info] backend=vllm-server image={IMAGE}", flush=True)
    t0 = time.perf_counter()
    pipeline = PaddleOCRVL(
        pipeline_version=PIPELINE_VERSION,
        device="gpu:0",
        vl_rec_backend="vllm-server",
        vl_rec_server_url=SERVER,
        vl_rec_max_concurrency=4,
    )
    print(f"[info] pipeline ready {time.perf_counter() - t0:.1f}s", flush=True)

    t0 = time.perf_counter()
    try:
        pages = list(pipeline.predict(IMAGE))
        elapsed = time.perf_counter() - t0
        print(f"[result] PREDICT_DONE {elapsed:.1f}s pages={len(pages)}", flush=True)
    except Exception as exc:
        print(f"[result] error={type(exc).__name__}: {exc}", flush=True)
        pipeline.close()
        return

    for i, page in enumerate(pages):
        keys = list(page.keys())
        print(f"[page] {i} keys={keys}", flush=True)
        blocks = page.get("parsing_res_list", [])
        print(f"[page] {i} blocks={len(blocks)}", flush=True)
        for blk in blocks[:5]:
            print(f"  [block] {blk.label} content={ (blk.content or '')[:80]!r}", flush=True)

        # markdown is computed on demand; save_to_markdown is the public route.
        import os

        os.makedirs(OUT, exist_ok=True)
        page.save_to_markdown(save_path=OUT)
        html_or_md = page._to_markdown() if hasattr(page, "_to_markdown") else {}
        md = (html_or_md or {}).get("markdown_texts", "")
        print(f"[page] {i} markdown_len={len(md)}", flush=True)
        if i == 0 and md:
            print(f"[preview] {md[:300]!r}", flush=True)

    produced = []
    import os as _os

    for root, _dirs, files in _os.walk(OUT):
        for name in files:
            produced.append(_os.path.join(root, name))
    for path in produced:
        print(f"[file] {path} ({_os.path.getsize(path)} bytes)", flush=True)

    pipeline.close()
    print("[done]", flush=True)


if __name__ == "__main__":
    main()
