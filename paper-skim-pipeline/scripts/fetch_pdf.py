# -*- coding: utf-8 -*-
"""fetch_pdf.py -- 从 arXiv（或任意直链）取论文 PDF 并当场验收（机制脚本）

用法:
    python fetch_pdf.py <arxiv_id|url> <out.pdf> [--version v3] [--force]
    python fetch_pdf.py <直链> <out.pdf> [--force]        # OpenReview / 会议官网等
    python fetch_pdf.py --list <arxiv_id>                 # 只查版本，不下载

    通道控制:
      --proxy http://127.0.0.1:7897   指定代理
      --no-proxy                      强制直连
      （都不给：先探测本机常见代理端口，再读 HTTPS_PROXY 环境变量，最后直连）

<arxiv_id|url> 接受:
    2406.06484 / 2406.06484v3 / https://arxiv.org/abs/2406.06484v3
    https://arxiv.org/pdf/2406.06484 / arxiv.org/pdf/2406.06484v3.pdf

为什么需要这个脚本（而不是"顺手 curl 一下"）：

  1) 通道。arXiv 在国内的下载速度取决于走哪条通道，实测差 13 倍（2026-12-04 本机）：
         curl + 用户代理 127.0.0.1:7897 ...... 530-695 KB/s（439KB / 0.83 秒）
         curl + WorkBuddy 注入的 56835 ......  56.6 KB/s（7.77 秒）
         curl 直连（--noproxy '*'） .........  39.3 KB/s（11.19 秒）
     Python 的 urllib / requests 会自动读 HTTP(S)_PROXY 环境变量，一旦环境里被注入了
     慢代理，它们就"静默地"走最慢那条。所以本脚本默认用系统 curl，并优先探测本地代理端口。

  2) 版本。同一篇 arXiv 有多个版本，页码与附录编号会变：task-007 用 v6（25 页），
     task-008 手工要了 v3（28 页，附录 A 才有 WY 归纳），两份稿子的页码无法交叉引用。
     本脚本默认取最新版，并在指定旧版时明确警告。

  3) 完整性。落地页 HTML、TLS 中断、只下了一半，三者都能"生成一个 .pdf 文件"，
     直到 unpack_pdf 才炸。这里在下载当场查 %PDF 头、%%EOF 尾、页数。

  4) 取证。输出字节数 + sha256 + 页数 + 版本，直接贴进 meta.json。
     ⚠ sha256 只证明"两次拿到的是同一份字节"，**不证明版本**——实测同一个 v3 两次下载，
     字节数、页数、逐页文本完全一致，sha256 却不同（arXiv 侧重新出过文件）。
     版本只认 vN，不认哈希。

退出码:
    0  成功（或 --list 成功）
    1  用法/参数错，或网络失败（所有镜像都试过）
    2  下载到了但验收不通过（文件改名 <out>.bad 供排查，不污染正式路径）
"""
import hashlib
import os
import re
import shutil
import socket
import subprocess
import sys
import urllib.parse
import urllib.request

UA = "paper-skim-pipeline/1.0 (fetch_pdf; +local research use)"
TIMEOUT = 60
CHUNK = 1 << 16
SLOW_BPS = 40 * 1024          # 低于 40KB/s 视为"通道选错了"，提示换代理

# 按顺序尝试：直连 -> 导出镜像（DESIGN v1.4：arxiv.org 直连曾遇 schannel TLS 握手失败，
# export.arxiv.org 可通）。http 兜底放最后，仅用于 https 被中间设备拦死的情况。
PDF_HOSTS = (
    "https://arxiv.org/pdf/{tag}",
    "https://export.arxiv.org/pdf/{tag}",
    "http://export.arxiv.org/pdf/{tag}",
)
API_URL = "http://export.arxiv.org/api/query?id_list={aid}"

# 常见本地代理端口（Clash 7897 / Clash 旧版 7890 / v2ray 10809 / ssr 1080）
PROBE_PORTS = (7897, 7890, 10809, 10808, 1080, 8889)

ID_RE = re.compile(r"(\d{4}\.\d{4,5})(?:v(\d+))?")


# ---------------------------------------------------------------- 通道选择

def port_listening(port: int, host: str = "127.0.0.1") -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.15):
            return True
    except OSError:
        return False


