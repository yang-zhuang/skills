"""命令行入口。默认输出对齐表格，加 --json 输出结构化数据。"""

import argparse
import json
import sys
import time
import unicodedata

from .api import QUALITY_NAME, BiliApi
from .auth import qrcode_login
from .client import BiliClient, BiliError
from .download import download_video, resolve_qn
from .ledger import Ledger


def _width(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in str(text))


def _cut(text: str, limit: int) -> str:
    text = str(text or "")
    if _width(text) <= limit:
        return text
    out, used = "", 0
    for ch in text:
        w = 2 if unicodedata.east_asian_width(ch) in "WF" else 1
        if used + w > limit - 1:
            return out + "…"
        out += ch
        used += w
    return out


def _pad(text: str, limit: int, align="left") -> str:
    text = _cut(text, limit)
    gap = limit - _width(text)
    return (" " * gap + text) if align == "right" else (text + " " * gap)


def print_table(headers, rows, aligns=None):
    aligns = aligns or ["left"] * len(headers)
    widths = [_width(h) for h in headers]
    for row in rows:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], min(_width(str(cell)), 60))
    line = "  ".join(_pad(h, widths[i]) for i, h in enumerate(headers))
    print(line)
    print("-" * _width(line))
    for row in rows:
        print("  ".join(_pad(str(c), widths[i], aligns[i]) for i, c in enumerate(row)))


def fmt_duration(seconds: int) -> str:
    seconds = int(seconds or 0)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def fmt_date(ts) -> str:
    if not ts:
        return "-"
    return time.strftime("%Y-%m-%d", time.localtime(int(ts)))


def fmt_count(n) -> str:
    n = int(n or 0)
    if n >= 100000000:
        return f"{n/100000000:.1f}亿"
    if n >= 10000:
        return f"{n/10000:.1f}万"
    return str(n)


def wrap_text(text, width=72):
    """按显示宽度折行，保留原有换行。中文字符按 2 宽度算。"""
    out = []
    for para in str(text or "").split("\n"):
        if not para.strip():
            out.append("")
            continue
        line, used = "", 0
        for ch in para:
            w = 2 if unicodedata.east_asian_width(ch) in "WF" else 1
            if used + w > width:
                out.append(line)
                line, used = "", 0
            line += ch
            used += w
        if line:
            out.append(line)
    return out


def print_block(text, width=72, indent="    ", limit=None):
    lines = wrap_text(text, width)
    shown = lines[:limit] if limit else lines
    for line in shown:
        print(f"{indent}{line}" if line else "")
    if limit and len(lines) > limit:
        print(f"{indent}...（简介共 {len(lines)} 行，用 --desc-lines 0 看全部）")


def dump(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=2))


# ---------- 子命令 ----------

def cmd_search(api, args):
    result = api.search(args.keyword, page=args.page, page_size=args.size,
                        order=args.order, duration=args.duration,
                        use_cache=not args.fresh)
    if args.json:
        dump(result)
        return
    items = result["items"]
    if not items:
        print("没有结果。B 站对英文单词召回较差，试试中英混合或换关键词。")
        return
    print(f"关键词「{args.keyword}」 第 {result['page']}/{result['pages']} 页 "
          f"共 {fmt_count(result['total'])} 条"
          f"{'  [缓存 24h 内]' if result.get('from_cache') else ''}\n")
    rows = []
    for i, it in enumerate(items, 1):
        rows.append([
            i, fmt_duration(it["duration"]), fmt_count(it["play"]),
            f"{it['favorite_ratio']*100:.1f}%",
            fmt_date(it["pubdate"]), _cut(it["author"], 12),
            _cut(it["title"], 46),
        ])
    print_table(["#", "时长", "播放", "收藏率", "发布", "UP主", "标题"], rows,
                ["right", "right", "right", "right", "left", "left", "left"])
    print("\n收藏率 = 收藏/播放，学习类内容越高越说明值得回看")


