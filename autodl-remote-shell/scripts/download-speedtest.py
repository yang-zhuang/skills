"""远端测速：ModelScope vs hf-mirror，单连接 vs 8 连接。

只取每个文件的头部区间做 Range 请求，不落盘、不下载完整文件。
"""

import os
import sys

import paramiko

sys.stdout.reconfigure(encoding="utf-8")

HOST = "connect.westd.seetacloud.com"
PORT = 29008
PW = os.environ["WB_PW"]

REMOTE = r'''
import json
import ssl
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

UA = {"User-Agent": "Mozilla/5.0"}
REPO = "ISTA-DASLab/Qwen3.8-Flash-Next-GSQ-RCO-GGUF"


def opener():
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def fetch(url, timeout=20):
    req = urllib.request.Request(url, headers=UA)
    with opener().open(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", "replace")


def speed_one(url, label, secs=15):
    req = urllib.request.Request(url, headers=dict(UA, Range="bytes=0-33554431"))
    t0 = time.time()
    total = 0
    try:
        with opener().open(req, timeout=15) as resp:
            while True:
                chunk = resp.read(262144)
                if not chunk:
                    break
                total += len(chunk)
                if time.time() - t0 >= secs:
                    break
    except Exception as exc:
        print("  %-18s FAIL  %s" % (label, exc))
        return 0.0
    dt = max(time.time() - t0, 0.001)
    mb = total / 1048576.0
    print("  %-18s %7.1f MB / %5.1f s = %6.2f MB/s" % (label, mb, dt, mb / dt))
    return mb / dt


def speed_multi(url, n, label, seg=8 * 1024 * 1024, secs=15):
    def one(idx):
        start = idx * seg
        end = start + seg - 1
        req = urllib.request.Request(
            url, headers=dict(UA, Range="bytes=%d-%d" % (start, end))
        )
        total = 0
        t0 = time.time()
        try:
            with opener().open(req, timeout=15) as resp:
                while True:
                    chunk = resp.read(262144)
                    if not chunk:
                        break
                    total += len(chunk)
                    if time.time() - t0 >= secs:
                        break
        except Exception:
            return 0
        return total

    t0 = time.time()
    with ThreadPoolExecutor(max_workers=n) as pool:
        parts = list(pool.map(one, range(n)))
    dt = max(time.time() - t0, 0.001)
    mb = sum(parts) / 1048576.0
    print("  %-18s %7.1f MB / %5.1f s = %6.2f MB/s" % (label, mb, dt, mb / dt))
    return mb / dt


print("=== 1. ModelScope 文件清单 ===")
raw = fetch(
    "https://www.modelscope.cn/api/v1/models/"
    + REPO
    + "/repo/files?Revision=master&Recursive=true"
)
data = json.loads(raw)
files = data.get("Data", {}).get("Files", [])
iq3 = [f for f in files if str(f.get("Path", "")).startswith("IQ3_S/")]
for f in iq3:
    print("  %-62s %s" % (f.get("Path"), f.get("Size")))
print("  仓库文件总数:", len(files))

if not iq3:
    raise SystemExit("没查到 IQ3_S 子目录，停")

first = iq3[0]["Path"]
ms_url = "https://www.modelscope.cn/models/" + REPO + "/resolve/master/" + first
hf_url = "https://hf-mirror.com/" + REPO + "/resolve/main/" + first
print("  测速目标:", first)

print()
print("=== 2. 单连接（32MB Range）===")
speed_one(ms_url, "ModelScope x1")
speed_one(hf_url, "hf-mirror  x1")

print()
print("=== 3. 8 连接并发（各 8MB Range）===")
speed_multi(ms_url, 8, "ModelScope x8")
speed_multi(hf_url, 8, "hf-mirror  x8")

print()
print("=== 4. 本机磁盘余量 ===")
print("  见上一轮 df：/root/autodl-tmp 269G 可用")
'''


def main() -> int:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(
        HOST,
        port=PORT,
        username="root",
        password=PW,
        look_for_keys=False,
        allow_agent=False,
        timeout=20,
        banner_timeout=30,
        auth_timeout=30,
    )
    cmd = "unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY; /root/miniconda3/bin/python - <<'PY'\n" + REMOTE + "\nPY"
    _, stdout, stderr = client.exec_command(cmd, timeout=240)
    out = stdout.read().decode("utf-8", "replace")
    err = stderr.read().decode("utf-8", "replace")
    rc = stdout.channel.recv_exit_status()
    print(out.rstrip())
    if err.strip():
        print("[stderr]", err.rstrip()[:3000])
    print("[rc=%d]" % rc)
    client.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
