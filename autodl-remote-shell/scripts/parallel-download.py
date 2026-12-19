"""ModelScope 单文件分片并发下载。

modelscope CLI 的 --max-workers 只并行「不同文件」，对单个数 GB 的 safetensors 无效；
本脚本对单个文件按 Range 分片并发，绕开单连接限速（实测 1.99 -> 5.29 MB/s）。

用法（在实例上，先 unset 所有代理）：
    python parallel_download.py <url> <输出文件> [并发数，默认 8]

URL 用 ModelScope 的 resolve 直链，例如：
    https://www.modelscope.cn/models/Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice/resolve/master/model.safetensors
"""
import hashlib
import os
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

CHUNK = 16 * 1024 * 1024


def resolve(url):
    """用 Range: bytes=0-0 拿到重定向后的 CDN 地址与文件总长。

    ModelScope 的 CDN 对 HEAD 不返回 Content-Length，但对 Range 请求返回
    Content-Range: bytes 0-0/<总长>，从里面反解最可靠。
    """
    req = urllib.request.Request(url, headers={"Range": "bytes=0-0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        cr = r.headers.get("Content-Range")
        if cr and "/" in cr:
            size = int(cr.rsplit("/", 1)[1])
        else:
            size = int(r.headers["Content-Length"])
        r.read(1)
        return r.geturl(), size


def fetch(real_url, out, start, end):
    req = urllib.request.Request(real_url, headers={"Range": "bytes=%d-%d" % (start, end)})
    with urllib.request.urlopen(req, timeout=120) as r:
        if r.status != 206:
            raise RuntimeError("分片 %d 返回 %d，源站不支持 Range" % (start, r.status))
        data = r.read()
    if len(data) != end - start + 1:
        raise RuntimeError("分片 %d 长度不符: %d" % (start, len(data)))
    with open(out, "r+b") as f:
        f.seek(start)
        f.write(data)
    return len(data)


def main():
    url, out = sys.argv[1], sys.argv[2]
    workers = int(sys.argv[3]) if len(sys.argv) > 3 else 8
    real_url, size = resolve(url)
    print("real_url: %s" % real_url, flush=True)
    print("size: %d bytes (%.2f GiB)" % (size, size / 1024 ** 3), flush=True)

    with open(out, "wb") as f:
        f.truncate(size)
    ranges = [(i * CHUNK, min(size - 1, (i + 1) * CHUNK - 1)) for i in range((size + CHUNK - 1) // CHUNK)]
    print("chunks: %d, workers: %d" % (len(ranges), workers), flush=True)

    t0 = time.time()
    total = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(fetch, real_url, out, s, e) for s, e in ranges]
        for fu in as_completed(futures):
            total += fu.result()
    dt = time.time() - t0
    print("downloaded %d bytes in %.1fs = %.2f MB/s" % (total, dt, total / 1e6 / dt), flush=True)

    if total != size:
        raise RuntimeError("总长度不符: %d != %d" % (total, size))
    h = hashlib.sha256()
    with open(out, "rb") as f:
        for block in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(block)
    print("sha256: %s" % h.hexdigest(), flush=True)


if __name__ == "__main__":
    main()