def pick_channel(explicit, no_proxy: bool):
    """返回 (proxy_url|None, 人类可读说明)。"""
    if no_proxy:
        return None, "直连（--no-proxy 强制）"
    if explicit:
        return explicit, f"指定代理 {explicit}"
    for p in PROBE_PORTS:
        if port_listening(p):
            return f"http://127.0.0.1:{p}", f"探测到本地代理 127.0.0.1:{p}"
    for key in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy"):
        v = os.environ.get(key)
        if v:
            return v, f"环境变量 {key}={v}"
    return None, "直连（未发现可用代理）"


def have_curl() -> bool:
    return shutil.which("curl") is not None


# ---------------------------------------------------------------- 取数据

def curl_fetch(url: str, dest: str, proxy, timeout: int = TIMEOUT):
    """用系统 curl 下载。返回 (bytes, speed_Bps, content_type)。失败抛 RuntimeError。"""
    cmd = ["curl", "-L", "--fail", "--silent", "--show-error",
           "--max-time", str(timeout), "-A", UA,
           "-o", dest + ".part",
           "-w", "%{http_code} %{size_download} %{speed_download} %{content_type}"]
    if proxy:
        cmd += ["--proxy", proxy]
    else:
        cmd += ["--noproxy", "*"]
    cmd.append(url)
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise RuntimeError(f"curl exit={r.returncode} {(r.stderr or '').strip()[:200]}")
    parts = (r.stdout or "").strip().split()
    code = parts[0] if parts else "?"
    size = int(float(parts[1])) if len(parts) > 1 else 0
    speed = float(parts[2]) if len(parts) > 2 else 0.0
    ctype = parts[3] if len(parts) > 3 else ""
    if not code.startswith("2"):
        raise RuntimeError(f"HTTP {code}")
    if "html" in ctype.lower():
        raise RuntimeError(f"返回 HTML 落地页（Content-Type: {ctype}），不是 PDF")
    if size == 0 and os.path.exists(dest + ".part"):
        size = os.path.getsize(dest + ".part")
    os.replace(dest + ".part", dest)
    return size, speed, ctype


def urllib_fetch(url: str, dest: str, proxy, timeout: int = TIMEOUT):
    """curl 不可用时的兜底（纯标准库）。返回 (bytes, speed_Bps, content_type)。"""
    import time
    handlers = [urllib.request.ProxyHandler({"http": proxy, "https": proxy})] if proxy \
        else [urllib.request.ProxyHandler({})]      # {} = 显式不用代理
    opener = urllib.request.build_opener(*handlers)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    t0 = time.time()
    with opener.open(req, timeout=timeout) as r:
        ctype = (r.headers.get("Content-Type") or "")
        if "html" in ctype.lower():
            raise RuntimeError(f"返回 HTML 落地页（Content-Type: {ctype}），不是 PDF")
        total = int(r.headers.get("Content-Length") or 0)
        got = 0
        with open(dest + ".part", "wb") as f:
            while True:
                buf = r.read(CHUNK)
                if not buf:
                    break
                f.write(buf)
                got += len(buf)
    dt = max(time.time() - t0, 1e-6)
    if total and got != total:
        raise RuntimeError(f"字节数不符：拿到 {got} / 声明 {total}（传输被截断）")
    os.replace(dest + ".part", dest)
    return got, got / dt, ctype


def fetch(url: str, dest: str, proxy):
    if have_curl():
        return curl_fetch(url, dest, proxy) + ("curl",)
    return urllib_fetch(url, dest, proxy) + ("urllib",)


def api_get(url: str, proxy):
    """查版本：优先 curl（同一通道），失败退 urllib。返回 str 或 None。"""
    if have_curl():
        cmd = ["curl", "-sL", "--max-time", "30", "-A", UA]
        cmd += ["--proxy", proxy] if proxy else ["--noproxy", "*"]
        cmd.append(url)
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode == 0 and "<feed" in r.stdout:
            return r.stdout
    try:
        handlers = [urllib.request.ProxyHandler({"http": proxy, "https": proxy})] if proxy \
            else [urllib.request.ProxyHandler({})]
        opener = urllib.request.build_opener(*handlers)
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with opener.open(req, timeout=30) as r:
            return r.read().decode("utf-8", "replace")
    except Exception:
        return None


# ---------------------------------------------------------------- 版本 / 验收

def parse_input(arg: str):
    m = ID_RE.search(arg)
    if not m:
        return None
    return m.group(1), (int(m.group(2)) if m.group(2) else None)