def cmd_video(api, args):
    info = api.video(args.bvid)
    if args.json:
        dump(info)
        return
    stat = info["stat"]
    print(f"{info['title']}")
    print(f"  BV号     {info['bvid']}   cid {info['cid']}")
    print(f"  UP主     {info['owner']['name']} (mid {info['owner']['mid']})")
    section = info["tname"] or f"tid {info['tid']}"
    print(f"  分区     {section}   时长 {fmt_duration(info['duration'])}   "
          f"发布 {fmt_date(info['pubdate'])}")
    print(f"  播放     {fmt_count(stat.get('view'))}   弹幕 {fmt_count(stat.get('danmaku'))}   "
          f"点赞 {fmt_count(stat.get('like'))}   投币 {fmt_count(stat.get('coin'))}   "
          f"收藏 {fmt_count(stat.get('favorite'))}")
    print(f"  收藏率   {info['favorite_ratio']*100:.2f}%")
    if info.get("is_upower_exclusive"):
        state = "已解锁" if info.get("is_upower_play") else "未解锁（只能看预览片段）"
        print(f"  权限     充电专属 · {state}")
    if len(info["pages"]) > 1:
        print(f"  分P      {len(info['pages'])} 个")
        for p in info["pages"][:15]:
            print(f"           P{p['page']}  {fmt_duration(p['duration'])}  {p['part']}")

    desc = (info.get("desc") or "").strip()
    if desc:
        # 简介里常带课程大纲、时间轴、资料链接，是判断值不值得看的重要依据
        limit = args.desc_lines if args.desc_lines and args.desc_lines > 0 else None
        print("\n  简介")
        print_block(desc, 72, "    ", limit)


def cmd_up(api, args):
    profile = api.user_card(args.mid)
    if args.json and not (args.videos or args.groups):
        dump(profile)
        return
    if not args.json:
        print(f"{profile['name']}  (mid {profile['mid']})")
        print(f"  粉丝     {fmt_count(profile['fans'])}")
        print(f"  投稿     {profile['archive_count']} 个    总获赞 {fmt_count(profile['like_num'])}")
        print(f"  等级     Lv{profile['level']}   认证 {profile['official'] or '无'}")
        if not profile["official"]:
            print(f"  每千粉投稿 {profile['archives_per_1k_fans']:.1f} 个"
                  f"（极高 + 低粉 + 无认证，才更像搬运号）")
        print(f"  签名     {_cut(profile['sign'] or '', 60)}")

    if args.groups:
        groups = api.user_groups(args.mid)
        if args.json:
            dump({"profile": profile, "groups": groups})
        else:
            print("\n合集与系列：")
            if not groups["seasons"] and not groups["series"]:
                print("  无")
            for s in groups["seasons"]:
                print(f"  [合集] {s['title']}  {s['total']} 个")
                for a in s["archives"][:5]:
                    print(f"         {a['bvid']}  {_cut(a['title'], 50)}")
            for s in groups["series"]:
                print(f"  [系列] {s['title']}  {s['total']} 个")

    if args.videos:
        if not api.client.logged_in:
            print("\n投稿列表接口需要登录（未登录返回 -403）。先执行: bili login")
            return
        result = api.user_videos(args.mid, page=args.page, page_size=args.limit)
        if args.json:
            dump(result)
            return
        print(f"\n投稿列表（共 {result['total']} 个，本页 {len(result['items'])} 个）：")
        rows = []
        for it in result["items"]:
            rows.append([it["bvid"], fmt_duration(it["duration"]), fmt_count(it["play"]),
                         fmt_date(it["pubdate"]), _cut(it["title"], 46)])
        print_table(["BV号", "时长", "播放", "发布", "标题"], rows,
                    ["left", "right", "right", "left", "left"])


