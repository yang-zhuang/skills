#!/usr/bin/env python3
"""批量采集候选 UP 主的元数据（不下载视频）。
数据源全部是免登录接口：名片 card、合集列表 seasons_series_list、合集内视频 seasons_archives_list。
逐个号存独立 JSON，断点可重跑（已存在则跳过）。
"""
import json, time, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent          # output/老曾求职/scripts
SCENE = HERE.parent                             # output/老曾求职
SKILL_ROOT = SCENE.parent.parent                # bilibili-search-download
sys.path.insert(0, str(SKILL_ROOT / "scripts"))  # 包内 bili CLI
from bili.api import BiliApi
from bili.client import BiliClient

DATA = SCENE / "data"
OUT = DATA / "collected"
OUT.mkdir(exist_ok=True)

api = BiliApi(BiliClient())
users = json.load(open(HERE / "bili_user_cards.json", encoding="utf-8"))

for idx, u in enumerate(users, 1):
    mid = str(u["mid"])
    name = u.get("name") or ""
    fp = OUT / f"{mid}.json"
    if fp.exists():
        print(f"[{idx}/{len(users)}] SKIP {name} ({mid}) already collected")
        continue
    rec = {"mid": mid, "name": name, "fans": u.get("fans"), "archives": u.get("archives")}
    try:
        card = api.user_card(mid)
        rec["card"] = card
        groups = api.user_groups(mid)
        rec["seasons"] = groups["seasons"]
        rec["series"] = groups["series"]
        # 拉每个合集的全量视频
        all_videos = []
        for s in groups["seasons"]:
            sid = s.get("season_id")
            if not sid:
                continue
            vids = api.season_videos(mid, sid)
            s["videos"] = vids
            all_videos.extend(vids)
            print(f"    season {sid} {s['title']}: {len(vids)} videos")
        rec["total_season_videos"] = len(all_videos)
        fp.write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[{idx}/{len(users)}] OK {name} ({mid}) fans={card['fans']} seasons={len(groups['seasons'])} videos={len(all_videos)}")
    except Exception as e:
        print(f"[{idx}/{len(users)}] ERR {name} ({mid}): {type(e).__name__} {e}")
    time.sleep(0.5)

print("\nDONE. files:", len(list(OUT.glob("*.json"))))
