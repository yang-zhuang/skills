# -*- coding: utf-8 -*-
"""抽帧：均匀采样（画面核对/胶卷条）+ 场景切换检测（判断画面信息量）。

用法：
  python frames.py --video video/xxx.mp4 --out frames --ffmpeg bin/ffmpeg.exe --interval 20 --scene-threshold 0.28

产物（<out> 目录下）：
  uniform/u_0001.jpg …   每 interval 秒 1 帧；时间映射 t = (序号-1) * interval
  scene/s_0001.jpg …     场景切换帧；时间见 scenes.txt
  scenes.txt             每帧 pts_time（ffmpeg metadata=print 输出）
  frames.json            {interval, uniform_count, scene_count, scene_times, video}
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def run_ffmpeg(cmd, cwd, logpath):
    """跑 ffmpeg，stdout+stderr 合并写进日志（progress 带 \\r，写文件无碍）。"""
    with open(logpath, "w", encoding="utf-8", errors="replace") as lf:
        p = subprocess.run(cmd, cwd=cwd, stdout=lf, stderr=subprocess.STDOUT)
    return p.returncode


def clean_jpgs(d):
    for p in glob.glob(os.path.join(d, "*.jpg")):
        try:
            os.remove(p)
        except OSError:
            pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True, help="视频文件路径（相对或绝对）")
    ap.add_argument("--out", default="frames", help="输出目录（默认 frames）")
    ap.add_argument("--ffmpeg", default="ffmpeg", help="ffmpeg 可执行文件（probe_env.py 会告诉你路径）")
    ap.add_argument("--interval", type=float, default=20, help="均匀抽帧间隔秒（默认 20）")
    ap.add_argument("--scene-threshold", type=float, default=0.28, help="场景切换阈值（默认 0.28）")
    ap.add_argument("--width", type=int, default=1024, help="帧宽（默认 1024，高按比例）")
    ap.add_argument("--quality", type=int, default=3, help="jpeg -q:v（默认 3）")
    ap.add_argument("--only", choices=["both", "uniform", "scene"], default="both")
    args = ap.parse_args()

    video = os.path.abspath(args.video)
    if not os.path.isfile(video):
        sys.exit("视频不存在: " + video)
    out = os.path.abspath(args.out)
    udir = os.path.join(out, "uniform")
    sdir = os.path.join(out, "scene")
    os.makedirs(udir, exist_ok=True)
    os.makedirs(sdir, exist_ok=True)

    ffmpeg = args.ffmpeg
    if os.sep in ffmpeg or "/" in ffmpeg:
        ffmpeg = os.path.abspath(ffmpeg)
        if not os.path.isfile(ffmpeg):
            sys.exit("ffmpeg 不存在: " + ffmpeg)

    info = {"interval": args.interval, "uniform_count": 0, "scene_count": 0, "scene_times": [], "video": video}

    if args.only in ("both", "uniform"):
        clean_jpgs(udir)
        vf = "fps=1/%g,scale=%d:-1" % (args.interval, args.width)
        cmd = [ffmpeg, "-hide_banner", "-y", "-i", video, "-vf", vf, "-q:v", str(args.quality), "uniform/u_%04d.jpg"]
        rc = run_ffmpeg(cmd, out, os.path.join(out, "_uniform.log"))
        n = len(glob.glob(os.path.join(udir, "u_*.jpg")))
        info["uniform_count"] = n
        print("uniform: %d 帧 (rc=%d) -> %s" % (n, rc, udir))
        if n:
            print("  时间映射: u_0001 = 0s, u_%04d = %gs, 步长 %gs"
                  % (n, (n - 1) * args.interval, args.interval))

    if args.only in ("both", "scene"):
        clean_jpgs(sdir)
        scenes_txt = os.path.join(out, "scenes.txt")
        if os.path.exists(scenes_txt):
            os.remove(scenes_txt)
        # 关键：在 out 目录里用相对文件名 scenes.txt，避免中文绝对路径破坏 filter 解析
        vf = "select='gt(scene,%g)',metadata=print:file=scenes.txt,scale=%d:-1" % (args.scene_threshold, args.width)
        cmd = [ffmpeg, "-hide_banner", "-y", "-i", video, "-vf", vf, "-fps_mode", "vfr", "-q:v", str(args.quality), "scene/s_%04d.jpg"]
        rc = run_ffmpeg(cmd, out, os.path.join(out, "_scene.log"))
        n = len(glob.glob(os.path.join(sdir, "s_*.jpg")))
        times = []
        if os.path.exists(scenes_txt):
            with open(scenes_txt, encoding="utf-8", errors="replace") as f:
                times = [float(x) for x in re.findall(r"pts_time:([0-9.]+)", f.read())]
        info["scene_count"] = n
        info["scene_times"] = times
        print("scene: %d 帧 (rc=%d)，切换时间点: %s" % (n, rc, times if len(times) <= 20 else str(times[:20]) + " …"))

    with open(os.path.join(out, "frames.json"), "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False, indent=1)
    print("frames.json ->", os.path.join(out, "frames.json"))


if __name__ == "__main__":
    main()
