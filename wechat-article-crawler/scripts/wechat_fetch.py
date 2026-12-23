# -*- coding: utf-8 -*-
r"""微信公众号文章抓取：正文 + 图片本地化，产出离线 HTML。

用法:
    python wechat_fetch.py <文章URL> [输出根目录]

示例:
    python wechat_fetch.py https://mp.weixin.qq.com/s/XHcWQeEi3vtb_iYXivZgqw
    python wechat_fetch.py https://mp.weixin.qq.com/s/xxxx D:\somewhere

输出:
    <输出根目录>/<文章标题>/
        ├─ <文章标题>.html    离线可读的正文（图片、语音已本地化，视频位留 iframe 占位）
        ├─ images/            正文全部图片
        ├─ audio/             正文全部语音（mp3，如有）
        └─ source_url.txt     原文 URL（video_grab.js 要用）

依赖:
    pip install requests beautifulsoup4 lxml

说明:
    视频抓取需第二步：node <本脚本同目录>\video_grab.js <文章文件夹>，
    详见上级目录 SKILL.md 与 references\微信公众号抓取踩坑记录.md。
"""
import os
import re
import sys
import mimetypes

import requests
from bs4 import BeautifulSoup

sys.stdout.reconfigure(encoding="utf-8")

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    )
}

CSS = """
body { max-width: 760px; margin: 0 auto; padding: 24px 16px 64px;
       font-family: -apple-system, "Segoe UI", "Microsoft YaHei", sans-serif;
       color: #2b2b2b; line-height: 1.9; background: #fff; }
h1.title { font-size: 24px; line-height: 1.4; margin-bottom: 8px; }
.meta { color: #888; font-size: 13px; margin-bottom: 28px;
        padding-bottom: 12px; border-bottom: 1px solid #eee; }
#js_content img { max-width: 100%; height: auto; display: block; margin: 12px auto; }
#js_content p, #js_content section { margin: 1em 0; }
#js_content blockquote { border-left: 3px solid #ddd; margin: 1em 0;
                         padding: 4px 16px; color: #666; }
#js_content table { border-collapse: collapse; max-width: 100%; }
#js_content td, #js_content th { border: 1px solid #ddd; padding: 6px 10px; }
"""


def log(article_dir, msg):
    line = str(msg)
    if article_dir:
        with open(os.path.join(article_dir, "run.log"), "a", encoding="utf-8") as f:
            f.write(line + "\n")
            f.flush()
    print(line, flush=True)


