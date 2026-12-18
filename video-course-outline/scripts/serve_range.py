# -*- coding: utf-8 -*-
"""支持 HTTP Range 的本地静态服务器（视频能 seek 的关键）。

为什么需要它：有些预览面板/静态服务器不支持 Range（返回 200、无 Accept-Ranges），
  浏览器就无法对未缓冲的大视频随机定位 —— 点时间戳总是从头播。
  本服务器对 Range 请求返回 206 + Content-Range，视频即可秒跳。

用法：
  python serve_range.py --root . --port 8899 --open 课程大纲.html
  python serve_range.py --root <输出根> --find     # 自动找 <输出根>/<分类>/<视频>/课程大纲.html（最近修改的），并打开浏览器
"""
import argparse
import glob
import os
import re
import sys
import urllib.parse
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


class RangeHandler(SimpleHTTPRequestHandler):
    extensions_map = dict(SimpleHTTPRequestHandler.extensions_map)
    extensions_map.update({".mp4": "video/mp4", ".m4v": "video/mp4", ".webm": "video/webm",
                           ".srt": "text/plain; charset=utf-8", ".json": "application/json; charset=utf-8"})

    def send_head(self):
        path = self.translate_path(self.path)
        if os.path.isdir(path):
            return SimpleHTTPRequestHandler.send_head(self)
        try:
            f = open(path, "rb")
        except OSError:
            self.send_error(404, "not found")
            return None
        size = os.fstat(f.fileno()).st_size
        ctype = self.guess_type(path)
        rng = self.headers.get("Range")
        start, end = 0, size - 1
        partial = False
        if rng:
            m = re.match(r"bytes=(\d*)-(\d*)", rng.strip())
            if m and (m.group(1) or m.group(2)):
                partial = True
                start = int(m.group(1)) if m.group(1) else 0
                end = int(m.group(2)) if m.group(2) else size - 1
                end = min(end, size - 1)
                if start > end:
                    self.send_error(416, "range not satisfiable")
                    f.close()
                    return None
        length = end - start + 1
        self.send_response(206 if partial else 200)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        if partial:
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
        self.end_headers()
        if self.command == "HEAD":
            f.close()
            return None
        f.seek(start)
        remaining = length
        try:
            while remaining > 0:
                chunk = f.read(min(1 << 16, remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)
        finally:
            f.close()
        return None

    def log_message(self, fmt, *args):
        if args and ".jpg" in str(args[0]):
            return
        sys.stderr.write("%s %s\n" % (self.address_string(), fmt % args))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--port", type=int, default=8899)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--open", default="", help="启动后自动用浏览器打开的文件名（相对 root）")
    ap.add_argument("--find", action="store_true", help="在 root 下自动找最新的 课程大纲.html（*/*/ 或 */ 或根），以其所在目录为 root 并打开")
    args = ap.parse_args()

    root = os.path.abspath(args.root)
    if args.find:
        cands = (glob.glob(os.path.join(root, "*", "*", "课程大纲.html"))
                 + glob.glob(os.path.join(root, "*", "课程大纲.html"))
                 + glob.glob(os.path.join(root, "课程大纲.html")))
        if not cands:
            sys.exit("没找到 课程大纲.html（在 %s 的 */*/ 下找过）" % root)
        target = max(cands, key=os.path.getmtime)
        root = os.path.dirname(target)
        args.open = os.path.basename(target)
        print("found: %s" % target)
    os.chdir(root)
    try:
        srv = ThreadingHTTPServer((args.host, args.port), RangeHandler)
    except OSError as e:
        sys.exit("端口 %d 起不来（%s）。换 --port 再试。" % (args.port, e))

    url = "http://%s:%d/" % (args.host, args.port)
    if args.open:
        url += urllib.parse.quote(args.open)
        webbrowser.open(url)
    print("serving %s at %s  (Ctrl+C 停止)" % (root, url))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
