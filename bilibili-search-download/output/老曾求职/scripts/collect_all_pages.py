#!/usr/bin/env python3
"""全量拉三个矩阵号的投稿列表。关键：15秒/页，绕开 -352 翻页风控。
断点续传：每成功一页就整份写盘；已采的 bvid 去重合并。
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
INTERVAL = 15
c = BiliClient()

MIDS = [("3706970666174607", "老曾职场干货", 755),
        ("2070014519", "老曾助理-阿硕", 713),
        ("3706968149592737", "老曾职场方法论", 649)]

for mid, name, archive_total in MIDS:
    fp = COL / f"{mid}_videos.json"
    got = {}
    if fp.exists():
        for v in json.load(open(fp, encoding="utf-8")):
            got[v["bvid"]] = v
    print(f"=== {name} 已有 {len(got)} 条，目标 ~{archive_total} 条 ===", flush=True)

    page = 1
    while len(got) < archive_total and page <= 25:
        # 跳过已完整拿过的页（每页50条，简单估算）
        try:
            p = c.call('/x/space/wbi/arc/search',
                       {'mid': mid, 'pn': page, 'ps': 50, 'order': 'pubdate',
                        'platform': 'mobile', 'web_location': 1550101},
                       wbi=True, referer=f'https://m.bilibili.com/space/{mid}')
            d = p.get('data') or {}
            vlist = ((d.get('list') or {}).get('vlist')) or []
            if not vlist:
                print(f"  page{page} 空，停止", flush=True)
                break
            added = 0
            for v in vlist:
                bvid = v.get('bvid')
                if bvid and bvid not in got:
                    got[bvid] = {'bvid': bvid, 'title': v.get('title'),
                                 'duration': v.get('length'), 'pubdate': v.get('created'),
                                 'play': v.get('play'), 'pic': v.get('pic')}
                    added += 1
            json.dump(list(got.values()), open(fp, "w", encoding="utf-8"),
                      ensure_ascii=False, indent=2)
            print(f"  page{page} +{added} (total {len(got)})", flush=True)
            if added == 0 and page > 1:
                # 整页都是旧的，可能已到末尾
                break
            page += 1
            time.sleep(INTERVAL)
        except Exception as e:
            print(f"  page{page} ERR {type(e).__name__} {str(e)[:60]}", flush=True)
            # 风控就等更久再重试一次
            time.sleep(60)
            try:
                p = c.call('/x/space/wbi/arc/search',
                           {'mid': mid, 'pn': page, 'ps': 50, 'order': 'pubdate',
                            'platform': 'mobile', 'web_location': 1550101},
                           wbi=True, referer=f'https://m.bilibili.com/space/{mid}')
                vlist = (((p.get('data') or {}).get('list') or {}).get('vlist')) or []
                for v in vlist:
                    if v.get('bvid') and v['bvid'] not in got:
                        got[v['bvid']] = {'bvid': v['bvid'], 'title': v.get('title'),
                                          'duration': v.get('length'), 'pubdate': v.get('created'),
                                          'play': v.get('play'), 'pic': v.get('pic')}
                json.dump(list(got.values()), open(fp, "w", encoding="utf-8"),
                          ensure_ascii=False, indent=2)
                print(f"  page{page} retry OK (total {len(got)})", flush=True)
                page += 1
                time.sleep(INTERVAL)
            except Exception as e2:
                print(f"  page{page} retry FAIL {str(e2)[:60]}，转下一个号", flush=True)
                break
    print(f"=== {name} DONE: {len(got)}/{archive_total} ===", flush=True)
    time.sleep(20)

print("ALL DONE", flush=True)
