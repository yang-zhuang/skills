"""B 站数据接口封装。返回已清洗的 dict，不做额外抽象层。"""

import hashlib
import json
import re
import time
from pathlib import Path

from .client import BiliClient, BiliError

_EM_TAG = re.compile(r"</?em[^>]*>")

# 搜索结果缓存：同一关键词+页码+排序 24 小时内直接复用，一次都不发请求。
# 2026-12-03 实测教训：验证性测试反复搜同一个词，每次都实打实打接口，
# 把搜索打进风控。缓存是唯一能把请求数真正降下来的手段
CACHE_DIR = Path(__file__).resolve().parent.parent / "data" / "cache"
SEARCH_TTL = 24 * 3600

# 搜索排序：综合 / 播放 / 最新 / 弹幕 / 收藏
ORDER_MAP = {
    "default": "totalrank",
    "totalrank": "totalrank",
    "play": "click",
    "click": "click",
    "new": "pubdate",
    "pubdate": "pubdate",
    "danmaku": "dm",
    "favorite": "stow",
    "stow": "stow",
}

# 时长筛选
DURATION_MAP = {"lt10": 1, "10-30": 2, "30-60": 3, "gt60": 4}

# qn -> 人类可读画质
QUALITY_NAME = {
    127: "8K", 126: "杜比视界", 125: "HDR", 120: "4K",
    116: "1080P60", 112: "1080P+", 80: "1080P", 74: "720P60",
    64: "720P", 32: "480P", 16: "360P", 6: "240P",
}

# 用户指定的画质名 -> 候选 qn（从高到低匹配）
QUALITY_ALIAS = {
    "8k": 127, "4k": 120, "1080p60": 116, "1080p+": 112, "1080p": 80,
    "720p60": 74, "720p": 64, "480p": 32, "360p": 16,
}


def _clean_title(text: str) -> str:
    return _EM_TAG.sub("", text or "").replace("&quot;", '"').strip()


def parse_duration(text: str) -> int:
    """'12:34' 或 '1:02:03' -> 秒。"""
    if not text:
        return 0
    parts = [int(p) for p in str(text).split(":") if p.isdigit()]
    seconds = 0
    for part in parts:
        seconds = seconds * 60 + part
    return seconds