def query_versions(aid: str, proxy):
    xml = api_get(API_URL.format(aid=aid), proxy)
    if not xml:
        print("  [warn] 查版本失败（API 不通），将直接取 /pdf/ 默认版")
        return None, None
    versions = re.findall(r"<id>http://arxiv\.org/abs/" + re.escape(aid) + r"v(\d+)</id>", xml)
    titles = re.findall(r"<title>([^<]{1,200})</title>", xml)
    title = titles[-1].strip() if titles else None
    return (max(int(v) for v in versions) if versions else None), title


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def verify(path: str):
    size = os.path.getsize(path)
    if size == 0:
        return False, "文件 0 字节"
    with open(path, "rb") as f:
        head = f.read(5)
        f.seek(max(0, size - 2048))
        tail = f.read()
    if head != b"%PDF-":
        return False, f"首字节不是 %PDF-（实际 {head!r}）"
    if b"%%EOF" not in tail:
        return False, "尾部 2KB 内没有 %%EOF（文件被截断）"
    info = {"bytes": size, "sha256": sha256_file(path), "pages": None}
    try:
        import pymupdf
    except ImportError:
        info["note"] = "未装 PyMuPDF，跳过页数核对"
        return True, info
    try:
        doc = pymupdf.open(path)
        info["pages"] = doc.page_count
        info["pdf_title"] = (doc.metadata or {}).get("title") or ""
        if doc.page_count == 0:
            return False, "PyMuPDF 打开后 0 页"
    except Exception as e:
        return False, f"PyMuPDF 打不开（{type(e).__name__}: {e}）"
    return True, info


# ---------------------------------------------------------------- 主流程

def do_list(aid: str, proxy):
    latest, title = query_versions(aid, proxy)
    if latest is None:
        print(f"FAIL: 查不到 {aid} 的版本信息")
        return 1
    print(f"arXiv {aid}")
    if title:
        print(f"  标题   : {title}")
    print(f"  最新版 : v{latest}")
    print(f"  下载   : python fetch_pdf.py {aid} out.pdf        # 默认最新 v{latest}")
    print(f"  指定版 : python fetch_pdf.py {aid} out.pdf --version v3")
    return 0


