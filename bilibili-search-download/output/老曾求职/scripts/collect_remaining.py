#!/usr/bin/env python3
"""补拉助理-阿硕、职场方法论的剩余投稿。
修复：从已采条数推算起始页（每页50条），不因旧页 break。
15秒/页，遇-352等60秒重试，每页写盘。
"""
import json, time, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent          # output/老曾求职/scripts
SCENE = HERE.parent                             # output/老曾求职
SKILL_ROOT = SCENE.parent.parent                # bilibili-search-download
sys.path.insert(0, str(SKILL_ROOT / "scripts"))  # 包内 bili CLI
from bili.client import BiliClient

DATA = SCENE / "data"
COL = DATA / "collected"
c = BiliClient()
INTERVAL = 15

MIDS = [("2070014519", "老曾助理-阿硕", 713),
        ("3706968149592737", "老曾职场方法论", 649)]

def fetch(mid, page, got):
    p = c.call('/x/space/wbi/arc/search',
               {'mid': mid, 'pn': page, 'ps': 50, 'order': 'pubdate',
                'platform': 'mobile', 'web_location': 1550101},
               wbi=True, referer=f'https://m.bilibili.com/space/{mid}')
    vlist = (((p.get('data') or {}).get('list') or {}).get('vlist')) or []
    added = 0
    for v in vlist:
        if v.get('bvid') and v['bvid'] not in got:
            got[v['bvid']] = {'bvid': v['bvid'], 'title': v.get('title'),
                              'duration': v.get('length'), 'pubdate': v.get('created'),
                              'play': v.get('play'), 'pic': v.get('pic')}
            added += 1
    return added, len(vlist)

for mid, name, total in MIDS:
    fp = COL / f"{mid}_videos.json"
    got = {v['bvid']: v for v in json.load(open(fp, encoding='utf-8'))}
    start = len(got)//50 + 1   # 从已采条数推算下一页
    print(f"=== {name} 已有{len(got)}/{total}，从page{start}开始 ===", flush=True)
    page = start
    while len(got) < total and page <= 20:
        try:
            added, n = fetch(mid, page, got)
            json.dump(list(got.values()), open(fp, 'w', encoding='utf-8'),
                      ensure_ascii=False, indent=2)
            print(f"  page{page} +{added} (total {len(got)})", flush=True)
            if n == 0:
                print("  空页停止", flush=True); break
            page += 1
            time.sleep(INTERVAL)
        except Exception as e:
            print(f"  page{page} ERR {type(e).__name__} {str(e)[:50]}", flush=True)
            time.sleep(60)
            try:
                added, n = fetch(mid, page, got)
                json.dump(list(got.values()), open(fp, 'w', encoding='utf-8'),
                          ensure_ascii=False, indent=2)
                print(f"  page{page} retry OK +{added} (total {len(got)})", flush=True)
                if n == 0: break
                page += 1
                time.sleep(INTERVAL)
            except Exception as e2:
                print(f"  page{page} retry FAIL {str(e2)[:50]}", flush=True)
                break
    print(f"=== {name} DONE {len(got)}/{total} ===", flush=True)
    time.sleep(20)
print("ALL DONE", flush=True)
