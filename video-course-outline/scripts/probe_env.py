# -*- coding: utf-8 -*-
"""探测环境：Python 包、GPU、ffmpeg 候选、模型目录、conda 环境。

用法：python probe_env.py [--model-dir models/faster-whisper-large-v3]
目的：开工前 10 秒摸清这台机器缺什么，别急着装/建 venv。
"""
import argparse
import glob
import importlib.metadata
import os
import shutil
import subprocess
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

PKGS = ["yt_dlp", "faster_whisper", "ctranslate2", "torch", "huggingface_hub", "av", "onnxruntime"]


def pkg_version(name):
    try:
        return importlib.metadata.version(name.replace("_", "-"))
    except Exception:
        return None


def conda_envs():
    """返回 conda 环境目录列表（尽力而为，失败返回空）。"""
    found = []
    conda = shutil.which("conda")
    if conda:
        try:
            out = subprocess.run([conda, "env", "list", "--json"], capture_output=True, text=True, timeout=60).stdout
            import json
            for p in json.loads(out).get("envs", []):
                if os.path.isdir(p):
                    found.append(p)
        except Exception:
            pass
    # fallback：conda 不在 PATH 时按常见安装位置扫描（注意 Ananconda3 / Anaconda3 两种拼写都可能存在）
    for base in (os.path.expanduser("~/.conda/envs"), r"D:\Ananconda3\envs",
                 r"D:\Anaconda3\envs", r"C:\Anaconda3\envs", r"C:\ProgramData\Anaconda3\envs"):
        if os.path.isdir(base):
            for n in sorted(os.listdir(base)):
                p = os.path.join(base, n)
                if os.path.isdir(p) and p not in found:
                    found.append(p)
    return found


def ffmpeg_candidates():
    """返回 [(来源, exe 路径)]：PATH 里的优先，其次是各 conda 环境 imageio-ffmpeg 自带的二进制。"""
    res = []
    w = shutil.which("ffmpeg")
    if w:
        res.append(("PATH", w))
    for env in conda_envs():
        for pat in (
            os.path.join(env, "Lib", "site-packages", "imageio_ffmpeg", "binaries", "ffmpeg*.exe"),
            os.path.join(env, "lib", "python*", "site-packages", "imageio_ffmpeg", "binaries", "ffmpeg*"),
        ):
            for p in sorted(glob.glob(pat)):
                if os.path.isfile(p):
                    res.append(("conda:" + os.path.basename(env), p))
    return res


def gpu_info():
    try:
        import ctranslate2
        return ctranslate2.get_cuda_device_count()
    except Exception as e:
        return "未知 (%s)" % type(e).__name__


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model-dir", default=os.path.join("models", "faster-whisper-large-v3"))
    args = ap.parse_args()

    print("== Python ==")
    print("exe    :", sys.executable)
    print("version:", sys.version.split()[0])

    print("== 包 ==")
    missing = []
    for name in PKGS:
        v = pkg_version(name)
        print("%-16s %s" % (name, ("OK   " + v) if v else "MISS"))
        if not v:
            missing.append(name)

    print("== GPU ==")
    print("ctranslate2 可见 GPU 数:", gpu_info())

    print("== ffmpeg 候选 ==")
    cands = ffmpeg_candidates()
    if cands:
        for src, p in cands:
            print("[%s] %s" % (src, p))
    else:
        print("未找到 ffmpeg（PATH 无；conda 环境里也没有 imageio_ffmpeg 二进制）。")

    print("== 模型目录 ==")
    md = os.path.abspath(args.model_dir)
    if not os.path.isdir(md):
        # 作业目录里（<根>/<分类>/<视频>/）也能找到 <根>/models/…
        d = os.getcwd()
        for _ in range(6):
            c = os.path.join(d, args.model_dir)
            if os.path.isdir(c):
                md = c
                break
            nd = os.path.dirname(d)
            if nd == d:
                break
            d = nd
    if os.path.isdir(md):
        files = [f for f in os.listdir(md) if os.path.isfile(os.path.join(md, f))]
        total = sum(os.path.getsize(os.path.join(md, f)) for f in files)
        print("OK %s  文件=%d  总大小=%.1f MB" % (md, len(files), total / 1e6))
        if "model.bin" not in files:
            print("  ⚠ 缺 model.bin，模型不完整")
    else:
        print("MISS", md)

    print("== 建议 ==")
    if "yt_dlp" in missing:
        print("- pip install -U yt-dlp")
    if "faster_whisper" in missing:
        print("- pip install -U faster-whisper")
    if not cands:
        print("- 装 ffmpeg：pip install imageio-ffmpeg 后从 site-packages/imageio_ffmpeg/binaries 里取二进制；或系统装 ffmpeg")
    if not os.path.isdir(md):
        print("- 模型未下：见 references/PITFALLS.md「模型下载」——hf-mirror 可能让 huggingface_hub 报错，用 curl 直连 resolve/main")


if __name__ == "__main__":
    main()
