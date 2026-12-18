# -*- coding: utf-8 -*-
"""校验产物是否齐全、数量对不对；可选测 Range 服务器是否真支持 206。

用法：
  python verify.py --root .                     检查文件与计数
  python verify.py --root . --url http://127.0.0.1:8899/课程大纲.html   追加 Range 测试
"""
import argparse
import glob
import json
import os
import re
import sys
import urllib.parse
import urllib.request

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def mb(n):
    return "%.2f MB" % (n / 1e6)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--interval", type=float, default=0, help="均匀帧步长（0=读 frames.json）")
    ap.add_argument("--url", default="", help="课程大纲.html 的可访问 URL，给了就测 Range")
    args = ap.parse_args()
    root = os.path.abspath(args.root)

    ok_all = True

    def report(ok, label, detail=""):
        nonlocal ok_all
        print("[%s] %-28s %s" % ("OK" if ok else "MISS", label, detail))
        if not ok:
            ok_all = False

    # 1 transcript.json
    tp = os.path.join(root, "transcript.json")
    segs = []
    if os.path.isfile(tp):
        d = json.load(open(tp, encoding="utf-8"))
        segs = d.get("segments", [])
        words = sum(len(s.get("words", [])) for s in segs)
        chars = sum(len(s.get("text", "")) for s in segs)
        report(len(segs) > 0, "transcript.json",
               "duration=%.1fs segs=%d words=%d chars=%d (%s)" % (d.get("duration", 0), len(segs), words, chars, mb(os.path.getsize(tp))))
        report(os.path.isfile(os.path.join(root, "transcript.srt")), "transcript.srt", "")
        report(os.path.isfile(os.path.join(root, "transcript.txt")), "transcript.txt", "")
    else:
        report(False, "transcript.json", "缺（先跑 transcribe.py）")

    # 2 frames
    fj = os.path.join(root, "frames", "frames.json")
    interval = args.interval
    if not interval and os.path.isfile(fj):
        interval = json.load(open(fj, encoding="utf-8")).get("interval", 20)
    interval = interval or 20
    unif = sorted(glob.glob(os.path.join(root, "frames", "uniform", "u_*.jpg")))
    scene = sorted(glob.glob(os.path.join(root, "frames", "scene", "s_*.jpg")))
    report(len(unif) > 0, "frames/uniform", "%d 帧（步长 %gs；u_0001=0s, u_%04d=%gs）" % (len(unif), interval, len(unif), (max(len(unif) - 1, 0)) * interval))
    report(True, "frames/scene", "%d 帧（场景切换；0 帧=画面几乎不变）" % len(scene))

    # 3 大纲页
    hp = os.path.join(root, "课程大纲.html")
    if os.path.isfile(hp):
        h = open(hp, encoding="utf-8").read()
        report("function seek(" in h and "__MODS__" not in h, "课程大纲.html",
               "%s，%d 行，含 seek=%s" % (mb(os.path.getsize(hp)), h.count("\n") + 1, "function seek(" in h))
    else:
        report(False, "课程大纲.html", "缺（先跑 build_outline.py）")
    report(os.path.isfile(os.path.join(root, "课程大纲.md")), "课程大纲.md", "")
    gp = os.path.join(root, "课程大纲图文.md")
    if os.path.isfile(gp):
        gtxt = open(gp, encoding="utf-8").read()
        imgs = re.findall(r"!\[[^\]]*\]\(([^)]+)\)", gtxt)
        miss = [i for i in imgs if not os.path.isfile(os.path.join(root, urllib.parse.unquote(i)))]
        report(len(imgs) > 0 and not miss, "课程大纲图文.md",
               "%s，%d 张图（缺 %d），<details>=%s" % (mb(os.path.getsize(gp)), len(imgs), len(miss), "<details>" in gtxt))
    else:
        report(False, "课程大纲图文.md", "缺（先跑 build_outline.py）")

    # 4 视频
    vids = sorted(glob.glob(os.path.join(root, "video", "*.mp4"))) + sorted(glob.glob(os.path.join(root, "video", "*.webm")))
    if vids:
        report(True, "video", "%s (%s)" % (os.path.basename(vids[0])[:40], mb(os.path.getsize(vids[0]))))
    else:
        report(False, "video", "缺（先下载）")

    # 5 Range 测试
    if args.url:
        try:
            req = urllib.request.Request(args.url, headers={"Range": "bytes=0-1023"})
            r = urllib.request.urlopen(req, timeout=10)
            body = r.read()
            good = (r.status == 206 and (r.headers.get("Accept-Ranges") == "bytes"))
            report(good, "Range(html)", "status=%d Accept-Ranges=%s len=%d" % (r.status, r.headers.get("Accept-Ranges"), len(body)))
        except Exception as e:
            report(False, "Range(html)", "请求失败: %s" % e)

    print("\n== %s ==" % ("全部通过" if ok_all else "有缺失，见上面 MISS 行"))
    sys.exit(0 if ok_all else 1)


if __name__ == "__main__":
    main()
