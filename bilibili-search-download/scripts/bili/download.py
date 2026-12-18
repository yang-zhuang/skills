"""DASH 下载器：选流、分片并发下载、ffmpeg 合并。

B 站把音视频拆成两条流，必须分别下完再用 ffmpeg -c copy 合并，
不重新编码，因此无损且很快。
"""

import os
import re
import shutil
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .api import QUALITY_ALIAS, QUALITY_NAME

REFERER = "https://www.bilibili.com/"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

# 编码优先级：AVC 兼容性最好（Windows 自带播放器免解码器），其次 HEVC，最后 AV1
CODEC_PRIORITY = {7: 0, 12: 1, 13: 2}
CODEC_NAME = {7: "AVC", 12: "HEVC", 13: "AV1"}

_ILLEGAL = re.compile(r'[\\/:*?"<>|\r\n\t]')


def safe_name(text: str, limit: int = 80) -> str:
    cleaned = _ILLEGAL.sub("_", text or "").strip().strip(".")
    return (cleaned[:limit] or "untitled").strip()


def resolve_qn(value):
    """把 '1080p' / '80' / None 解析成 qn 整数。"""
    if value is None:
        return None
    if isinstance(value, int):
        return value
    text = str(value).strip().lower()
    if text.isdigit():
        return int(text)
    return QUALITY_ALIAS.get(text)


def pick_streams(playurl_data: dict, target_qn=None) -> dict:
    """从 playurl 返回中挑出实际可用的最高（或指定）画质。"""
    dash = playurl_data.get("dash") or {}
    videos = dash.get("video") or []
    if not videos:
        durl = playurl_data.get("durl") or []
        if durl:
            return {"mode": "durl", "video": durl[0], "audio": None,
                    "qn": playurl_data.get("quality"), "available": []}
        raise RuntimeError("该视频没有返回可用的流（可能是付费/番剧/地区限制）")

    by_qn = {}
    for stream in videos:
        by_qn.setdefault(stream["id"], []).append(stream)
    available = sorted(by_qn, reverse=True)

    if target_qn:
        matched = [q for q in available if q <= target_qn]
        if not matched:
            raise RuntimeError(
                f"该视频实际只提供 {available}（{', '.join(QUALITY_NAME.get(q, str(q)) for q in available)}），"
                f"拿不到 {QUALITY_NAME.get(target_qn, target_qn)}"
            )
        chosen_qn = matched[0]
    else:
        chosen_qn = available[0]

    stream = sorted(by_qn[chosen_qn],
                    key=lambda s: CODEC_PRIORITY.get(s.get("codecid"), 9))[0]
    audios = dash.get("audio") or []
    audio = max(audios, key=lambda a: a.get("bandwidth", 0)) if audios else None

    return {
        "mode": "dash",
        "video": stream,
        "audio": audio,
        "qn": chosen_qn,
        "codec": CODEC_NAME.get(stream.get("codecid"), str(stream.get("codecid"))),
        "resolution": f"{stream.get('width')}x{stream.get('height')}",
        "available": [{"qn": q, "name": QUALITY_NAME.get(q, str(q)),
                       "res": f"{by_qn[q][0].get('width')}x{by_qn[q][0].get('height')}"}
                      for q in available],
    }


class _Progress:
    """每 10% 打一次，避免多线程分片把进度刷成流水账。"""

    def __init__(self, total, label):
        self.total = total
        self.done = 0
        self.label = label
        self.lock = threading.Lock()
        self.last_bucket = -1

    def add(self, n):
        with self.lock:
            self.done += n
            if not self.total:
                return
            pct = int(self.done * 100 / self.total)
            bucket = pct // 10
            if bucket > self.last_bucket:
                self.last_bucket = bucket
                sys.stdout.write(f"\r  {self.label} {pct:3d}%  "
                                 f"{self.done/1048576:.1f}/{self.total/1048576:.1f} MB")
                sys.stdout.flush()

    def finish(self):
        with self.lock:
            if self.total and self.last_bucket < 10:
                sys.stdout.write(f"\r  {self.label} 100%  {self.total/1048576:.1f} MB\n")
            else:
                # 进度行以 \r 结尾，这里补一个换行，否则后面的输出会粘在同一行
                sys.stdout.write("\n")
            sys.stdout.flush()


def _content_length(url: str) -> int:
    import requests
    resp = requests.get(url, headers={"User-Agent": UA, "Referer": REFERER, "Range": "bytes=0-0"},
                        timeout=30)
    if resp.status_code == 206:
        total = resp.headers.get("Content-Range", "").split("/")[-1]
        return int(total) if total.isdigit() else 0
    return int(resp.headers.get("Content-Length", 0) or 0)


def _fetch_range(url, start, end, path, referer, progress):
    import requests
    headers = {"User-Agent": UA, "Referer": referer, "Range": f"bytes={start}-{end}"}
    for attempt in range(4):
        try:
            resp = requests.get(url, headers=headers, timeout=60)
            if resp.status_code in (200, 206):
                with open(path, "r+b") as fh:
                    fh.seek(start)
                    fh.write(resp.content)
                progress.add(len(resp.content))
                return
        except Exception:
            pass
        if attempt == 3:
            raise RuntimeError(f"分片下载失败: bytes={start}-{end}")