def guess_ext(url, resp):
    m = re.search(r"wx_fmt=(\w+)", url)
    if m:
        return m.group(1).lower()
    ctype = resp.headers.get("Content-Type", "")
    ext = mimetypes.guess_extension(ctype.split(";")[0].strip())
    return ext.lstrip(".") if ext else "jpg"


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    url = sys.argv[1]
    out_root = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.getcwd(), "output")
    os.makedirs(out_root, exist_ok=True)

    log(None, "[1/4] 请求文章页: " + url)
    r = requests.get(url, headers=HEADERS, timeout=30)
    r.raise_for_status()
    r.encoding = "utf-8"
    soup = BeautifulSoup(r.text, "lxml")

    title = None
    og = soup.find("meta", property="og:title")
    if og and og.get("content"):
        title = og["content"]
    if not title:
        h1 = soup.find("h1", id="activity-name")
        if h1:
            title = h1.get_text(strip=True)
    author = ""
    js_name = soup.find("span", class_="rich_media_meta_nickname") or soup.find("a", id="js_name")
    if js_name:
        author = js_name.get_text(strip=True)
    publish_time = ""
    em = soup.find("em", id="publish_time")
    if em:
        publish_time = em.get_text(strip=True)

    content = soup.find("div", id="js_content")
    if content is None:
        log(None, "[错误] 未找到 #js_content，可能被反爬拦截或链接无效")
        sys.exit(2)

    safe_title = re.sub(r'[\\/:*?"<>|]', "", title or "article").strip()[:60]
    article_dir = os.path.join(out_root, safe_title)
    os.makedirs(article_dir, exist_ok=True)
    log(article_dir, "标题: %s | 账号: %s | 时间: %s" % (title, author, publish_time))
    log(article_dir, "输出目录: " + article_dir)

    # 原文 URL 落盘，供 video_grab.js 使用
    with open(os.path.join(article_dir, "source_url.txt"), "w", encoding="utf-8") as f:
        f.write(url)

    # [2/4] 下载图片
    img_dir = os.path.join(article_dir, "images")
    os.makedirs(img_dir, exist_ok=True)
    imgs = content.find_all("img")
    log(article_dir, "[2/4] 正文共 %d 张图片，开始下载..." % len(imgs))
    ok, fail = 0, 0
    for i, img in enumerate(imgs):
        src = img.get("data-src") or img.get("src") or ""
        if not src.startswith("http"):
            continue
        try:
            ir = requests.get(src, headers=HEADERS, timeout=30)
            ir.raise_for_status()
            fname = "img_%03d.%s" % (i, guess_ext(src, ir))
            with open(os.path.join(img_dir, fname), "wb") as f:
                f.write(ir.content)
            img["src"] = "images/" + fname
            for attr in ("data-src", "data-lazy-bgimg", "data-type", "data-w"):
                if img.has_attr(attr):
                    del img[attr]
            ok += 1
        except Exception as e:
            fail += 1
            log(article_dir, "    [失败] #%d %s -> %r" % (i, src[:80], e))
    log(article_dir, "    下载完成: 成功 %d, 失败 %d" % (ok, fail))

    # [2b/4] 下载语音（mp-common-mpaudio / mpvoice，voice_encode_fileid 即 mediaid；
    #        直链无签名时效，纯 requests 可下，无需浏览器）
    audio_dir = os.path.join(article_dir, "audio")
    voices = content.find_all(attrs={"voice_encode_fileid": True})
    a_ok, a_fail = 0, 0
    if voices:
        os.makedirs(audio_dir, exist_ok=True)
        log(article_dir, "[2b/4] 正文共 %d 段语音，开始下载..." % len(voices))
    for el in voices:
        mid = el["voice_encode_fileid"]
        try:
            ar = requests.get(
                "https://res.wx.qq.com/voice/getvoice?mediaid=" + mid,
                headers=HEADERS, timeout=30)
            ar.raise_for_status()
            if not ar.content or len(ar.content) < 1024:
                raise RuntimeError("响应过小: %d 字节" % len(ar.content))
            with open(os.path.join(audio_dir, mid + ".mp3"), "wb") as f:
                f.write(ar.content)
            audio_tag = soup.new_tag("audio")
            audio_tag["controls"] = ""
            audio_tag["preload"] = "none"
            audio_tag["src"] = "audio/%s.mp3" % mid
            audio_tag["style"] = "width:100%;margin:12px 0;"
            el.replace_with(audio_tag)
            a_ok += 1
        except Exception as e:
            a_fail += 1
            log(article_dir, "    [失败] 语音 %s -> %r" % (mid, e))
    if voices:
        log(article_dir, "    语音完成: 成功 %d, 失败 %d" % (a_ok, a_fail))

    # [3/4] 组装 HTML（视频 iframe 原样保留，等 video_grab.js 替换）
    doc = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>%s</title>
<style>%s</style>
</head>
<body>
<h1 class="title">%s</h1>
<div class="meta">公众号: %s &nbsp;|&nbsp; 发布时间: %s &nbsp;|&nbsp; 原文: <a href="%s">%s</a></div>
<div id="js_content">%s</div>
</body>
</html>
""" % (title, CSS, title, author, publish_time, url, url, content.decode_contents())

    html_path = os.path.join(article_dir, safe_title + ".html")
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(doc)
    log(article_dir, "[3/4] 已写出: %s (%d 字节)" % (html_path, os.path.getsize(html_path)))

    # [4/4] 汇总
    n_img = len([x for x in os.listdir(img_dir)]) if os.path.isdir(img_dir) else 0
    n_audio = len([x for x in os.listdir(audio_dir)]) if os.path.isdir(audio_dir) else 0
    grab_js = os.path.join(os.path.dirname(os.path.abspath(__file__)), "video_grab.js")
    log(article_dir, "[4/4] images/ %d 个文件, audio/ %d 段。如文中有视频，接着执行:"
        "\n    node \"%s\" \"%s\"" % (n_img, n_audio, grab_js, article_dir))


if __name__ == "__main__":
    main()
