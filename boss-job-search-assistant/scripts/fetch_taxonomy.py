"""解析 BOSS 首页 HTML 中嵌入的完整三级职位分类树。"""
import gzip
import html
import json
import os
import re
import urllib.request
from datetime import datetime

URL = "https://www.zhipin.com/"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36 Edg/138.0.0.0"
    ),
    "Accept-Language": "zh-CN,zh;q=0.9",
}

req = urllib.request.Request(URL, headers=HEADERS)
resp = urllib.request.urlopen(req, timeout=20)
raw = resp.read()
if resp.headers.get("Content-Encoding") == "gzip":
    raw = gzip.decompress(raw)
page = raw.decode("utf-8", errors="ignore")

# 一级: <p class="menu-article">NAME</p> ... 直到下一个 menu-article 或区块结束
categories = []
for m in re.finditer(r'<p class="menu-article">(.*?)</p>(.*?)(?=<p class="menu-article">|\Z)', page, re.S):
    cat_name = html.unescape(m.group(1)).strip()
    block = m.group(2)
    seconds = []
    for sm in re.finditer(r'<h4>(.*?)</h4>\s*<div class="text">(.*?)</div>', block, re.S):
        sec_name = html.unescape(sm.group(1)).strip()
        thirds = []
        for am in re.finditer(r'<a\s+ka="search_(\d+)"\s+href="([^"]+)">(.*?)</a>', sm.group(2), re.S):
            code, href, name = am.group(1), am.group(2), html.unescape(am.group(3)).strip()
            thirds.append({"name": name, "code": code, "href": href, "verified": True})
        seconds.append({"name": sec_name, "children": thirds, "verified": True})
    categories.append({"name": cat_name, "children": seconds, "verified": True})

print("一级大类:", len(categories))
print("二级方向:", sum(len(c["children"]) for c in categories))
print("三级岗位:", sum(len(s["children"]) for c in categories for s in c["children"]))
print()
for i, c in enumerate(categories, 1):
    n2 = len(c["children"])
    n3 = sum(len(s["children"]) for s in c["children"])
    print(f"{i:2d}. {c['name']:16s} 二级{n2:3d} 三级{n3:4d}")

out = {
    "meta": {
        "source": "BOSS 直聘首页 https://www.zhipin.com/ 嵌入的静态分类菜单 HTML",
        "method": "urllib HTTP GET + 正则解析静态 HTML（未登录）",
        "completeness": "完整：首页 HTML 内嵌全部 3 页分类菜单，非截图局部",
        "verified_meaning": "全部 verified=true（直接从平台 HTML 解析，非人工补充）",
        "extra": "每个三级岗位带平台官方编码 code 与 href",
        "fetched_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    },
    "categories": categories,
}
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
path = os.path.join(BASE, "references", "job-taxonomy.json")
with open(path, "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, indent=2)
print("\n已写入:", path)