def cmd_login(api, args):
    state = api.login_state()
    if state["is_login"] and not args.force:
        print(f"已登录: {state['uname']} (mid {state['mid']})"
              f"{'  大会员' if state['vip'] else '  非大会员'}")
        print("如需换号，加 --force")
        return

    if args.cdp:
        from .cdp import export_login
        print("从 CDP 浏览器导出登录态...")
        try:
            result = export_login(api.client)
        except Exception as exc:
            print(f"失败: {exc}")
            print("提示: 先运行 python launch_chrome.py，在弹出的窗口里登录 B 站")
            return
        print(f"登录成功: {result['uname']} (mid {result['mid']})"
              f"{'  大会员' if result['vip'] else '  非大会员'}")
        print(f"已导出: {', '.join(result['cookies'])}")
        if not result["has_buvid"]:
            print("警告: 没导到 buvid3，cookie 与指纹可能不同源，建议重新登录")
        print(f"凭据已保存: {api.client.cookie_path}")
        return

    print("正在生成登录二维码（建议用小号）...")
    try:
        result = qrcode_login(api.client)
    except Exception as exc:
        print(f"登录失败: {exc}")
        return
    state = api.login_state()
    print(f"登录成功: {state['uname']} (mid {state['mid']})"
          f"{'  大会员' if state['vip'] else '  非大会员'}")
    print(f"凭据已保存: {api.client.cookie_path}")


def cmd_dl(api, args):
    quality = resolve_qn(args.quality)
    if quality and quality > 32 and not api.client.logged_in:
        print("提示: 未登录时服务端只下发 360P/480P，720P 及以上需要登录。")
        print("      继续尝试 480P，或先执行 bili login。")

    def on_info(info, picked):
        print(f"{info['title']}")
        print(f"  UP主 {info['owner']['name']}   时长 {fmt_duration(info['duration'])}")
        if picked["available"]:
            avail = " / ".join(f"{a['name']}({a['res']})" for a in picked["available"])
        else:
            avail = "单文件流（无 dash）"
        print(f"  实际可选 {avail}")

    try:
        result = download_video(api, args.bvid, cid=args.cid, qn=args.quality,
                                out_dir=args.out, threads=args.threads,
                                keep_parts=args.keep_parts, on_info=on_info)
    except BiliError as exc:
        print(f"失败: {exc}")
        return
    except RuntimeError as exc:
        print(f"失败: {exc}")
        return
    print(f"\n完成   {result['file']}")
    print(f"       画质 {result['quality']}" +
          (f"  编码 {result['codec']}  {result['resolution']}" if result.get("codec") else ""))
    Ledger().record(args.bvid, result["file"], result["quality"])


def cmd_dl_up(api, args):
    limit = None if args.all else args.limit
    ledger = Ledger()

    if args.season:
        profile = api.user_card(args.mid)
        items = api.season_videos(args.mid, args.season, limit=limit)
        source = f"合集 {args.season}"
    else:
        if not api.client.logged_in:
            print("按投稿批量下载需要登录（投稿列表接口未登录返回 -403）。")
            print("先执行: bili login")
            print("提示: 如果只想下某个合集，用 --season <合集ID>，那个不需要登录。")
            return
        profile = api.user_card(args.mid)
        items = api.user_videos_all(args.mid, limit=limit, order=args.order)
        source = "投稿"

    if not items:
        print("没有取到视频。")
        return

    todo = [it for it in items if not ledger.done(it["bvid"])]
    skipped = len(items) - len(todo)
    print(f"{profile['name']}  来源 {source}  共 {len(items)} 个"
          f"，已下过 {skipped} 个，本次需下 {len(todo)} 个\n")

    if args.dry_run:
        if args.check:
            print(f"逐个检查 {len(items)} 个视频的权限（每个一次请求，约 {len(items)*1.5:.0f} 秒）...\n")
        rows = []
        for i, it in enumerate(items, 1):
            status = []
            if ledger.done(it["bvid"]):
                status.append("已下")
            if args.check:
                info = api.video(it["bvid"])
                if info.get("is_upower_exclusive"):
                    status.append("充电已解锁" if info.get("is_upower_play") else "充电未解锁")
            rows.append([i, it["bvid"], fmt_duration(it.get("duration") or 0),
                         fmt_count(it.get("play")), " ".join(status),
                         _cut(it["title"], 40)])
        print_table(["#", "BV号", "时长", "播放", "状态", "标题"], rows,
                    ["right", "left", "right", "right", "left", "left"])
        print("\n只是预览，没下载。去掉 --dry-run 开始下载。")
        return

    ok, failed = 0, []
    for i, item in enumerate(todo, 1):
        print(f"[{i}/{len(todo)}] {item['bvid']}  {_cut(item['title'], 40)}")
        try:
            result = download_video(api, item["bvid"], qn=args.quality, out_dir=args.out,
                                    threads=args.threads)
            ledger.record(item["bvid"], result["file"], result["quality"])
            print(f"        -> {result['quality']}  {result['file']}")
            ok += 1
        except Exception as exc:
            print(f"        -> 失败: {exc}")
            failed.append((item["bvid"], str(exc)))
        if i < len(todo):
            time.sleep(args.interval)

    print(f"\n完成 {ok}/{len(todo)}，跳过 {skipped} 个已下载")
    if failed:
        print("失败清单（重跑会自动重试这些）：")
        for bvid, reason in failed:
            print(f"  {bvid}  {reason}")


