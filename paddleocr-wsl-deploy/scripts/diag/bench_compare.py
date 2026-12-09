"""同一输入下对比 CPU / GPU 本地 / vLLM 三种方式的耗时。

严格同条件：
    - 同一张图（默认官方 demo，1524x1368）
    - 同样的 max_pixels / max_new_tokens
    - 同样的版面检测阈值
    - 都跑完整流程（渲染 → 版面 → 逐块 VLM → 组装）

用法：
    python scripts/diag/bench_compare.py --modes cpu --image /path/demo.png
    python scripts/diag/bench_compare.py --modes gpu,vllm
    python scripts/diag/bench_compare.py --modes cpu,gpu,vllm --json out.json

注意：CPU 模式非常慢（同一张图预计 10~20 分钟），建议后台跑。
"""

import argparse
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

import paddle

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from _versions import PIPELINE_VERSION, resolve_served_name, vllm_server_url  # noqa: E402

DEMO_URL = "https://paddle-model-ecology.bj.bcebos.com/paddlex/imgs/demo_image/paddleocr_vl_demo.png"


def ensure_image(image_arg, cache_dir):
    """返回本地图片路径（URL 则下载缓存）。"""
    if not image_arg.startswith(("http://", "https://")):
        return Path(image_arg)

    cache_dir.mkdir(parents=True, exist_ok=True)
    name = image_arg.rsplit("/", 1)[-1] or "demo.png"
    target = cache_dir / name
    if target.is_file() and target.stat().st_size > 0:
        return target
    print(f"[info] downloading {image_arg}", flush=True)
    with urllib.request.urlopen(image_arg, timeout=120) as resp:
        target.write_bytes(resp.read())
    return target


def build_pipeline(device, backend, server):
    from paddleocr import PaddleOCRVL

    paddle.set_device(device)
    kwargs = dict(
        pipeline_version=PIPELINE_VERSION,
        device=device,
        vl_rec_max_concurrency=4,
    )
    if backend == "vllm":
        kwargs.update(
            vl_rec_backend="vllm-server",
            vl_rec_server_url=server,
            vl_rec_api_model_name=resolve_served_name(server),
        )
    return PaddleOCRVL(**kwargs)


def run_one(mode, image_path, max_new_tokens, concurrency_note=""):
    """跑一次完整 OCR，返回 (耗时, 块数, markdown 长度)。"""
    print(f"[stage] === {mode} 开始 {concurrency_note} ===", flush=True)

    t0 = time.perf_counter()
    if mode == "cpu":
        # CPU 模式下版面模型和 VLM 都在 CPU，必须显式指定 device="cpu"
        pipeline = build_pipeline("cpu", "local", None)
    elif mode == "gpu":
        pipeline = build_pipeline("gpu:0", "local", None)
    elif mode == "vllm":
        server = vllm_server_url()
        pipeline = build_pipeline("gpu:0", "vllm", server)
    else:
        raise ValueError(f"unknown mode {mode}")
    build_s = time.perf_counter() - t0

    t0 = time.perf_counter()
    pages = list(pipeline.predict(str(image_path), max_new_tokens=max_new_tokens))
    predict_s = time.perf_counter() - t0

    blocks = sum(len(p.get("parsing_res_list", [])) for p in pages)
    md_len = 0
    for page in pages:
        if hasattr(page, "_to_markdown"):
            md_len += len((page._to_markdown() or {}).get("markdown_texts", "") or "")

    pipeline.close()
    return {
        "mode": mode,
        "build_s": round(build_s, 1),
        "predict_s": round(predict_s, 1),
        "pages": len(pages),
        "blocks": blocks,
        "markdown_chars": md_len,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--modes", default="cpu", help="逗号分隔: cpu,gpu,vllm")
    parser.add_argument("--image", default=DEMO_URL, help="图片路径或 URL（三种模式共用同一张）")
    parser.add_argument("--max-new-tokens", type=int, default=512)
    parser.add_argument("--json", default=None, help="结果写入 json")
    parser.add_argument("--cache-dir", default=os.path.expanduser("~/.cache/bench_images"))
    args = parser.parse_args()

    image_path = ensure_image(args.image, Path(args.cache_dir))
    size_kb = image_path.stat().st_size / 1024
    print(f"[info] 共用输入: {image_path} ({size_kb:.0f} KB)", flush=True)
    print(f"[info] max_new_tokens={args.max_new_tokens}", flush=True)
    print("[info] 三种模式使用完全相同的图片与参数", flush=True)

    results = []
    for mode in [m.strip() for m in args.modes.split(",") if m.strip()]:
        try:
            results.append(run_one(mode, image_path, args.max_new_tokens))
        except Exception as exc:
            results.append({"mode": mode, "error": f"{type(exc).__name__}: {exc}"})
            print(f"[FAIL] {mode}: {type(exc).__name__}: {exc}", flush=True)

    print("\n=== 同条件对比结果 ===", flush=True)
    print(f"{'mode':<8}{'build(s)':>10}{'predict(s)':>12}{'pages':>8}{'blocks':>8}{'md_chars':>10}", flush=True)
    for r in results:
        if "error" in r:
            print(f"{r['mode']:<8}{'FAILED':>10}  {r['error'][:60]}", flush=True)
            continue
        print(
            f"{r['mode']:<8}{r['build_s']:>10}{r['predict_s']:>12}"
            f"{r['pages']:>8}{r['blocks']:>8}{r['markdown_chars']:>10}",
            flush=True,
        )

    if args.json:
        Path(args.json).write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n[file] {args.json}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
