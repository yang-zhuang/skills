#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""常驻后台自动采集：用户只管正常浏览 BOSS，脚本全程自己记录，零交互。

启动一次后一直跑，直到 Ctrl+C。它做三件事：
1. 列表变化（滚动加载/切城市/筛选）→ 从 Vue 内存 jobList 采基础信息入库；
2. 用户点开岗位 → jobDetail.encryptId 变化 → 把 JD 补写到那条已有记录；
3. 全程按 jobId 去重，浏览再快也不重复写。

只读页面已加载的数据，不点击、不滚动、不输入、不碰账号。

用法：
  python auto_collect.py                      # 默认 1 秒轮询，采到 data/jobs/
  python auto_collect.py --interval 0.5       # 浏览很快时缩短间隔
  python auto_collect.py --max 10             # 每个三级岗位上限
  python auto_collect.py --status             # 只看当前状态后退出

心跳日志：data/auto_collect/heartbeat.log（每 30 秒一行，含采集计数）。
依赖：websocket-client；复用同目录 cdp_collect.py / save_job.py。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import save_job as sj
from cdp_collect import get_tabs, find_boss_tab, evaluate, match_third, decode_salary

BASE = os.path.dirname(HERE)
STATE_DIR = os.path.join(BASE, "data", "auto_collect")
STATE_FILE = os.path.join(STATE_DIR, "state.json")
HEARTBEAT = os.path.join(STATE_DIR, "heartbeat.log")

# 页面探针：一次读出列表 + 详情 + 当前筛选，全部是已加载的数据
SNAPSHOT_JS = r"""(() => {
  const app = document.querySelector('#app') || document.body.firstElementChild;
  const seen = new Set();
  let page = null;
  function find(v) {
    if (!v || seen.has(v)) return;
    seen.add(v);
    if (v.$options && v.$options.name === 'PageJobs') { page = v; return; }
    if (v.$children) for (const c of v.$children) { find(c); if (page) return; }
  }
  find(app.__vue__);
  if (!page) return { error: 'PageJobs not found', url: location.href };
  const d = page._data;
  const jl = d.jobList || [];
  const ji = (d.jobDetail && d.jobDetail.jobInfo) || {};
  const desc = document.querySelector('.job-detail-body p.desc, .job-detail-body .desc');
  const fd = d.formData || {};
  return {
    url: location.href,
    city: String(fd.city || ''),
    jobs: jl.map(j => ({
      id: j.encryptJobId || '',
      title: j.jobName || '',
      company: j.brandName || '',
      salary: j.salaryDesc || '',
      tags: j.jobLabels || [],
      experience: j.jobExperience || '',
      education: j.jobDegree || '',
      cityCode: String(j.city || ''),
      cityName: j.cityName || '',
      industry: j.brandIndustry || '',
      scale: j.brandScaleName || '',
      stage: j.brandStageName || '',
      skills: j.skills || []
    })),
    detailId: ji.encryptId || '',
    detailTitle: ji.jobName || '',
    jd: desc ? (desc.innerText || '').slice(0, 8000) : ''
  };
})()"""


