"""抓取 BOSS 城市字典（未登录），保存为 references/city-taxonomy.json。

数据源：https://www.zhipin.com/wapi/zpCommon/data/city.json
依赖：仅 Python 标准库。
"""
import gzip
import json
import os
import urllib.request
from datetime import datetime

API = "https://www.zhipin.com/wapi/zpCommon/data/city.json"
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(BASE, "references", "city-taxonomy.json")
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36 Edg/138.0.0.0"
    ),
    "Accept-Language": "zh-CN,zh;q=0.9",
}


def slim(node):
    """只保留 code/name，砍掉 tip/pinyin/rank 等无用字段。"""
    out = {"code": node["code"], "name": node["name"]}
    kids = node.get("subLevelModelList")
    if kids:
        out["children"] = [slim(k) for k in kids]
    return out


def main():
    req = urllib.request.Request(API, headers=HEADERS)
    resp = urllib.request.urlopen(req, timeout=20)
    raw = resp.read()
    if resp.headers.get("Content-Encoding") == "gzip":
        raw = gzip.decompress(raw)
    data = json.loads(raw.decode("utf-8"))
    if data.get("code") != 0:
        raise RuntimeError(f"接口返回异常: {data.get('code')} {data.get('message')}")

    zp = data["zpData"]
    out = {
        "meta": {
            "source": API,
            "method": "urllib HTTP GET（未登录）",
            "fetched_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "note": "hot=热门城市(含全国)，provinces=省→市→区三级树",
        },
        "hot": [slim(c) for c in zp["hotCityList"]],
        "provinces": [slim(p) for p in zp["cityList"]],
    }
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    n_city = sum(len(p.get("children", [])) for p in out["provinces"])
    print(f"热门城市: {len(out['hot'])}")
    print(f"省份: {len(out['provinces'])}, 城市: {n_city}")
    print(f"已写入: {OUT}")


if __name__ == "__main__":
    main()
