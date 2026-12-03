#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""只读 CDP 采集 BOSS 当前页岗位文字——不点击、不滚动、不输入、不碰账号。

前提：先运行 start_edge_cdp.bat，在那个专用 Edge 窗口里由用户手动登录 BOSS。

用法：
  python cdp_collect.py --probe                       # 看当前标签和 DOM 结构（先跑这个）
  python cdp_collect.py --json batch.json              # 提取岗位写到文件
  python cdp_collect.py --json batch.json --save       # 提取后直接调 batch_save_jobs 入库
  python cdp_collect.py                                # 输出 batch JSON 到 stdout

依赖：websocket-client（py12 环境已装 1.9.2）；其余均为标准库。
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import urllib.request

try:
    import websocket
except ImportError:
    sys.stderr.write("[ERROR] 缺 websocket-client。安装：pip install websocket-client -i https://mirrors.aliyun.com/pypi/simple/\n")
    sys.exit(1)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

CDP_BASE = "http://127.0.0.1:9222"

# BOSS 列表页薪资数字用私有区字体加密；解不开的原样保留，不臆造。
_SALARY_FONT_MAP = {
    0xE031: "0", 0xE032: "1", 0xE033: "2", 0xE034: "3", 0xE035: "4",
    0xE036: "5", 0xE037: "6", 0xE038: "7", 0xE039: "8", 0xE03A: "9",
}


def decode_salary(s: str) -> str:
    return "".join(_SALARY_FONT_MAP.get(ord(c), c) for c in (s or ""))


def get_tabs() -> list:
    with urllib.request.urlopen(CDP_BASE + "/json", timeout=5) as r:
        return json.load(r)


def find_boss_tab(tabs: list):
    for t in tabs:
        if t.get("type") == "page" and "zhipin.com" in t.get("url", ""):
            return t
    return None


def evaluate(ws_url: str, expression: str, timeout: int = 15):
    ws = websocket.create_connection(ws_url, timeout=timeout, suppress_origin=True)
    try:
        ws.send(json.dumps({
            "id": 1,
            "method": "Runtime.evaluate",
            "params": {"expression": expression, "returnByValue": True, "awaitPromise": True},
        }, ensure_ascii=False))
        while True:
            msg = json.loads(ws.recv())
            if msg.get("id") == 1:
                if "error" in msg:
                    raise RuntimeError(str(msg["error"]))
                result = msg.get("result", {})
                if result.get("exceptionDetails"):
                    raise RuntimeError(str(result["exceptionDetails"]))
                return result.get("result", {}).get("value")
    finally:
        ws.close()


PROBE_JS = r"""(() => {
  const out = {url: location.href, title: document.title};
  const sels = ['li.job-card-box','li.job-card-wrapper','.job-card-box','[class*="job-card"]'];
  out.counts = {};
  for (const s of sels) {
    try { out.counts[s] = document.querySelectorAll(s).length; }
    catch (e) { out.counts[s] = -1; }
  }
  let card = null;
  for (const s of sels) { card = document.querySelector(s); if (card) break; }
  out.firstCardHTML = card ? card.outerHTML.slice(0, 4000) : '';
  out.bodyTextHead = (document.body.innerText || '').slice(0, 600);
  const detail = document.querySelector('[class*="job-detail"], .job-sec-text, .job-banner');
  out.detailHTML = detail ? detail.outerHTML.slice(0, 1500) : '';
  return out;
})()"""