def log(msg: str):
    line = "[%s] %s" % (datetime.now().strftime("%H:%M:%S"), msg)
    print(line, flush=True)
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        with open(HEARTBEAT, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def load_state() -> dict:
    default = {"seen_ids": {}, "jd_ids": [], "skipped_ids": [],
               "counts": {"new": 0, "jd": 0, "dup": 0, "skipped": 0}}
    if os.path.isfile(STATE_FILE):
        try:
            with open(STATE_FILE, encoding="utf-8") as f:
                old = json.load(f)
            # 兼容旧格式：缺哪个键补哪个，counts 里的子键也补齐
            for k, v in default.items():
                if k not in old:
                    old[k] = v
            for k, v in default["counts"].items():
                if k not in old["counts"]:
                    old["counts"][k] = v
            return old
        except (OSError, ValueError):
            pass
    return default


def save_state(state: dict):
    os.makedirs(STATE_DIR, exist_ok=True)
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    os.replace(tmp, STATE_FILE)


def find_record_file(root: str, job_id: str):
    """在所有 jobs.json 里按 url 里的 jobId 找记录，返回 (文件路径, 索引, 记录)。"""
    if not os.path.isdir(root):
        return None
    for dirpath, _, files in os.walk(root):
        if "jobs.json" not in files:
            continue
        p = os.path.join(dirpath, "jobs.json")
        try:
            with open(p, encoding="utf-8") as f:
                recs = json.load(f)
        except (OSError, ValueError):
            continue
        for i, r in enumerate(recs):
            if job_id and job_id in str(r.get("url", "")):
                return p, i, r
    return None


def base_record(j, title, jid, url):
    """构造岗位记录的基础字段（归类目录由调用方决定）。"""
    return {
        "title": title,
        "company": j.get("company", ""),
        "salary": decode_salary(j.get("salary", "")),
        "experience": j.get("experience", ""),
        "education": j.get("education", ""),
        "tags": j.get("tags", []),
        "jd": "",                      # 等用户点开时补写
        "url": url,
        "industry": j.get("industry", ""),
        "scale": j.get("scale", ""),
        "stage": j.get("stage", ""),
        "source": "CDP常驻自动采集",
        "saved_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


def append_record(d, rec, jid, state, args):
    """把记录追加到目录的 jobs.json，按 url 去重。返回 'new' / 'dup'。"""
    os.makedirs(d, exist_ok=True)
    jf = os.path.join(d, "jobs.json")
    try:
        with open(jf, encoding="utf-8") as f:
            recs = json.load(f)
    except (OSError, ValueError):
        recs = []
    if any(r.get("url") == rec["url"] for r in recs):
        state["counts"]["dup"] += 1
        if jid:
            state["seen_ids"][jid] = rec["url"]
        return "dup"
    recs.append(rec)
    with open(jf, "w", encoding="utf-8") as f:
        json.dump(recs, f, ensure_ascii=False, indent=2)
    state["counts"]["new"] += 1
    if jid:
        state["seen_ids"][jid] = rec["url"]
    return "new"


def write_unclassified(j, title, jid, url, city, reason, state, args):
    """匹配不上职位字典/城市的岗位，进 _未分类 兜底目录，不丢弃也不瞎归。"""
    city_name = city["name"] if city else "未知城市"
    city_code = city["code"] if city else ""
    city_dir = "%s_%s" % (city_code, sj.safe(city_name)) if city_code else sj.safe(city_name)
    d = os.path.join(args.root, "_未分类", city_dir)
    rec = base_record(j, title, jid, url)
    rec.update({
        "city": city_name,
        "city_code": city_code,
        "third_code": "",
        "third_name": "",
        "unclassified_reason": reason,
    })
    status = append_record(d, rec, jid, state, args)
    if status == "new":
        log("  未分类[%s] %s | %s" % (reason, title[:30], city_name))
    return status


def ingest_new_job(j, city_default: str, state: dict, args) -> str:
    """把一条新岗位入库，返回状态标记。"""
    title = j.get("title", "")
    jid = j.get("id", "")
    url = "https://www.zhipin.com/job_detail/%s.html" % jid if jid else ""

    # 去重：全局 jobId（已入库的不再重复处理）
    if jid and jid in state["seen_ids"]:
        state["counts"]["dup"] += 1
        return "dup"

    jobs_dict = sj.load(sj.JOBS_JSON)
    cities_dict = sj.load(sj.CITIES_JSON)
    city_code = j.get("cityCode") or city_default
    city = sj.find_city(cities_dict, city_code) if city_code else None

    third = match_third(title)[0]
    hits = sj.find_third(jobs_dict, third) if third else []
    # 匹配不上字典 / 编码歧义 / 城市缺失，一律进 _未分类，不丢弃
    if len(hits) != 1 or not city:
        reason = "no_third" if not third else ("ambiguous" if len(hits) != 1 else "no_city")
        return write_unclassified(j, title, jid, url, city, reason, state, args)

    cat, sec, third_node = hits[0]
    if args.max > 0 and sj.count_all(args.root, jobs_dict, third_node["code"]) >= args.max:
        # 达到用户设的上限时也进未分类，而不是丢弃（max=0 时不会走到这）
        return write_unclassified(j, title, jid, url, city, "capped", state, args)

    d = sj.leaf_dir(args.root, cat, sec, third_node, city)
    rec = base_record(j, title, jid, url)
    rec.update({
        "city": city["name"],
        "city_code": city["code"],
        "third_code": third_node["code"],
    })
    status = append_record(d, rec, jid, state, args)
    if status == "new":
        log("  新增 %s | %s | %s" % (third_node["code"], title[:30], city["name"]))
    return status


def attach_jd(detail_id: str, jd: str, state: dict, args) -> str:
    """把 JD 补写到已存在的岗位记录。"""
    if not detail_id or not jd or detail_id in state["jd_ids"]:
        return "skip"
    hit = find_record_file(args.root, detail_id)
    if not hit:
        return "not_saved"       # 该岗位尚未入库（如列表里没采到），不硬塞
    p, i, r = hit
    try:
        with open(p, encoding="utf-8") as f:
            recs = json.load(f)
        recs[i]["jd"] = jd
        recs[i]["jd_saved_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(recs, f, ensure_ascii=False, indent=2)
    except (OSError, ValueError, IndexError):
        return "error"
    state["jd_ids"].append(detail_id)
    state["counts"]["jd"] += 1
    log("  JD 补写 %d 字 | %s" % (len(jd), recs[i].get("title", "")[:30]))
    return "ok"


def main():
    ap = argparse.ArgumentParser(description="常驻后台自动采集 BOSS 岗位")
    ap.add_argument("--interval", type=float, default=0.3, help="轮询间隔秒，默认 0.3（快速浏览也不漏 JD）")
    ap.add_argument("--max", type=int, default=0, help="每个三级岗位上限，默认0=不封顶全存；超限的进_未分类不丢弃")
    ap.add_argument("--root", default=sj.DEFAULT_ROOT, help="输出根目录")
    ap.add_argument("--status", action="store_true", help="只打印状态后退出")
    args = ap.parse_args()

    state = load_state()
    if args.status:
        c = state["counts"]
        print("已记录岗位 %d 条，已补 JD %d 条" % (len(state["seen_ids"]), len(state["jd_ids"])))
        print("累计: 新增%d  JD%d  重复%d  跳过%d" % (c["new"], c["jd"], c["dup"], c["skipped"]))
        return

    os.makedirs(STATE_DIR, exist_ok=True)
    limit_txt = "不封顶" if args.max <= 0 else str(args.max)
    log("启动：间隔%.1fs 上限%s 根目录%s" % (args.interval, limit_txt, args.root))
    log("提示：Ctrl+C 停止；状态文件 %s" % STATE_FILE)

    last_city = None
    last_detail = None
    last_log = time.time()
    consecutive_err = 0

    try:
        while True:
            try:
                tabs = get_tabs()
                tab = find_boss_tab(tabs)
                if not tab:
                    time.sleep(args.interval)
                    continue
                snap = evaluate(tab["webSocketDebuggerUrl"], SNAPSHOT_JS, timeout=10)
            except Exception as e:
                consecutive_err += 1
                if consecutive_err == 1 or consecutive_err % 30 == 0:
                    log("读取失败(第%d次): %s" % (consecutive_err, str(e)[:120]))
                time.sleep(args.interval)
                continue

            consecutive_err = 0
            if not isinstance(snap, dict) or snap.get("error"):
                time.sleep(args.interval)
                continue

            city_default = snap.get("city", "") or last_city or ""
            if snap.get("city") and snap["city"] != last_city:
                last_city = snap["city"]
                log("城市切换 → %s" % last_city)

            # 1) 新岗位入库（列表里每条都过一遍，靠 seen_ids 去重）
            for j in snap.get("jobs", []):
                if j.get("id") and j["id"] in state["seen_ids"]:
                    continue
                ingest_new_job(j, city_default, state, args)

            # 2) 点开岗位 → 补 JD。
            #    注意：只读快照的固有极限——若两次轮询之间连点多条，只能看到最后一条，
            #    中间岗位的 JD 会漏。0.3s 间隔已覆盖大多数"快速浏览"，但不保证 100%。
            did = snap.get("detailId", "")
            if did and did != last_detail:
                last_detail = did
                attach_jd(did, snap.get("jd", ""), state, args)

            save_state(state)

            if time.time() - last_log >= 30:
                c = state["counts"]
                log("心跳: 岗位%d JD%d 重复%d 跳过%d" % (
                    c["new"], c["jd"], c["dup"], c["skipped"]))
                last_log = time.time()

            time.sleep(args.interval)
    except KeyboardInterrupt:
        save_state(state)
        c = state["counts"]
        log("已停止。本轮累计: 新增%d JD%d 重复%d 跳过%d" % (
            c["new"], c["jd"], c["dup"], c["skipped"]))


if __name__ == "__main__":
    main()
