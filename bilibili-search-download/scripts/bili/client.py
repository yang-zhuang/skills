"""统一的 HTTP 客户端：请求头、buvid 指纹、限速、风控重试、Cookie 持久化。"""

import json
import time
from pathlib import Path

import requests

from .wbi import WbiSigner

API_HOST = "https://api.bilibili.com"

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

# 这些返回码代表被风控拦下，不是真的业务错误
RISK_CODES = {-412, -799, -352, -401}

DEFAULT_COOKIE = Path(__file__).resolve().parent.parent / "data" / "cookie.json"

# 全局节流时间戳文件：跨进程生效。每条命令各自守规矩没用，
# 2026-12-03 实测：单进程内 1.2s/请求守了，命令之间背靠背，搜索照样被打进风控
GLOBAL_THROTTLE = Path(__file__).resolve().parent.parent / "data" / "last_request"

# 搜索接口的阈值明显低于其他接口：同一晚 view 打了 25 次没事，
# search 打了约 10 次就被拦。所以搜索单独拉长间隔
SEARCH_INTERVAL = 5.0

# 请求日志：出风控时能复盘发了多少次、哪个接口，不靠估
REQUEST_LOG = Path(__file__).resolve().parent.parent / "data" / "requests.log"


class BiliError(Exception):
    def __init__(self, code, message, url=""):
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.message = message
        self.url = url


class BiliClient:
    def __init__(self, cookie_path=DEFAULT_COOKIE, min_interval=1.2, timeout=20, retries=3):
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": UA,
            "Referer": "https://www.bilibili.com/",
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "zh-CN,zh;q=0.9",
        })
        self.cookie_path = Path(cookie_path)
        self.min_interval = min_interval
        self.timeout = timeout
        self.retries = retries
        self.signer = WbiSigner(self)
        self._buvid_ready = False
        self.load_cookie()

    # ---------- Cookie ----------

    def load_cookie(self) -> bool:
        if not self.cookie_path.exists():
            return False
        try:
            data = json.loads(self.cookie_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return False
        for key, value in data.items():
            self.session.cookies.set(key, value, domain=".bilibili.com")
        return bool(data.get("SESSDATA"))

    def save_cookie(self) -> None:
        data = {c.name: c.value for c in self.session.cookies if "bilibili" in (c.domain or "")}
        self.cookie_path.parent.mkdir(parents=True, exist_ok=True)
        self.cookie_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        try:
            self.cookie_path.chmod(0o600)
        except OSError:
            pass

    @property
    def logged_in(self) -> bool:
        return any(c.name == "SESSDATA" and c.value for c in self.session.cookies)

    # ---------- 指纹 ----------

    def ensure_buvid(self) -> None:
        """没登录也要 buvid3/buvid4，否则搜索接口直接 412。"""
        if self._buvid_ready:
            return
        if any(c.name == "buvid3" for c in self.session.cookies):
            self._buvid_ready = True
            return
        payload = self._raw_get(f"{API_HOST}/x/frontend/finger/spi", {}).json()
        data = payload.get("data") or {}
        if data.get("b_3"):
            self.session.cookies.set("buvid3", data["b_3"], domain=".bilibili.com")
            self.session.cookies.set("buvid4", data["b_4"], domain=".bilibili.com")
            self._buvid_ready = True

    # ---------- 请求 ----------

    def _throttle(self, path: str = "") -> None:
        """跨进程全局节流。上次请求时间写在 data/last_request，所有进程共同遵守。"""
        interval = self.min_interval
        # 搜索接口（web-interface/search、space/arc/search）阈值最低，单独拉长
        if "/search" in path:
            interval = max(interval, SEARCH_INTERVAL)
        try:
            last = GLOBAL_THROTTLE.read_text().strip()
            last_ts = float(last) if last else 0.0
        except (OSError, ValueError):
            last_ts = 0.0
        now = time.time()
        wait = interval - (now - last_ts)
        if wait > 0:
            time.sleep(wait)
        try:
            GLOBAL_THROTTLE.parent.mkdir(parents=True, exist_ok=True)
            GLOBAL_THROTTLE.write_text(str(time.time()))
        except OSError:
            pass

    def _log(self, path: str, code, elapsed_ms: float, note: str = "") -> None:
        """请求日志：时间 接口 返回码 耗时 备注，追加写。"""
        line = (f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {path}  code={code}"
                f"  {elapsed_ms:.0f}ms" + (f"  {note}" if note else "") + "\n")
        try:
            REQUEST_LOG.parent.mkdir(parents=True, exist_ok=True)
            with open(REQUEST_LOG, "a", encoding="utf-8") as f:
                f.write(line)
        except OSError:
            pass

    def _raw_get(self, url, params, referer=None):
        headers = {"Referer": referer} if referer else {}
        return self.session.get(url, params=params, headers=headers, timeout=self.timeout)

    def get_json(self, path: str, params=None, wbi=False, referer=None) -> dict:
        """返回完整 payload；code != 0 抛 BiliError。"""
        payload = self.call(path, params=params, wbi=wbi, referer=referer)
        return payload

    def get_raw(self, path: str, params=None, referer=None) -> dict:
        """不校验 code，用于 nav 这类未登录也返回数据的接口。"""
        self.ensure_buvid()
        self._throttle(path)
        url = path if path.startswith("http") else API_HOST + path
        t0 = time.time()
        resp = self._raw_get(url, params or {}, referer=referer)
        self._log(path, resp.status_code, (time.time() - t0) * 1000)
        if resp.status_code in (412, 429):
            raise BiliError(resp.status_code, "被风控拦截(412/429)", url)
        try:
            return resp.json()
        except ValueError:
            raise BiliError(resp.status_code, f"非 JSON 响应: {resp.text[:120]}", url)

    def call(self, path: str, params=None, wbi=False, referer=None) -> dict:
        self.ensure_buvid()
        params = dict(params or {})
        url = path if path.startswith("http") else API_HOST + path
        last_error = None

        for attempt in range(self.retries):
            self._throttle(path)
            query = self.signer.sign(params) if wbi else params
            t0 = time.time()
            resp = self._raw_get(url, query, referer=referer)
            elapsed = (time.time() - t0) * 1000
            if resp.status_code in (412, 429):
                self._log(path, resp.status_code, elapsed, f"attempt={attempt + 1} 被风控")
                last_error = BiliError(resp.status_code, "被风控拦截(412/429)", url)
                time.sleep(3 * (attempt + 1))
                continue
            try:
                payload = resp.json()
            except ValueError:
                self._log(path, resp.status_code, elapsed, "非 JSON 响应")
                raise BiliError(resp.status_code, f"非 JSON 响应: {resp.text[:120]}", url)

            code = payload.get("code", 0)
            note = f"attempt={attempt + 1}" if attempt else ""
            # 风控的隐蔽形态：code=0 但 data 里只有 v_voucher，结果为空。
            # 不标注的话，日志里这条看起来和成功请求一模一样
            if code == 0 and isinstance(payload.get("data"), dict) \
                    and payload["data"].get("v_voucher"):
                note = (note + " " if note else "") + "[v_voucher 风控空结果]"
            self._log(path, code, elapsed, note)
            if code == 0:
                return payload

            last_error = BiliError(code, payload.get("message", ""), url)
            if code in RISK_CODES and attempt < self.retries - 1:
                if code == -352:
                    # 校验失败，重新取一次指纹和签名 key
                    self._buvid_ready = False
                    self.signer._mixin = ""
                    self.ensure_buvid()
                time.sleep(2 * (attempt + 1))
                continue
            raise last_error

        raise last_error