COLLECT_JS = r"""(() => {
  const sels = ['li.job-card-box','li.job-card-wrapper','.job-card-box','[class*="job-card"]'];
  let cards = [];
  for (const s of sels) {
    cards = Array.from(document.querySelectorAll(s));
    if (cards.length) break;
  }
  const txt = (el) => el ? (el.textContent || '').replace(/\s+/g, ' ').trim() : '';
  const jobs = [];
  for (const li of cards) {
    const a = li.querySelector('a.job-name') || li.querySelector('[class*="job-name"]');
    if (!a) continue;
    const href = a.getAttribute('href') || '';
    const m = href.match(/\/job_detail\/([A-Za-z0-9_~\-]+)\.html/);
    if (!m) continue;
    const jid = m[1];
    const boss = li.querySelector('a.boss-info') || li.querySelector('[class*="boss-name"]');
    const salary = li.querySelector('.salary') || li.querySelector('[class*="salary"]');
    const area = li.querySelector('.company-location') || li.querySelector('.job-area') || li.querySelector('[class*="location"]');
    const tags = Array.from(li.querySelectorAll('.job-info li, [class*="tag"] li'))
      .map(txt).filter(t => t && t.length <= 20);
    jobs.push({
      jobId: jid,
      title: txt(a),
      company: txt(boss),
      salary: txt(salary),
      area: txt(area),
      tags: tags,
      url: 'https://www.zhipin.com/job_detail/' + jid + '.html'
    });
  }
  // 右侧详情面板：当前选中岗位的 JD + 城市链接（URL 参数被安全验证冲掉时的兜底）
  const detailCity = document.querySelector('.job-detail-header a[href^="/c"]');
  const cityHref = detailCity ? (detailCity.getAttribute('href') || '') : '';
  const cm = cityHref.match(/\/c(\d{9})/);
  const desc = document.querySelector('.job-detail-body p.desc, .job-detail-body .desc');
  const detailName = document.querySelector('.job-detail-header .job-name');

  // Vue 内存里的 jobList 通常比 DOM 渲染的多一倍，且薪资是明文、每条自带城市编码。
  // 纯读取已加载的数据：不点击、不滚动、不触发任何请求。敏感字段(securityId 等)不取。
  let vueJobs = [];
  try {
    const app = document.querySelector('#app') || document.body.firstElementChild;
    const seen = new Set(); let page = null;
    function find(v) {
      if (!v || seen.has(v)) return;
      seen.add(v);
      if (v.$options && v.$options.name === 'PageJobs') { page = v; return; }
      if (v.$children) for (const c of v.$children) { find(c); if (page) return; }
    }
    find(app.__vue__);
    if (page) {
      const jl = page._data.jobList || [];
      vueJobs = jl.map(j => ({
        jobId: j.encryptJobId || '',
        title: j.jobName || '',
        company: j.brandName || '',
        salary: j.salaryDesc || '',
        tags: j.jobLabels || [],
        experience: j.jobExperience || '',
        education: j.jobDegree || '',
        cityCode: String(j.city || ''),
        cityName: j.cityName || '',
        area: j.areaDistrict || '',
        district: j.businessDistrict || '',
        industry: j.brandIndustry || '',
        scale: j.brandScaleName || '',
        stage: j.brandStageName || '',
        skills: j.skills || []
      }));
    }
  } catch (e) { vueJobs = []; }

  return {
    url: location.href,
    title: document.title,
    jobs: jobs,
    vueJobs: vueJobs,
    cityCode: cm ? cm[1] : '',
    selectedTitle: detailName ? txt(detailName) : '',
    jd: desc ? (desc.innerText || '').slice(0, 6000) : ''
  };
})()"""


def parse_codes(url: str):
    third = city = None
    m = re.search(r"[?&]position=(\d{6})", url)
    if m:
        third = m.group(1)
    if not third:
        m = re.search(r"-p(\d{6})", url)
        if m:
            third = m.group(1)
    m = re.search(r"[?&]city=(\d{9})", url)
    if m:
        city = m.group(1)
    if not city:
        m = re.search(r"/c(\d{9})", url)
        if m:
            city = m.group(1)
    return third, city


_TAXONOMY = None


def load_thirds():
    """从 references/job-taxonomy.json 加载 1081 个三级岗位 (code, name)。"""
    global _TAXONOMY
    if _TAXONOMY is None:
        import os
        p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         "references", "job-taxonomy.json")
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        _TAXONOMY = [(t.get("code", ""), t.get("name", ""))
                     for cat in d.get("categories", [])
                     for sub in cat.get("children", [])
                     for t in sub.get("children", []) if t.get("code")]
    return _TAXONOMY


def match_third(title: str):
    """URL 没带 position 时，用标题保守匹配三级岗位编码。

    只在三级名长度>=3 且完整出现在标题里、或标题去括号后精确等于三级名时命中。
    匹配不到返回空，绝不瞎猜——宁可这条不入库，也不要归错目录。
    """
    clean = re.sub(r"[（(][^）)]*[）)]", "", title or "").strip().lower()
    if not clean:
        return "", ""
    hits = []
    for code, name in load_thirds():
        n = name.strip().lower()
        if len(n) >= 3 and n in clean:
            hits.append((len(n), code, name))
        elif len(n) >= 2 and n == clean:
            hits.append((len(n), code, name))
    if not hits:
        return "", ""
    hits.sort(reverse=True)  # 取最长(最具体)的匹配
    return hits[0][1], hits[0][2]


