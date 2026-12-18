# -*- coding: utf-8 -*-
"""建作业目录：<输出根>/<分类>/<UP主>/<BV号>_<短标题>/  —— 一个视频一个作业目录（三级归档）。

用法：
  python make_job_dir.py --root . --list
  python make_job_dir.py --root . --category 心理学 --uploader 寻建自我 --vid BV1Rgpw6XEDX --title "精读《人生脚本》…"
  python make_job_dir.py --root . --category 求职面试 --uploader "某UP" --vid BV1xxxx --title "…" --name "面试自我介绍"

层级（从外到内）：
  1) 分类   = 输出根下一级目录（中文直白词：心理学 / 求职简历 / 求职面试 / 考研-心理学 / 待分类 …）
  2) UP 主  = 分类下一级目录（来自视频元信息 uploader；同名系列视频自然归一堆）
  3) 视频   = 作业目录 <BV号>_<完整标题>（标题**不截断**，只清洗 Windows 非法字符；--no-vid 去掉 BV 号前缀，--max-len N 才截断，--name 手动指定）
规则：
  - 先 --list 看已有分类，能归就复用，别造近义新分类；UP 主名直接用元信息里的 uploader（清洗非法字符）。
  - --uploader 不给 → 落到 UP未知/（不会报错；之后可以 mv 改名）。
  - 幂等：目录已存在不覆盖、不删除；job.json 记 {category, uploader, vid, title, name, created}。
  - 产物都写进这个目录；共享模型仍在 <输出根>/models/，别复制进每个视频。
"""
import argparse
import datetime
import glob
import json
import os
import re
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

RESERVED = {"models", "bin", "scripts", "video", "audio", "frames", ".workbuddy", ".git",
            "video-course-outline", "__pycache__", "UP未知"}
ILLEGAL = re.compile(r'[\\/:*?"<>|\r\n\t]+')
SEPS = "：；，,、-—·｜| "


def sanitize(s):
    s = ILLEGAL.sub("-", (s or "").strip())
    s = re.sub(r"\s+", " ", s)
    return s.strip(" .-")


def short_title(title, max_len=0):
    """标题清洗：默认**不截断**（max_len=0 → 完整标题）；给了 max_len 才按标点截断。"""
    s = sanitize(title)
    if not max_len or len(s) <= max_len:
        return s.rstrip(" .-") or s
    i = s.find("：")
    if i >= 6:
        # 截断模式下先试主标题（「主标题：副标题/罗列」→「主标题」）
        s = s[:i]
    if len(s) <= max_len:
        return s.rstrip(" .-：；，,、—·｜|") or s
    head = s[:max_len]
    cut = max(head.rfind(c) for c in SEPS)
    if cut >= 8:
        head = head[:cut]
    return head.rstrip(" .-：；，,、—·｜|")[:max_len] or s[:max_len]


def count_jobs(cat_dir):
    """分类下的 (视频数, UP 主数)。视频数 = job.json 个数；UP 主数 = 含 job.json 的直接父目录数。"""
    jobs = glob.glob(os.path.join(cat_dir, "**", "job.json"), recursive=True)
    ups = {os.path.dirname(j) for j in jobs if os.path.dirname(os.path.dirname(j)) != cat_dir}
    return len(jobs), len(ups)


def list_categories(root):
    cats = []
    for n in sorted(os.listdir(root)):
        p = os.path.join(root, n)
        if os.path.isdir(p) and not n.startswith(".") and n not in RESERVED:
            cats.append((n, count_jobs(p)))
    return cats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".", help="输出根目录（分类目录的父目录）")
    ap.add_argument("--category", default="", help="分类名（如 心理学 / 求职面试 / 考研-心理学）")
    ap.add_argument("--uploader", default="", help="UP 主名（yt-dlp 元信息的 uploader；空 → UP未知）")
    ap.add_argument("--vid", default="", help="视频 id（如 BV1Rgpw6XEDX），没有可留空")
    ap.add_argument("--title", default="", help="视频标题（用来生成短名）")
    ap.add_argument("--name", default="", help="直接指定作业目录名（不用自动拼的 标题）")
    ap.add_argument("--max-len", type=int, default=0, help="标题最多字数；0=不截断（默认完整标题）")
    ap.add_argument("--no-vid", action="store_true", help="目录名不带 BV 号前缀（默认带，做唯一键）")
    ap.add_argument("--list", action="store_true", help="只列已有分类")
    args = ap.parse_args()

    root = os.path.abspath(args.root)
    if not os.path.isdir(root):
        sys.exit("输出根不存在: " + root)

    if args.list:
        cats = list_categories(root)
        if not cats:
            print("（还没有分类目录）")
        for c, (n, k) in cats:
            print("%s/  （%d 个视频，%d 个 UP 主）" % (c, n, k))
        return

    cat = sanitize(args.category)
    if not cat:
        sys.exit("缺 --category。先 --list 看已有分类；确实没有合适的就新建一个中文直白词。")
    if cat in RESERVED:
        sys.exit("分类名不能用保留名: " + cat)
    if os.sep in cat or "/" in cat:
        sys.exit("分类只能一层，不要带路径分隔符: " + cat)

    up = (sanitize(args.uploader) or "UP未知")[:30]
    short = sanitize(args.name) if args.name else short_title(args.title, args.max_len)
    if not short:
        short = sanitize(args.vid) or "未命名视频"
    dirname = ("%s_%s" % (sanitize(args.vid), short)) if (args.vid and not args.no_vid) else short

    existed_cats = [c for c, _ in list_categories(root)]
    cat_dir = os.path.join(root, cat)
    up_dir = os.path.join(cat_dir, up)
    job_dir = os.path.join(up_dir, dirname)
    existed = os.path.isdir(job_dir)
    os.makedirs(job_dir, exist_ok=True)

    job_json = os.path.join(job_dir, "job.json")
    data = {}
    if os.path.exists(job_json):
        try:
            with open(job_json, encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            data = {}
    data.update({"category": cat, "uploader": args.uploader or up, "vid": args.vid,
                 "title": args.title, "name": short})
    data.setdefault("created", datetime.date.today().isoformat())
    with open(job_json, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)

    if cat not in existed_cats:
        print("新建分类：%s（已有分类：%s）" % (cat, "、".join(existed_cats) or "无"))
    print("作业目录%s：%s" % ("已存在（不覆盖）" if existed else "已建好", job_dir))
    print("JOB_DIR=%s" % job_dir)


if __name__ == "__main__":
    main()