def build_parser():
    parser = argparse.ArgumentParser(prog="bili", description="B 站搜索与下载工具")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("search", help="按关键词搜索视频")
    p.add_argument("keyword")
    p.add_argument("-p", "--page", type=int, default=1)
    p.add_argument("-n", "--size", type=int, default=20)
    p.add_argument("--order", default="default",
                   choices=["default", "play", "new", "danmaku", "favorite"])
    p.add_argument("--duration", choices=["lt10", "10-30", "30-60", "gt60"])
    p.add_argument("--fresh", action="store_true",
                   help="跳过缓存强制重搜（默认 24 小时内同一搜索直接用缓存，不发请求）")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_search)

    p = sub.add_parser("video", help="查看单个视频详情")
    p.add_argument("bvid")
    p.add_argument("--desc-lines", type=int, default=0,
                   help="简介最多显示几行，0 或省略表示全部")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_video)

    p = sub.add_parser("up", help="查看 UP 主信息、投稿、合集")
    p.add_argument("mid")
    p.add_argument("--videos", action="store_true", help="列投稿（需登录）")
    p.add_argument("--groups", action="store_true", help="列合集与系列")
    p.add_argument("-p", "--page", type=int, default=1)
    p.add_argument("-n", "--limit", type=int, default=30)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_up)

    p = sub.add_parser("login", help="扫码登录")
    p.add_argument("--force", action="store_true")
    p.add_argument("--cdp", action="store_true",
                   help="从 CDP 浏览器导出登录态（需先运行 launch_chrome.py）")
    p.set_defaults(func=cmd_login)

    p = sub.add_parser("dl", help="下载单个视频")
    p.add_argument("bvid")
    p.add_argument("-q", "--quality", default=None, help="1080p/720p/480p/原值数字")
    p.add_argument("-o", "--out", default="downloads")
    p.add_argument("--cid", type=int, default=None, help="分P 的 cid")
    p.add_argument("--threads", type=int, default=4)
    p.add_argument("--keep-parts", action="store_true")
    p.set_defaults(func=cmd_dl)

    p = sub.add_parser("dl-up", help="批量下载 UP 主的视频")
    p.add_argument("mid")
    p.add_argument("-n", "--limit", type=int, default=10, help="最多下几个")
    p.add_argument("--all", action="store_true", help="全部下载（忽略 -n）")
    p.add_argument("--season", type=int, default=None,
                   help="只下某个合集（不需要登录）")
    p.add_argument("--order", default="pubdate",
                   choices=["pubdate", "click", "stow"], help="投稿排序")
    p.add_argument("--dry-run", action="store_true", help="只列清单不下载")
    p.add_argument("--check", action="store_true",
                   help="配合 --dry-run，逐个查权限并标出充电专属（会多花 N 次请求）")
    p.add_argument("-q", "--quality", default=None)
    p.add_argument("-o", "--out", default="downloads")
    p.add_argument("--threads", type=int, default=4)
    p.add_argument("--interval", type=float, default=3.0, help="每个视频之间的间隔秒数")
    p.set_defaults(func=cmd_dl_up)

    return parser


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass

    parser = build_parser()
    args = parser.parse_args(argv)
    api = BiliApi(BiliClient())
    try:
        args.func(api, args)
    except BiliError as exc:
        print(f"接口错误: {exc}")
        if exc.code in (-403, -101):
            print("该接口需要登录，执行: bili login")
        elif exc.code == -412:
            print("这是风控，不是关键词问题。等几分钟再试，登录后阈值会高一截。")
        return 1
    return 0