def download_stream(stream: dict, out_path: Path, label: str, referer=REFERER, threads=4):
    # dash 用 baseUrl，老格式 durl 用 url
    url = stream.get("baseUrl") or stream.get("base_url") or stream.get("url")
    if not url:
        raise RuntimeError(f"流里没有下载地址，字段: {sorted(stream.keys())}")
    total = _content_length(url)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with open(out_path, "wb") as fh:
        if total:
            fh.truncate(total)

    progress = _Progress(total, label)
    if not total:
        # 拿不到长度就整块下
        _fetch_range(url, 0, 0, out_path, referer, progress)
        return out_path

    chunk = max(1 << 20, total // (threads * 4))
    ranges = [(i, min(i + chunk - 1, total - 1)) for i in range(0, total, chunk)]
    with ThreadPoolExecutor(max_workers=threads) as pool:
        futures = [pool.submit(_fetch_range, url, s, e, out_path, referer, progress)
                   for s, e in ranges]
        for fut in futures:
            fut.result()
    progress.finish()
    return out_path


def find_ffmpeg(explicit=None) -> str:
    if explicit and Path(explicit).exists():
        return str(explicit)
    local = Path(__file__).resolve().parent.parent / "tools" / "ffmpeg.exe"
    if local.exists():
        return str(local)
    found = shutil.which("ffmpeg")
    if found:
        return found
    raise RuntimeError("找不到 ffmpeg，请放到 tools/ffmpeg.exe 或装到 PATH")


def merge(video: Path, audio: Path, out: Path, ffmpeg=None):
    exe = find_ffmpeg(ffmpeg)
    cmd = [exe, "-y", "-loglevel", "error", "-i", str(video)]
    if audio:
        cmd += ["-i", str(audio)]
    cmd += ["-c", "copy", "-movflags", "+faststart", str(out)]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg 合并失败: {result.stderr.strip()[:300]}")
    return out


def probe_duration(path: Path) -> float:
    """用 ffmpeg 读文件的真实时长（秒）。"""
    exe = find_ffmpeg()
    proc = subprocess.run([exe, "-i", str(path), "-hide_banner"],
                          capture_output=True, text=True, errors="ignore")
    match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", proc.stderr or "")
    if not match:
        return 0.0
    hours, minutes, seconds = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def verify_duration(path: Path, expected: int, tolerance_ratio=0.9, tolerance_sec=15):
    """校验落盘文件时长。

    充电专属、付费课程、部分大会员内容，未登录请求 playurl 会返回 code=0
    但只给一小段试看流。不校验就会安静地存下残片。
    """
    if not path.exists():
        raise RuntimeError(f"文件没生成: {path}")
    if not expected:
        return 0.0
    actual = probe_duration(path)
    if not actual:
        return 0.0
    threshold = max(expected * tolerance_ratio, expected - tolerance_sec)
    if actual < threshold:
        path.unlink(missing_ok=True)
        raise RuntimeError(
            f"只下到 {actual:.0f} 秒，原片 {expected} 秒 —— 这是试看片段，"
            f"该视频需要充电/付费/大会员权限，已删除残缺文件"
        )
    return actual


def download_video(api, bvid: str, cid=None, qn=None, out_dir="downloads",
                   threads=4, keep_parts=False, ffmpeg=None, on_info=None):
    info = api.video(bvid)

    # 充电专属：在下载前就拦掉，别白下 20 秒试看片段
    if info.get("is_upower_exclusive") and not info.get("is_upower_play"):
        raise RuntimeError(
            "充电专属视频，当前账号未解锁（is_upower_exclusive=true, is_upower_play=false）"
        )

    cid = cid or info["cid"]
    quality = resolve_qn(qn)

    pages = info.get("pages") or []
    expected = (pages[0].get("duration") if pages else None) or info.get("duration")

    data = api.playurl(bvid, cid, qn=quality or 127)
    picked = pick_streams(data, quality)

    if on_info:
        on_info(info, picked)

    base = Path(out_dir)
    stem = safe_name(f"{info['title']}")
    referer = f"https://www.bilibili.com/video/{bvid}"

    if picked["mode"] == "durl":
        raw = base / f"{stem}.mp4"
        download_stream(picked["video"], raw, "视频", referer, threads)
        verify_duration(raw, expected)
        return {"file": str(raw), "quality": QUALITY_NAME.get(picked["qn"], picked["qn"])}

    video_part = base / f"{stem}.video.m4s"
    audio_part = base / f"{stem}.audio.m4s"
    final = base / f"{stem}.mp4"

    download_stream(picked["video"], video_part, "视频", referer, threads)
    if picked["audio"]:
        download_stream(picked["audio"], audio_part, "音频", referer, threads)
    else:
        print("  警告: 没有音频流，成片会是无声的")

    merge(video_part, audio_part if picked["audio"] else None, final, ffmpeg)

    if not keep_parts:
        for part in (video_part, audio_part):
            if part.exists():
                part.unlink()

    verify_duration(final, expected)

    return {
        "file": str(final),
        "quality": QUALITY_NAME.get(picked["qn"], str(picked["qn"])),
        "codec": picked.get("codec"),
        "resolution": picked.get("resolution"),
    }