def main():
    ap = argparse.ArgumentParser(description="只读 CDP 采集 BOSS 当前页岗位")
    ap.add_argument("--probe", action="store_true", help="只打印当前标签与 DOM 结构，不提取")
    ap.add_argument("--json", dest="out_file", help="把 batch JSON 写到文件；不写则输出到 stdout")
    ap.add_argument("--save", action="store_true", help="提取后直接调 batch_save_jobs.py 入库（需配合 --json）")
    args = ap.parse_args()

    try:
        tabs = get_tabs()
    except Exception as e:
        sys.stderr.write("[ERROR] 连不上 CDP (http://127.0.0.1:9222): %s\n" % e)
        sys.stderr.write("[HINT] 先运行 start_edge_cdp.bat，并确认那个 Edge 窗口没关。\n")
        sys.exit(1)

    tab = find_boss_tab(tabs)
    if not tab:
        sys.stderr.write("[ERROR] 没找到 BOSS 标签页。当前标签：\n")
        for t in tabs:
            if t.get("type") == "page":
                sys.stderr.write("  - %s | %s\n" % (t.get("title", ""), t.get("url", "")))
        sys.exit(1)

    ws_url = tab.get("webSocketDebuggerUrl")
    if not ws_url:
        sys.stderr.write("[ERROR] 标签页没有 webSocketDebuggerUrl：%s\n" % tab.get("url"))
        sys.exit(1)

    expr = PROBE_JS if args.probe else COLLECT_JS
    try:
        data = evaluate(ws_url, expr)
    except Exception as e:
        sys.stderr.write("[ERROR] 读取 DOM 失败：%s\n" % e)
        sys.exit(1)

    if args.probe:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return

    if not isinstance(data, dict):
        sys.stderr.write("[ERROR] DOM 返回格式异常：%r\n" % (data,))
        sys.exit(1)

    url = data.get("url", "")
    url_third, city = parse_codes(url)            # 只有 URL 里的才是"确认值"
    city = city or data.get("cityCode", "")       # 详情面板城市链接兜底
    detail_jd = data.get("jd", "")
    selected_title = data.get("selectedTitle", "")
    third = url_third
    if not third:
        third, _ = match_third(selected_title or "")

    # 优先用 Vue 内存里的 jobList（更全、薪资明文、自带城市编码），DOM 作为兜底
    vue_jobs = data.get("vueJobs") or []
    extract = "Vue内存jobList" if vue_jobs else "DOM卡片"
    raw_jobs = vue_jobs or data.get("jobs", [])

    jobs = []
    for j in raw_jobs:
        tags = j.get("tags", [])
        title = j.get("title", "")
        # 推荐流每条分属不同三级岗位：URL 带 position 才整批共用，否则逐条推断，匹配不到留空
        third_this = url_third or match_third(title)[0]
        jid = j.get("jobId", "")
        if vue_jobs and jid:
            job_url = "https://www.zhipin.com/job_detail/%s.html" % jid
        else:
            job_url = j.get("url", "")
        rec = {
            "title": title,
            "company": j.get("company", ""),
            "salary": decode_salary(j.get("salary", "")),
            "experience": next((t for t in tags if re.search(r"年|应届|在校|不限", t)), "")
                          or j.get("experience", ""),
            "education": next((t for t in tags if t in (
                "初中及以下", "中专/中技", "高中", "大专", "本科", "硕士", "博士")), "")
                         or j.get("education", ""),
            "tags": tags,
            "third": third_this,
            # JD 只属于右侧详情面板当前选中那条；标题一致才写入，避免张冠李戴
            "jd": detail_jd if (selected_title and title == selected_title) else "",
            "url": job_url,
        }
        # 内存里的额外字段，供日后分析用（batch_save_jobs 会忽略未知字段，不污染入库）
        if vue_jobs:
            rec["city_code"] = j.get("cityCode", "")
            rec["city_name"] = j.get("cityName", "")
            rec["area"] = j.get("area", "")
            rec["district"] = j.get("district", "")
            rec["industry"] = j.get("industry", "")
            rec["scale"] = j.get("scale", "")
            rec["stage"] = j.get("stage", "")
            rec["skills"] = j.get("skills", [])
        jobs.append(rec)

    batch = {
        "source": "CDP只读DOM",
        "extract_from": extract,
        # 顶层 third 只在 URL 真带 position 时填；否则必须留空，
        # 否则 batch_save_jobs 会让逐条留空的岗位回退到这里，造成"瞎归"
        "third": url_third or "",
        "third_guess_for_display": third,
        "third_source": "URL参数" if url_third else "标题推断(逐条,未命中留空跳过)",
        "city": city,
        "page_url": url,
        "jobs": jobs,
    }

    if args.out_file:
        with open(args.out_file, "w", encoding="utf-8") as f:
            json.dump(batch, f, ensure_ascii=False, indent=2)
        sys.stderr.write("[OK] 已写 %s（%d 条，third=%s city=%s）\n" % (
            args.out_file, len(jobs), third, city))
        if args.save:
            if not third or not city:
                sys.stderr.write("[ERROR] URL 里没解析出 third/city，不能入库。先用带 position/city 参数的链接。\n")
                sys.exit(1)
            saver = os_path_join_script("batch_save_jobs.py")
            r = subprocess.run([sys.executable, saver, args.out_file], cwd=os_path_dirname(saver))
            sys.exit(r.returncode)
    else:
        print(json.dumps(batch, ensure_ascii=False, indent=2))
        sys.stderr.write("[INFO] %d 条。要入库请加 --json batch.json --save。\n" % len(jobs))


def os_path_join_script(name: str) -> str:
    import os
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), name)


def os_path_dirname(path: str) -> str:
    import os
    return os.path.dirname(path)


if __name__ == "__main__":
    main()
