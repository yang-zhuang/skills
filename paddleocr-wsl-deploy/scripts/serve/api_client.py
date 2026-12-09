"""PaddleOCR-VL 服务的端到端客户端（可直接运行，无需改代码）。

能做什么：
    把本地 PDF / 扫描图片 / 手机拍的文档照片 上传到 OCR 服务，
    等待解析完成，下载并解压结果（Markdown + 文档内嵌图片）。

前提：
    - 服务端已启动：python scripts/serve/ocr_server.py --host 0.0.0.0 --port 8200
    - 本机装了 requests（pip install requests）

用法：
    # 单个 PDF
    python scripts/serve/api_client.py --file 合同.pdf

    # 扫描图片
    python scripts/serve/api_client.py --file 扫描件.jpg --out ./结果

    # 手机拍的倾斜文档（开启矫正，服务端慢一些）
    python scripts/serve/api_client.py --file 拍照.png --deform

    # 指定局域网服务器
    python scripts/serve/api_client.py --file a.pdf --server http://192.168.110.71:8200

    # 批量
    python scripts/serve/api_client.py --file a.pdf b.jpg c.png

退出码：0 = 全部成功；1 = 有失败。
"""

import argparse
import io
import sys
import time
import zipfile
from pathlib import Path

try:
    import requests
except ImportError:
    print("[FAIL] 缺少 requests：pip install requests", file=sys.stderr)
    sys.exit(1)

SUPPORTED = {".pdf", ".png", ".jpg", ".jpeg", ".bmp", ".webp"}
DEFAULT_SERVER = "http://127.0.0.1:8200"


def check_health(base):
    """先确认服务端和 vLLM 后端都活着，避免上传后才失败。"""
    try:
        r = requests.get(f"{base}/api/health", timeout=10)
        r.raise_for_status()
        info = r.json()
    except Exception as exc:
        print(f"[FAIL] 连不上服务 {base}: {type(exc).__name__}: {exc}", file=sys.stderr)
        return False

    if not info.get("vllm_backend"):
        print(f"[FAIL] 服务在线但 vLLM 后端不可用: {info.get('vllm_detail')}", file=sys.stderr)
        print("       服务端起 vLLM: bash scripts/serve/start_vllm.sh", file=sys.stderr)
        return False
    print(f"[ok] 服务 {base} / pipeline {info.get('pipeline_version')} / "
          f"{info.get('vllm_detail')}")
    return True


def ocr_one(base, path, out_dir, deform=False, timeout_s=1800):
    """上传一个文件，轮询到完成，下载并解压。返回 (成功?, 结果目录)。"""
    path = Path(path)
    if not path.is_file():
        print(f"[FAIL] 文件不存在: {path}", file=sys.stderr)
        return False, None
    if path.suffix.lower() not in SUPPORTED:
        print(f"[FAIL] 不支持的格式 {path.suffix}（支持 {sorted(SUPPORTED)}）", file=sys.stderr)
        return False, None

    size_mb = path.stat().st_size / 1024 / 1024
    print(f"\n[1/4] 上传 {path.name} ({size_mb:.1f} MB) ...", flush=True)
    t0 = time.perf_counter()
    try:
        with open(path, "rb") as f:
            r = requests.post(
                f"{base}/api/ocr",
                files={"file": (path.name, f)},
                data={"use_layout_deform": "true" if deform else "false"},
                timeout=300,
            )
        r.raise_for_status()
        job_id = r.json()["job_id"]
    except Exception as exc:
        print(f"[FAIL] 上传失败: {type(exc).__name__}: {exc}", file=sys.stderr)
        return False, None
    print(f"      job_id = {job_id}", flush=True)

    print("[2/4] 等待解析 ...", flush=True)
    last = None
    while True:
        elapsed = time.perf_counter() - t0
        if elapsed > timeout_s:
            print(f"[FAIL] 超时 {timeout_s}s", file=sys.stderr)
            return False, None
        time.sleep(2)
        try:
            s = requests.get(f"{base}/api/status/{job_id}", timeout=15).json()
        except Exception as exc:
            print(f"      [warn] 查询失败，重试: {type(exc).__name__}", flush=True)
            continue

        status = s.get("status")
        if status == "running":
            progress = s.get("progress") or "处理中"
            if progress != last:
                print(f"      {elapsed:5.1f}s  {progress}", flush=True)
                last = progress
            continue
        if status == "queued":
            if last != "queued":
                print(f"      {elapsed:5.1f}s  排队中（前面有任务）", flush=True)
                last = "queued"
            continue
        if status == "error":
            print(f"[FAIL] {s.get('error')}", file=sys.stderr)
            return False, None
        if status == "done":
            print(f"      完成 {elapsed:.1f}s，{s.get('pages')} 页", flush=True)
            break

    print("[3/4] 下载结果 ...", flush=True)
    try:
        r = requests.get(f"{base}/api/download/{job_id}", timeout=600)
        r.raise_for_status()
    except Exception as exc:
        print(f"[FAIL] 下载失败: {type(exc).__name__}: {exc}", file=sys.stderr)
        return False, None

    print("[4/4] 解压 ...", flush=True)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
        zf.extractall(out_dir)
        names = zf.namelist()

    md_files = [n for n in names if n.endswith(".md")]
    img_files = [n for n in names if Path(n).suffix.lower() in {".jpg", ".jpeg", ".png"}]
    print(f"      共 {len(names)} 个文件：{len(md_files)} 个 md，{len(img_files)} 张图", flush=True)

    for md in md_files:
        full = out_dir / md
        text = full.read_text(encoding="utf-8")
        print(f"\n  ── {full}  ({len(text)} 字符) ──")
        for line in text.splitlines()[:6]:
            print(f"  │ {line[:80]}")
        if len(text.splitlines()) > 6:
            print(f"  │ ... 共 {len(text.splitlines())} 行")
    for img in img_files[:3]:
        print(f"  [img] {out_dir / img} ({(out_dir / img).stat().st_size} 字节)")

    return True, out_dir


def main():
    parser = argparse.ArgumentParser(description="PaddleOCR-VL 端到端客户端")
    parser.add_argument("--file", nargs="+", required=True, help="PDF / 图片，可多个")
    parser.add_argument("--out", default="./ocr_result", help="结果输出目录")
    parser.add_argument("--server", default=DEFAULT_SERVER, help="服务地址")
    parser.add_argument("--deform", action="store_true", help="矫正拍照倾斜页面")
    parser.add_argument("--timeout", type=int, default=1800, help="单文件超时秒数")
    args = parser.parse_args()

    base = args.server.rstrip("/")
    if not check_health(base):
        return 1

    ok = 0
    failed = []
    for f in args.file:
        success, _ = ocr_one(base, f, args.out, deform=args.deform, timeout_s=args.timeout)
        if success:
            ok += 1
        else:
            failed.append(f)

    print(f"\n=== 完成 {ok}/{len(args.file)} ===")
    if failed:
        print(f"失败: {failed}", file=sys.stderr)
        return 1
    print(f"结果目录: {Path(args.out).resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
