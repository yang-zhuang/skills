"""把一条岗位信息写进多层目录：一级/二级/三级岗位/城市/jobs.jsonl。

只在有数据时才创建目录，绝不预建空目录骨架。
每个三级岗位累计上限默认 10 条（数组形式存在 jobs.jsonl 的同级 jobs.json）。

用法：
  # 先查编码对应关系
  python save_job.py --find Java

  # 写入一条岗位（城市用编码或名称，三级用编码）
  python save_job.py 100101 101010100 \
      --title "Java开发工程师" --company "赛沃斯" --salary "15-25K" \
      --experience "3-5年" --education "本科" --tags "Spring Boot,MySQL" \
      --jd "负责后端服务开发" --url "https://www.zhipin.com/job_detail/xxx.html" \
      --source "浏览器DOM"

  # 查看某个三级岗位当前攒了几条
  python save_job.py 100101 --status

依赖：仅标准库。岗位信息靠浏览器读取后填入，脚本不抓取、不登录。
"""
import argparse
import json
import os
import re
from datetime import datetime

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JOBS_JSON = os.path.join(BASE, "references", "job-taxonomy.json")
CITIES_JSON = os.path.join(BASE, "references", "city-taxonomy.json")
DEFAULT_ROOT = os.path.join(BASE, "data", "jobs")
MAX_DEFAULT = 0  # 0 = 不封顶，全部存储；需要限量时传 --max N


def safe(name):
    return re.sub(r'[\\/:*?"<>|]+', "-", name).strip("- ") or "unnamed"


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def find_third(jobs, key):
    """按编码或名称查三级岗位，返回 (一级, 二级, 三级)。"""
    hits = []
    for c in jobs["categories"]:
        for s in c["children"]:
            for t in s["children"]:
                if str(t["code"]) == str(key) or key in t["name"]:
                    hits.append((c, s, t))
    return hits


def find_city(cities, key):
    """按编码或名称查城市（含热门与省份树）。"""
    pool = list(cities["hot"])
    for p in cities["provinces"]:
        pool.extend(p.get("children", []))
    for c in pool:
        if str(c["code"]) == str(key) or c["name"] == key:
            return c
    return None


def leaf_dir(root, cat, sec, third, city):
    return os.path.join(
        root, safe(cat["name"]), safe(sec["name"]),
        f"{third['code']}_{safe(third['name'])}",
        f"{city['code']}_{safe(city['name'])}",
    )


def count_all(root, jobs, third_code):
    """统计该三级岗位在所有城市下累计的岗位数。"""
    total = 0
    for c in jobs["categories"]:
        for s in c["children"]:
            for t in s["children"]:
                if str(t["code"]) != str(third_code):
                    continue
                p3 = os.path.join(root, safe(c["name"]), safe(s["name"]), f"{t['code']}_{safe(t['name'])}")
                if not os.path.isdir(p3):
                    continue
                for city_dir in os.listdir(p3):
                    jf = os.path.join(p3, city_dir, "jobs.json")
                    if os.path.isfile(jf):
                        total += len(load(jf))
    return total


def main():
    ap = argparse.ArgumentParser(description="按层级保存岗位信息")
    ap.add_argument("third", nargs="?", help="三级岗位编码或名称")
    ap.add_argument("city", nargs="?", help="城市编码或名称")
    ap.add_argument("--find", help="搜索三级岗位编码")
    ap.add_argument("--status", action="store_true", help="查看该三级岗位已攒条数")
    ap.add_argument("--root", default=DEFAULT_ROOT, help="输出根目录")
    ap.add_argument("--max", type=int, default=MAX_DEFAULT, help="每个三级岗位累计上限，默认0=不封顶全存")
    # 岗位字段
    ap.add_argument("--title")
    ap.add_argument("--company")
    ap.add_argument("--salary")
    ap.add_argument("--experience")
    ap.add_argument("--education")
    ap.add_argument("--tags")
    ap.add_argument("--jd")
    ap.add_argument("--url")
    ap.add_argument("--source", default="浏览器DOM")
    args = ap.parse_args()

    jobs = load(JOBS_JSON)
    cities = load(CITIES_JSON)

    if args.find:
        hits = find_third(jobs, args.find)
        if not hits:
            print("未找到，试试关键词：", [t["name"] for c in jobs["categories"] for s in c["children"] for t in s["children"] if args.find in t["name"]][:20])
            return
        for c, s, t in hits:
            print(f"{t['code']}  {c['name']} / {s['name']} / {t['name']}  {t.get('href','')}")
        return

    if not args.third:
        ap.error("需给三级岗位编码，或用 --find 查询")

    hits = find_third(jobs, args.third)
    if not hits:
        print("未找到三级岗位：", args.third)
        return
    if len(hits) > 1:
        print("匹配到多个，请用编码：")
        for c, s, t in hits:
            print(f"  {t['code']}  {c['name']}/{s['name']}/{t['name']}")
        return
    cat, sec, third = hits[0]

    if args.status:
        n = count_all(args.root, jobs, third["code"])
        limit = f"/{args.max}" if args.max > 0 else "（不封顶）"
        print(f"{third['code']} {third['name']}: 已攒 {n}{limit} 条")
        return

    city = find_city(cities, args.city) if args.city else None
    if not city:
        ap.error("需给城市编码或名称，可用 --status 先看该岗位已攒条数")

    n = count_all(args.root, jobs, third["code"])
    if args.max > 0 and n >= args.max:
        print(f"已达上限 {args.max} 条，不再写入。当前 {n} 条。")
        return

    d = leaf_dir(args.root, cat, sec, third, city)
    os.makedirs(d, exist_ok=True)
    jf = os.path.join(d, "jobs.json")
    records = load(jf) if os.path.isfile(jf) else []
    rec = {
        "title": args.title or "",
        "company": args.company or "",
        "salary": args.salary or "",
        "experience": args.experience or "",
        "education": args.education or "",
        "tags": [x.strip() for x in (args.tags or "").split(",") if x.strip()],
        "jd": args.jd or "",
        "url": args.url or "",
        "city": city["name"],
        "city_code": city["code"],
        "third_code": third["code"],
        "source": args.source,
        "saved_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    records.append(rec)
    with open(jf, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=2)

    print(f"已写入 [{n+1}/{args.max}]: {d}")
    print(f"  {rec['title']} @ {rec['company']} ({city['name']})")


if __name__ == "__main__":
    main()
