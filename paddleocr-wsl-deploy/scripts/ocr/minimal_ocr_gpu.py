"""Minimal GPU OCR driver that bypasses paddlex's hanging pipeline orchestration.

Why this exists:
    `pipeline.predict()` stalls inside model.generate, while calling
    processor.preprocess -> model.generate -> processor.postprocess directly
    completes in ~2s on the same GPU with identical tensors. The stall lives in
    the paddlex orchestration layer, not in CUDA.

Usage (inside WSL, venv activated):
    python minimal_ocr_gpu.py --image /path/page.png --out ~/ocr_out
"""

import argparse
import os
import sys
from pathlib import Path
import time

import paddle

paddle.set_device("gpu:0")

from paddleocr import PaddleOCRVL  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _versions import PIPELINE_VERSION  # noqa: E402


def build_pipeline():
    # The pipeline object is used only as a container for the VLM predictor;
    # its predict() path is deliberately not used.
    return PaddleOCRVL(pipeline_version=PIPELINE_VERSION, device="gpu:0", vl_rec_max_concurrency=1)


def ocr_image(pipeline, image_path, max_pixels, max_new_tokens):
    vl = pipeline.paddlex_pipeline.vl_rec_model
    processor = vl.processor
    model = vl.infer

    t0 = time.perf_counter()
    pre = processor.preprocess([{"image": image_path, "query": "OCR:"}], max_pixels=max_pixels)
    payload = {key: pre[key] for key in pre.keys()}
    payload["max_new_tokens"] = max_new_tokens
    payload["use_cache"] = True
    pre_s = time.perf_counter() - t0

    t0 = time.perf_counter()
    with paddle.no_grad():
        generated = model.generate(payload)
    gen_s = time.perf_counter() - t0

    t0 = time.perf_counter()
    texts = processor.postprocess(generated, skip_special_tokens=True)
    post_s = time.perf_counter() - t0

    print(f"[timing] preprocess={pre_s:.2f}s generate={gen_s:.2f}s postprocess={post_s:.2f}s", flush=True)
    return texts


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--max-pixels", type=int, default=1000000)
    parser.add_argument("--max-new-tokens", type=int, default=4096)
    args = parser.parse_args()

    print(f"[info] device={paddle.device.get_device()}", flush=True)
    t0 = time.perf_counter()
    pipeline = build_pipeline()
    print(f"[info] pipeline ready in {time.perf_counter() - t0:.1f}s", flush=True)

    texts = ocr_image(pipeline, args.image, args.max_pixels, args.max_new_tokens)

    os.makedirs(args.out, exist_ok=True)
    full = []
    for idx, item in enumerate(texts):
        print(f"[raw:{idx}] type={type(item).__name__}", flush=True)
        if isinstance(item, str):
            full.append(item)
        elif isinstance(item, dict):
            for key, val in item.items():
                if isinstance(val, str):
                    full.append(val)
                elif isinstance(val, list):
                    full.extend(str(x) for x in val)
        else:
            full.append(str(item))

    text = "\n".join(full)
    out_path = os.path.join(args.out, os.path.splitext(os.path.basename(args.image))[0] + ".md")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(text)

    print(f"[file] {out_path} ({os.path.getsize(out_path)} bytes)", flush=True)
    print(f"[preview] {text[:300]!r}", flush=True)
    pipeline.close()
    print("[done]", flush=True)


if __name__ == "__main__":
    main()
