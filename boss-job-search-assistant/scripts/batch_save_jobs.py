"""一次写入一整页岗位信息，避免逐条跑命令。

读页的人（AI/用户）把这一页的岗位整理成一个 JSON 交给本脚本，脚本一次
写入多层目录，自动去重、遵守每个三级岗位上限。

输入 JSON 两种格式：
  1) 带默认值：{"city":"101200200","third":"100117","source":"浏览器DOM",
                "jobs":[{"title":..,"company":..,"salary":..}, ...]}
  2) 纯数组：[{"title":..,"city":..,"third":..}, ...]

每条 job 可用 third / city 覆盖批次默认值。字段：title/company/salary/
experience/education/tags(数组或逗号串)/jd/url。

用法：
  python batch_save_jobs.py batch.json
  echo '<json>' | python batch_save_jobs.py
  python batch_save_jobs.py batch.json --dry-run     # 只预览不写

依赖：仅标准库，复用同目录 save_job.py。
"""
import argparse
import json
import os
import sys
from datetime import datetime

import save_job as sj


def main():
    ap = argparse.ArgumentParser(description="批量写入一页岗位信息")
    ap.add_argument("json_file", nargs="?", help="批次 JSON 文件；不传则从 stdin 读")
    ap.add_argument("--city", help="本批默认城市编码或名称")
    ap.add_argument("--third", help="本批默认三级岗位编码")
    ap.add_argument("--root", default=sj.DEFAULT_ROOT, help="输出根目录")
    ap.add_argument("--max", type=int, default=sj.MAX_DEFAULT, help="每个三级岗位上限")
    ap.add_argument("--source", default="浏览器DOM", help="来源标记")
    ap.add_argument("--dry-run", action="store_true", help="只预览不写入")
    args = ap.parse_args()

    if args.json_file:
        with open(args.json_file, encoding="utf-8") as f:
            data = json.load(f)
    else:
        data = json.load(sys.stdin)

    if isinstance(data, list):
        batch = data
        default_city, default_third, default_source = args.city, args.third, args.source
    elif isinstance(data, dict):
        batch = data.get("jobs", [])
        default_city = args.city or data.get("city")
        default_third = args.third or data.get("third")
        default_source = data.get("source") or args.source
    else:
        ap.error("JSON 必须是数组或含 jobs 字段的对象")

    jobs_dict = sj.load(sj.JOBS_JSON)
    cities_dict = sj.load(sj.CITIES_JSON)

    count_cache = {}   # third_code -> 当前累计条数
    seen_cache = {}    # leaf_dir -> 已有记录列表

    written = dup = capped = err = 0

    for job in batch:
        title = job.get("title", "")
        third_key = str(job.get("third") or default_third or "")
        city_key = job.get("city_code") or job.get("city") or default_city

        if not third_key or not city_key:
            print(f"  跳过[缺third/city]: {title}")
            err += 1
            continue

        hits = sj.find_third(jobs_dict, third_key)
        if len(hits) != 1:
            print(f"  跳过[三级岗位匹配{len(hits)}个]: {third_key} / {title}")
            err += 1
            continue
        cat, sec, third = hits[0]

        city = sj.find_city(cities_dict, city_key)
        if not city:
            print(f"  跳过[城市未找到]: {city_key} / {title}")
            err += 1
            continue

        d = sj.leaf_dir(args.root, cat, sec, third, city)
        jf = os.path.join(d, "jobs.json")
        if d not in seen_cache:
            seen_cache[d] = sj.load(jf) if os.path.isfile(jf) else []
        recs = seen_cache[d]

        url = job.get("url", "")
        sig = url if url else (title, job.get("company", ""))
        if any((r.get("url", "") if r.get("url", "") else (r.get("title", ""), r.get("company", ""))) == sig for r in recs):
            print(f"  跳过[重复]: {title} @ {job.get('company','')}")
            dup += 1
            continue

        if third["code"] not in count_cache:
            count_cache[third["code"]] = sj.count_all(args.root, jobs_dict, third["code"])
        if args.max > 0 and count_cache[third["code"]] >= args.max:
            print(f"  跳过[已满{args.max}]: {third['name']} / {title}")
            capped += 1
            continue

        tags = job.get("tags", [])
        if not isinstance(tags, list):
            tags = [x.strip() for x in str(tags).split(",") if x.strip()]

        rec = {
            "title": title,
            "company": job.get("company", ""),
            "salary": job.get("salary", ""),
            "experience": job.get("experience", ""),
            "education": job.get("education", ""),
            "tags": tags,
            "jd": job.get("jd", ""),
            "url": url,
            "city": city["name"],
            "city_code": city["code"],
            "third_code": third["code"],
            "source": job.get("source") or default_source,
            "saved_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }

        # 内存里始终记一笔，让同一批次内的后续重复能被识别（dry-run 也要忠实预览）
        recs.append(rec)
        count_cache[third["code"]] += 1

        if not args.dry_run:
            os.makedirs(d, exist_ok=True)
            with open(jf, "w", encoding="utf-8") as f:
                json.dump(recs, f, ensure_ascii=False, indent=2)

        print(f"  存[{third['code']}]: {title} @ {job.get('company','')} ({city['name']})")
        written += 1

    suffix = " [dry-run 未写入]" if args.dry_run else ""
    print(f"完成: 写入{written}  重复{dup}  超上限{capped}  错误{err}{suffix}")


if __name__ == "__main__":
    main()