def write_sidecar(dest: str, info: dict, aid=None, version=None, url=None) -> str:
    """在 PDF 旁边落一份取源信息。unpack_pdf 会自动吸收进 meta.json，
    省掉"手工把四行抄进 meta"这一步——手抄就是抄错版本的来源。"""
    import json
    side = os.path.splitext(dest)[0] + ".meta.json"
    data = {
        "source_url": url,
        "pdf_sha256": info["sha256"],
        "page_count": info.get("pages"),
    }
    if aid:
        data["arxiv_id"] = aid
    if version:
        data["arxiv_version"] = f"v{version}"
    with open(side, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return side


def report_success(dest, size, speed, info, version=None, aid=None, url=None, chan_note=""):
    print("OK  验收通过")
    print(f"  bytes  : {info['bytes']:,}")
    print(f"  pages  : {info.get('pages')}")
    print(f"  speed  : {speed/1024:.0f} KB/s")
    print(f"  sha256 : {info['sha256']}")
    # 只在"没走本地代理"且速度明显偏低时提醒——正常走 7897 时不打扰
    if speed and speed < SLOW_BPS and "探测到本地代理" not in chan_note and "指定代理" not in chan_note:
        print(f"  [warn] 本次速度仅 {speed/1024:.0f} KB/s，且未走本地代理。"
              f"本机实测 curl+127.0.0.1:7897 可达 530-695 KB/s（快 4-13 倍），"
              f"可加 --proxy http://127.0.0.1:7897 重试")
    side = write_sidecar(dest, info, aid=aid, version=version, url=url)
    print(f"  取源信息已写入 {side}（unpack_pdf 会自动并进 meta.json，不用手抄）")
    if version and aid:
        print()
        print("meta.json 里会有这四行（版本写错 = 稿子页码全部作废）：")
        print(f'  "arxiv_id": "{aid}",')
        print(f'  "arxiv_version": "v{version}",')
        print(f'  "source_url": "{url}",')
        print(f'  "pdf_sha256": "{info["sha256"]}"')
        print()
        print("  注：sha256 只用于核对「unpack 进去的就是这份」，**不能当版本指纹**——"
              "arXiv 同一 vN 两次下载可能字节不同。")


def main() -> int:
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        return 1

    def take(flag, nargs=1):
        """从 args 里摘掉 flag 及其参数，返回值或 None。"""
        if flag not in args:
            return None
        i = args.index(flag)
        if i + nargs >= len(args):
            raise SystemExit(f"FAIL: {flag} 后面缺参数")
        vals = args[i + 1:i + 1 + nargs]
        del args[i:i + 1 + nargs]
        return vals if nargs > 1 else vals[0]

    force = "--force" in args
    args = [a for a in args if a != "--force"]
    no_proxy = "--no-proxy" in args
    args = [a for a in args if a != "--no-proxy"]
    try:
        explicit_proxy = take("--proxy")
        raw_ver = take("--version")
    except SystemExit as e:
        print(e)
        return 1
    version = None
    if raw_ver is not None:
        v = raw_ver.lower().lstrip("v")
        if not v.isdigit():
            print(f"FAIL: 版本号认不出：{raw_ver}")
            return 1
        version = int(v)

    proxy, chan_desc = pick_channel(explicit_proxy, no_proxy)
    print(f"通道: {chan_desc}  传输: {'curl' if have_curl() else 'urllib（curl 不可用）'}")

    if "--list" in args:
        try:
            target = take("--list")
        except SystemExit as e:
            print(e)
            return 1
        parsed = parse_input(target)
        if not parsed:
            print(f"FAIL: 认不出 arXiv ID：{target}")
            return 1
        return do_list(parsed[0], proxy)

    if len(args) != 2:
        print(__doc__)
        return 1
    target, dest = args

    # ---- 非 arXiv 直链 ----
    if target.startswith("http") and "arxiv.org" not in urllib.parse.urlparse(target).netloc:
        if os.path.exists(dest) and not force:
            print(f"FAIL: {dest} 已存在（要覆盖加 --force）；现有 sha256={sha256_file(dest)[:16]}")
            return 2
        os.makedirs(os.path.dirname(os.path.abspath(dest)), exist_ok=True)
        print(f"下载直链: {target}")
        try:
            size, speed, ctype, tool = fetch(target, dest, proxy)
        except Exception as e:
            print(f"FAIL: {e}")
            return 1
        ok, info = verify(dest)
        if not ok:
            os.replace(dest, dest + ".bad")
            print(f"FAIL: 验收不通过 —— {info}（文件已改名 {dest}.bad）")
            return 2
        report_success(dest, size, speed, info, chan_note=chan_desc)
        return 0

    # ---- arXiv ----
    parsed = parse_input(target)
    if not parsed:
        print(f"FAIL: 认不出 arXiv ID 或 URL：{target}")
        return 1
    aid, url_ver = parsed
    if version is None:
        version = url_ver
    latest, title = query_versions(aid, proxy)
    if version is None:
        version = latest
    if latest and version and version != latest:
        print(f"  [注意] 指定 v{version}，而 arXiv 最新是 v{latest}。"
              f"不同版本页码/附录编号会变，稿子页码必须与此版本对应。")

    tag = f"{aid}v{version}" if version else aid
    print(f"arXiv {aid}  →  {tag}")
    if title:
        print(f"  标题: {title}")

    if os.path.exists(dest) and not force:
        print(f"FAIL: {dest} 已存在（要覆盖加 --force）；现有 sha256={sha256_file(dest)[:16]}")
        return 2
    os.makedirs(os.path.dirname(os.path.abspath(dest)), exist_ok=True)

    last_err = None
    for tpl in PDF_HOSTS:
        url = tpl.format(tag=tag)
        try:
            size, speed, ctype, tool = fetch(url, dest, proxy)
        except Exception as e:
            last_err = f"{url} -> {e}"
            print(f"  [try] {url}  {e}")
            continue
        print(f"  [ok ] {url}  {size:,} 字节  {speed/1024:.0f} KB/s")

        ok, info = verify(dest)
        if not ok:
            os.replace(dest, dest + ".bad")
            print(f"FAIL: 验收不通过 —— {info}")
            print(f"      文件已改名 {dest}.bad，用阅读器打开确认后再决定是否重下")
            return 2
        report_success(dest, size, speed, info, version=version, aid=aid, url=url, chan_note=chan_desc)
        return 0

    print(f"FAIL: 所有镜像都失败，最后一次错误：{last_err}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