class BiliApi:
    def __init__(self, client: BiliClient = None):
        self.client = client or BiliClient()

    def _cache_get(self, key: str):
        path = CACHE_DIR / f"{key}.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        if time.time() - data.get("t", 0) > SEARCH_TTL:
            return None
        return data.get("data")

    def _cache_put(self, key: str, data) -> None:
        try:
            CACHE_DIR.mkdir(parents=True, exist_ok=True)
            (CACHE_DIR / f"{key}.json").write_text(
                json.dumps({"t": time.time(), "data": data}, ensure_ascii=False),
                encoding="utf-8")
        except OSError:
            pass

    # ---------- 搜索（免登录，带缓存） ----------

    def search(self, keyword, page=1, page_size=20, order="default",
               duration=None, tids=None, use_cache=True) -> dict:
        params = {
            "search_type": "video",
            "keyword": keyword,
            "page": page,
            "page_size": page_size,
            "order": ORDER_MAP.get(order, "totalrank"),
        }
        if duration:
            params["duration"] = DURATION_MAP.get(duration, duration)
        if tids:
            params["tids"] = tids

        cache_key = hashlib.md5(json.dumps(params, sort_keys=True).encode()).hexdigest()
        if use_cache:
            cached = self._cache_get(cache_key)
            if cached is not None:
                cached["from_cache"] = True
                return cached

        payload = self.client.call("/x/web-interface/wbi/search/type", params, wbi=True,
                                   referer="https://search.bilibili.com/")
        data = payload.get("data") or {}
        # 风控的隐蔽表现：code=0，但 data 里只有一个 v_voucher，result 为 null。
        # 不识别的话会显示"没有结果"，让人以为是关键词不对
        if not data.get("result") and data.get("v_voucher"):
            raise BiliError(-412, "搜索被风控拦截（空结果 + v_voucher），等待几分钟再试，"
                                  "或先 bili login 提高权重")
        items = []
        for raw in data.get("result") or []:
            play = raw.get("play") or 0
            fav = raw.get("favorites") or 0
            items.append({
                "bvid": raw.get("bvid"),
                "title": _clean_title(raw.get("title")),
                "author": raw.get("author"),
                "mid": raw.get("mid"),
                "play": play,
                "danmaku": raw.get("video_review") or 0,
                "favorite": fav,
                "like": raw.get("like") or 0,
                "review": raw.get("review") or 0,
                "duration": parse_duration(raw.get("duration")),
                "pubdate": raw.get("pubdate"),
                "description": _clean_title(raw.get("description")),
                "tag": raw.get("tag"),
                "typename": raw.get("typename"),
                "favorite_ratio": (fav / play) if play else 0.0,
                "url": f"https://www.bilibili.com/video/{raw.get('bvid')}",
            })
        result = {
            "page": data.get("page"),
            "pages": data.get("numPages"),
            "total": data.get("numResults"),
            "items": items,
            "from_cache": False,
        }
        self._cache_put(cache_key, result)
        return result

    # ---------- 视频详情（免登录） ----------

    def video(self, bvid) -> dict:
        payload = self.client.call("/x/web-interface/view", {"bvid": bvid})
        d = payload["data"]
        stat = d.get("stat") or {}
        owner = d.get("owner") or {}
        play = stat.get("view") or 0
        return {
            "bvid": d.get("bvid"),
            "aid": d.get("aid"),
            "cid": (d.get("pages") or [{}])[0].get("cid"),
            "title": d.get("title"),
            "desc": d.get("desc"),
            "pubdate": d.get("pubdate"),
            "duration": d.get("duration"),
            "pic": d.get("pic"),
            "tname": d.get("tname"),
            "tid": d.get("tid"),
            "owner": {"mid": owner.get("mid"), "name": owner.get("name"), "face": owner.get("face")},
            "stat": stat,
            # 充电专属标记：只有单视频接口给，合集列表里没有
            "is_upower_exclusive": bool(d.get("is_upower_exclusive")),
            "is_upower_play": bool(d.get("is_upower_play")),
            "is_upower_preview": bool(d.get("is_upower_preview")),
            "favorite_ratio": (stat.get("favorite", 0) / play) if play else 0.0,
            "pages": [
                {"cid": p.get("cid"), "page": p.get("page"), "part": p.get("part"),
                 "duration": p.get("duration")}
                for p in (d.get("pages") or [])
            ],
            "url": f"https://www.bilibili.com/video/{d.get('bvid')}",
        }

    # ---------- UP 主名片（免登录） ----------

    def user_card(self, mid) -> dict:
        payload = self.client.call("/x/web-interface/card", {"mid": mid},
                                   referer=f"https://space.bilibili.com/{mid}")
        d = payload.get("data") or {}
        card = d.get("card") or {}
        level = (card.get("level_info") or {}).get("current_level")
        official = (card.get("official_verify") or {}).get("desc") or ""
        fans = card.get("fans") or 0
        archives = d.get("archive_count") or 0
        return {
            "mid": card.get("mid") or mid,
            "name": card.get("name"),
            "face": card.get("face"),
            "sign": card.get("sign"),
            "fans": fans,
            "archive_count": archives,
            "like_num": d.get("like_num"),
            "level": level,
            "official": official,
            "archives_per_1k_fans": (archives / fans * 1000) if fans else 0.0,
            "url": f"https://space.bilibili.com/{mid}",
        }

    # ---------- UP 主投稿列表（需登录） ----------

    def user_videos(self, mid, page=1, page_size=30, order="pubdate", keyword="") -> dict:
        params = {"mid": mid, "pn": page, "ps": page_size, "order": order,
                  "keyword": keyword, "platform": "web", "web_location": 1550101}
        payload = self.client.call("/x/space/wbi/arc/search", params, wbi=True,
                                   referer=f"https://space.bilibili.com/{mid}/video")
        data = payload.get("data") or {}
        page_info = data.get("page") or {}
        vlist = ((data.get("list") or {}).get("vlist")) or []
        return {
            "total": page_info.get("count"),
            "page": page_info.get("pn"),
            "items": [{
                "bvid": v.get("bvid"),
                "title": v.get("title"),
                "play": v.get("play"),
                "danmaku": v.get("video_review"),
                "comment": v.get("comment"),
                "duration": parse_duration(v.get("length")),
                "pubdate": v.get("created"),
                "description": v.get("description"),
                "url": f"https://www.bilibili.com/video/{v.get('bvid')}",
            } for v in vlist],
        }

    # ---------- 合集与系列（免登录） ----------

    def user_groups(self, mid) -> dict:
        payload = self.client.call(
            "/x/polymer/web-space/seasons_series_list",
            {"mid": mid, "page_num": 1, "page_size": 20},
            referer=f"https://space.bilibili.com/{mid}",
        )
        lists = (payload.get("data") or {}).get("items_lists") or {}
        seasons = [{
            "season_id": (s.get("meta") or {}).get("season_id"),
            "title": (s.get("meta") or {}).get("title"),
            "total": (s.get("meta") or {}).get("total"),
            "archives": [{"bvid": a.get("bvid"), "title": a.get("title"),
                          "duration": a.get("duration")} for a in (s.get("archives") or [])],
        } for s in (lists.get("seasons_list") or [])]
        series = [{
            "series_id": (s.get("meta") or {}).get("series_id"),
            "title": (s.get("meta") or {}).get("title"),
            "total": (s.get("meta") or {}).get("total"),
            "archives": [{"bvid": a.get("bvid"), "title": a.get("title"),
                          "duration": a.get("duration")} for a in (s.get("archives") or [])],
        } for s in (lists.get("series_list") or [])]
        return {"seasons": seasons, "series": series}

    # ---------- 合集内视频（免登录） ----------

    def season_videos(self, mid, season_id, limit=None) -> list:
        """合集内全部视频。seasons_series_list 每个合集只内嵌 6 个，必须单独翻页。"""
        items, page = [], 1
        while page <= 40:
            payload = self.client.call(
                "/x/polymer/web-space/seasons_archives_list",
                {"mid": mid, "season_id": season_id, "page_num": page, "page_size": 30},
                referer=f"https://space.bilibili.com/{mid}",
            )
            data = payload.get("data") or {}
            batch = data.get("archives") or []
            if not batch:
                break
            for a in batch:
                items.append({
                    "bvid": a.get("bvid"),
                    "title": a.get("title"),
                    "duration": a.get("duration"),
                    "pubdate": a.get("pubdate"),
                    "play": ((a.get("stat") or {}).get("view")),
                    "url": f"https://www.bilibili.com/video/{a.get('bvid')}",
                })
            page_info = data.get("page") or {}
            total = page_info.get("total") if isinstance(page_info, dict) else None
            if limit and len(items) >= limit:
                break
            if total and len(items) >= total:
                break
            page += 1
        return items[:limit] if limit else items

    # ---------- UP 主投稿全量（需登录） ----------

    def user_videos_all(self, mid, limit=None, order="pubdate") -> list:
        """循环翻页拿全量投稿。单页上限 50，之前只拉一页是错的。"""
        items, page = [], 1
        while page <= 40:
            result = self.user_videos(mid, page=page, page_size=50, order=order)
            batch = result["items"]
            if not batch:
                break
            items.extend(batch)
            total = result.get("total") or 0
            if limit and len(items) >= limit:
                break
            if total and len(items) >= total:
                break
            page += 1
        return items[:limit] if limit else items

    # ---------- 播放地址（清晰度受登录/大会员限制） ----------

    def playurl(self, bvid, cid, qn=80) -> dict:
        # 不要加 platform=html5：那个平台返回 durl 单文件且砍清晰度，
        # 只有默认平台才给 dash 多码率
        params = {"bvid": bvid, "cid": cid, "qn": qn, "fnval": 4048, "fourk": 1}
        payload = self.client.call("/x/player/wbi/playurl", params, wbi=True,
                                   referer=f"https://www.bilibili.com/video/{bvid}")
        return payload.get("data") or {}

    def login_state(self) -> dict:
        # 未登录时 nav 返回 -101，用 get_raw 避免抛错
        payload = self.client.get_raw("/x/web-interface/nav")
        d = payload.get("data") or {}
        return {
            "code": payload.get("code"),
            "is_login": d.get("isLogin"),
            "uname": d.get("uname"),
            "mid": d.get("mid"),
            "vip": (d.get("vipStatus") == 1),
            "vip_label": ((d.get("vip_label") or {}).get("text") or ""),
        }
