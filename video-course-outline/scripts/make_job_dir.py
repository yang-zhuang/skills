# -*- coding: utf-8 -*-
"""建作业目录：<输出根>/<分类>/<BV号>_<短标题>/  —— 一个视频一个作业目录。

用法：
  python make_job_dir.py --root . --list
  python make_job_dir.py --root . --category 心理学 --vid BV1Rgpw6XEDX --title "精读《人生脚本》…"
  python make_job_dir.py --root . --category 求职面试 --vid BV1xxxx --title "…" --name "面试自我介绍"

规则：
  - 分类 = 输出根下的一级目录（中文直白词：心理学 / 求职简历 / 求职面试 / 考研-心理学 / 待分类 …）。
    先 --list 看已有分类，能归就复用，别造近义新分类。
  - 作业目录名 = <vid>_<短标题>（标题洗干净、默认最多 40 字、在标点处截断；--name 可手动指定）。
  - 幂等：目录已存在不覆盖、不删除，只补齐缺的；job.json 记 {category, vid, title}。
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
            "video-course-outline", "__pycache__"}
ILLEGAL = re.compile(r'[\\/:*?"<>|\r\n\t]+')
SEPS = "：；，,、-—·｜| "


def sanitize(s):
    s = ILLEGAL.sub("-", (s or "").strip())
    s = re.sub(r"\s+", " ", s)
    return s.strip(" .-")


def short_title(title, max_len=40):
    s = sanitize(title)
    i = s.find("：")
    if i >= 6:
        # "主标题：副标题/罗列" → 取主标题（如「…心理地位：我好你好；…」→「…心理地位」）
        s = s[:i]
    if len(s) <= max_len:
        return s.rstrip(" .-：；，,、—·｜|") or s
    head = s[:max_len]
    cut = max(head.rfind(c) for c in SEPS)
    if cut >= 8:
        head = head[:cut]
    return head.rstrip(" .-：；，,、—·｜|")[:max_len] or s[:max_len]


def list_categories(root):
    cats = []
    for n in sorted(os.listdir(root)):
        p = os.path.join(root, n)
        if os.path.isdir(p) and not n.startswith(".") and n not in RESERVED:
            jobs = [d for d in glob.glob(os.path.join(p, "*", "job.json"))]
            cats.append((n, len(jobs)))
    return cats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".", help="输出根目录（分类目录的父目录）")
    ap.add_argument("--category", default="", help="分类名（如 心理学 / 求职面试 / 考研-心理学）")
    ap.add_argument("--vid", default="", help="视频 id（如 BV1Rgpw6XEDX），没有可留空")
    ap.add_argument("--title", default="", help="视频标题（用来生成短名）")
    ap.add_argument("--name", default="", help="直接指定作业目录短名（不自动截标题）")
    ap.add_argument("--max-len", type=int, default=40)
    ap.add_argument("--list", action="store_true", help="只列已有分类")
    args = ap.parse_args()

    root = os.path.abspath(args.root)
    if not os.path.isdir(root):
        sys.exit("输出根不存在: " + root)

    if args.list:
        cats = list_categories(root)
        if not cats:
            print("（还没有分类目录）")
        for c, n in cats:
            print("%s/  （%d 个视频）" % (c, n))
        return

    cat = sanitize(args.category)
    if not cat:
        sys.exit("缺 --category。先 --list 看已有分类；确实没有合适的就新建一个中文直白词。")
    if cat in RESERVED:
        sys.exit("分类名不能用保留名: " + cat)
    if os.sep in cat or "/" in cat:
        sys.exit("分类只能一层，不要带路径分隔符: " + cat)

    short = sanitize(args.name) if args.name else short_title(args.title, args.max_len)
    if not short:
        short = sanitize(args.vid) or "未命名视频"
    dirname = ("%s_%s" % (sanitize(args.vid), short)) if args.vid else short

    existed_cats = [c for c, _ in list_categories(root)]
    cat_dir = os.path.join(root, cat)
    job_dir = os.path.join(cat_dir, dirname)
    existed = os.path.isdir(job_dir)
    os.makedirs(job_dir, exist_ok=True)

    job_json = os.path.join(job_dir, "job.json")
    if not os.path.exists(job_json):
        with open(job_json, "w", encoding="utf-8") as f:
            json.dump({"category": cat, "vid": args.vid, "title": args.title,
                       "name": short, "created": datetime.date.today().isoformat()},
                      f, ensure_ascii=False, indent=1)

    if cat not in existed_cats:
        print("新建分类：%s（已有分类：%s）" % (cat, "、".join(existed_cats) or "无"))
    print("作业目录%s：%s" % ("已存在（不覆盖）" if existed else "已建好", job_dir))
    print("JOB_DIR=%s" % job_dir)


if __name__ == "__main__":
    main()
