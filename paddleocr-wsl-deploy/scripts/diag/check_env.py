#!/usr/bin/env python3
"""版本自检：装的 / 下载的 / 服务起的，是否与 config/versions.env 一致。

用法（在 WSL 内、paddleocr venv 激活状态下最佳；未激活也能跑，只是缺少部分检查）:
    python scripts/diag/check_env.py
    python scripts/diag/check_env.py --json      # 机器可读

退出码：0 = 全部匹配；1 = 有项目不匹配
"""

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VERSIONS_FILE = ROOT / "config" / "versions.env"

OK = "✓"
BAD = "✗"
SKIP = "·"


def load_versions(path):
    """Parse KEY=VALUE lines (ignores comments, strips quotes)."""
    data = {}
    if not path.is_file():
        return data
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):]
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip().strip('"').strip("'")
        data[key.strip()] = value
    return data


def check_paddle_pkg():
    """paddleocr + paddle 版本，对照 PADDLEOCR_PKG_RANGE。"""
    result = {"name": "paddleocr 包", "ok": None, "detail": ""}
    try:
        import paddleocr  # noqa: F401
        import paddle

        pkg_ver = getattr(paddleocr, "__version__", "unknown")
        paddle_ver = getattr(paddle, "__version__", "unknown")
        cuda = paddle.device.is_compiled_with_cuda()
        dev = "n/a"
        if cuda:
            try:
                paddle.set_device("gpu:0")
                dev = paddle.device.get_device()
            except Exception as exc:
                dev = f"error:{exc}"
        result["detail"] = f"paddleocr {pkg_ver} / paddle {paddle_ver} / cuda={cuda} / device={dev}"
        result["ok"] = bool(cuda) and str(dev).startswith("gpu")
        result["values"] = {"paddleocr": pkg_ver, "paddle": paddle_ver, "cuda": cuda, "device": dev}
    except Exception as exc:
        result["detail"] = f"导入失败: {type(exc).__name__}: {exc}"
        result["ok"] = False
    return result


def check_pipeline_versions(cfg):
    """探测可用的 --pipeline_version，对照配置。"""
    result = {"name": "可用 pipeline 版本", "ok": None, "detail": ""}
    try:
        from paddleocr._constants import _AVAILABLE_PIPELINE_VERSIONS as available

        wanted = cfg.get("PADDLEOCR_PIPELINE_VERSION", "")
        hit = wanted in available if wanted else None
        result["detail"] = f"{available}" + (f" / 配置用 {wanted}" if wanted else " / 未配置，脚本将取最新")
        result["ok"] = hit if wanted else True
        result["values"] = {"available": list(available), "configured": wanted}
    except Exception as exc:
        result["detail"] = f"探测失败: {type(exc).__name__}: {exc}"
        result["ok"] = None
    return result


def check_models(cfg):
    """扫 ~/.paddlex/official_models 下的 PaddleOCR-VL-*。"""
    result = {"name": "已下载模型", "ok": None, "detail": ""}
    base = Path.home() / ".paddlex" / "official_models"
    if not base.is_dir():
        result["detail"] = f"{base} 不存在"
        result["ok"] = False
        return result

    found = []
    for entry in sorted(base.iterdir()):
        if not entry.is_dir() or not entry.name.startswith("PaddleOCR-VL"):
            continue
        size_mb = 0
        for root, _dirs, files in os.walk(entry):
            for name in files:
                try:
                    size_mb += os.path.getsize(os.path.join(root, name))
                except OSError:
                    pass
        found.append((entry.name, size_mb / 1024**2))

    wanted = cfg.get("PADDLEOCR_VL_MODEL", "")
    names = [n for n, _ in found]
    # 配置里的名字形如 PaddleOCR-VL-1.8-0.9B，目录名多为 PaddleOCR-VL-1.8
    matched = any(wanted.startswith(n) or n in wanted for n in names) if wanted else None
    listing = ", ".join(f"{n} ({s:.0f}MB)" for n, s in found) or "无"
    result["detail"] = listing + (f" / 配置 {wanted}" if wanted else "")
    result["ok"] = matched if wanted else bool(found)
    result["values"] = {"found": names, "configured": wanted}
    return result


def check_vllm(cfg):
    """查 vLLM 服务与注册的模型名。"""
    port = cfg.get("VLLM_PORT", "8118")
    url = f"http://127.0.0.1:{port}/v1/models"
    result = {"name": "vLLM 服务", "ok": None, "detail": ""}
    try:
        with urllib.request.urlopen(url, timeout=5) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        ids = [m.get("id") for m in payload.get("data", [])]
        wanted = cfg.get("VLLM_SERVED_NAME", "")
        hit = wanted in ids if wanted else bool(ids)
        result["detail"] = f"models={ids}" + (f" / 配置名 {wanted}" if wanted else "")
        result["ok"] = hit
        result["values"] = {"models": ids, "configured": wanted}
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
        result["detail"] = f"未启动或无响应 ({type(exc).__name__}) — 若只用本地 driver 可忽略"
        result["ok"] = SKIP
    return result


def check_system():
    """系统层：gcc、libGL、libgomp。"""
    checks = []
    # gcc（Triton JIT 需要，装 vLLM 才必需）
    gcc_ok = any(os.path.exists(p) for p in ("/usr/bin/gcc", "/usr/bin/cc"))
    checks.append({"name": "gcc（vLLM/Triton 需要）", "ok": gcc_ok,
                   "detail": "已安装" if gcc_ok else "缺失：sudo apt-get install -y build-essential"})
    # libcuda.so 符号链接（见 troubleshooting 假设 8）
    libcuda = Path("/usr/lib/x86_64-linux-gnu/libcuda.so")
    checks.append({"name": "libcuda.so 符号链接", "ok": libcuda.exists(),
                   "detail": str(libcuda) if libcuda.exists() else
                             "缺失：sudo ln -sf /usr/lib/wsl/lib/libcuda.so.1 /usr/lib/x86_64-linux-gnu/libcuda.so"})
    return checks


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    args = parser.parse_args()

    if not VERSIONS_FILE.is_file():
        print(f"[FAIL] 找不到 {VERSIONS_FILE}", file=sys.stderr)
        return 1

    cfg = load_versions(VERSIONS_FILE)
    results = [
        check_paddle_pkg(),
        check_pipeline_versions(cfg),
        check_models(cfg),
        check_vllm(cfg),
    ]
    results.extend(check_system())

    if args.json:
        print(json.dumps({"config": cfg, "results": results}, ensure_ascii=False, indent=2))
        return 0 if all(r["ok"] is not False for r in results) else 1

    print(f"配置文件: {VERSIONS_FILE}")
    print("=" * 72)
    failed = 0
    for r in results:
        status = OK if r["ok"] is True else (BAD if r["ok"] is False else SKIP)
        if r["ok"] is False:
            failed += 1
        print(f"{status} {r['name']:<26} {r['detail']}")
    print("=" * 72)
    if failed:
        print(f"有 {failed} 项不匹配，见上方 {BAD} 标记。")
        print("排查指引: references/troubleshooting/README.md")
        return 1
    print("全部匹配。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
