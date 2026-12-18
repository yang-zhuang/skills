"""通过 CDP 从真实浏览器导出登录态。

关键点：必须整套导出 SESSDATA + bili_jct + DedeUserID + buvid3 + buvid4。
只导 SESSDATA 会导致 cookie 与指纹不同源，比完全不登录更容易被风控识别。
"""

import time

import requests

from .client import BiliClient

CDP_PORT = 9334
CDP_URL = f"http://127.0.0.1:{CDP_PORT}"
HOME = "https://www.bilibili.com"


def cdp_ready(port: int = CDP_PORT) -> bool:
    try:
        return requests.get(f"http://127.0.0.1:{port}/json/version", timeout=2).ok
    except requests.RequestException:
        return False


def _collect_bili_cookies(context) -> dict:
    wanted = {"SESSDATA", "bili_jct", "DedeUserID", "DedeUserID__ckMd5",
              "sid", "buvid3", "buvid4", "b_nut", "buvid_fp"}
    result = {}
    for cookie in context.cookies():
        domain = cookie.get("domain") or ""
        if "bilibili" not in domain:
            continue
        if cookie.get("name") in wanted:
            result[cookie["name"]] = cookie["value"]
    return result


def _page_login_state(page) -> dict:
    return page.evaluate("""async () => {
        const r = await fetch('https://api.bilibili.com/x/web-interface/nav',
                              {credentials: 'include'});
        const j = await r.json();
        return {code: j.code, isLogin: j.data?.isLogin,
                uname: j.data?.uname, mid: j.data?.mid,
                vip: j.data?.vipStatus === 1};
    }""")


def export_login(client: BiliClient = None, wait_login: bool = True,
                 timeout: int = 120) -> dict:
    """连上已开的 Chrome，确认已登录后把 cookie 写入 client。"""
    if not cdp_ready():
        raise RuntimeError(
            f"CDP 端口 {CDP_PORT} 没开。先运行: python launch_chrome.py"
        )

    from playwright.sync_api import sync_playwright

    client = client or BiliClient()
    playwright = sync_playwright().start()
    try:
        browser = playwright.chromium.connect_over_cdp(CDP_URL)
        if not browser.contexts:
            raise RuntimeError("连上了浏览器但没有可用上下文")
        context = browser.contexts[0]

        pages = [p for p in context.pages if "bilibili.com" in (p.url or "")]
        if pages:
            page = pages[0]
        else:
            page = context.new_page()
            page.goto(HOME, wait_until="domcontentloaded")

        state = _page_login_state(page)
        if not state.get("isLogin"):
            if not wait_login:
                raise RuntimeError("浏览器里还没登录 B 站")
            print(f"请在已打开的 Chrome 窗口里登录 B 站（最多等 {timeout} 秒）...")
            deadline = time.time() + timeout
            while time.time() < deadline:
                time.sleep(3)
                state = _page_login_state(page)
                if state.get("isLogin"):
                    break
            else:
                raise RuntimeError("等待登录超时")

        cookies = _collect_bili_cookies(context)
        if "SESSDATA" not in cookies:
            raise RuntimeError("页面显示已登录，但没导到 SESSDATA")

        for name, value in cookies.items():
            client.session.cookies.set(name, value, domain=".bilibili.com")
        client.save_cookie()

        return {
            "ok": True,
            "uname": state.get("uname"),
            "mid": state.get("mid"),
            "vip": state.get("vip"),
            "cookies": sorted(cookies.keys()),
            "has_buvid": "buvid3" in cookies,
        }
    finally:
        try:
            browser.close()
        except Exception:
            pass
        playwright.stop()
