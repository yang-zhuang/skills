"""扫码登录。走官方 passport 接口，拿到 SESSDATA 等凭据后落盘。

风险提示：SESSDATA 等价于你的登录状态，文件默认权限 600，不要提交到 git，
建议用小号扫码。
"""

import json
import os
import time
import urllib.parse
from pathlib import Path

from .client import BiliClient

QR_GENERATE = "https://passport.bilibili.com/x/passport-login/web/qrcode/generate"
QR_POLL = "https://passport.bilibili.com/x/passport-login/web/qrcode/poll"

# poll 返回码
POLL_OK = 0
POLL_WAITING = 86101
POLL_SCANNED = 86090
POLL_EXPIRED = 86038


def _render_qr(url: str, image_path: Path) -> bool:
    """生成二维码图片并尝试用系统看图程序打开。返回是否成功。"""
    try:
        import qrcode
    except ImportError:
        return False
    image_path.parent.mkdir(parents=True, exist_ok=True)
    img = qrcode.make(url)
    img.save(image_path)
    try:
        os.startfile(str(image_path))  # Windows
    except (AttributeError, OSError):
        pass
    return True


def _cookies_from_callback(callback_url: str) -> dict:
    """扫码成功后，data.url 里带着 SESSDATA、bili_jct、DedeUserID 等。"""
    query = urllib.parse.urlparse(callback_url).query
    parsed = urllib.parse.parse_qs(query)
    keys = ("SESSDATA", "bili_jct", "DedeUserID", "DedeUserID__ckMd5", "sid")
    return {k: parsed[k][0] for k in keys if k in parsed}


def qrcode_login(client: BiliClient, timeout=180, on_tick=None) -> dict:
    gen = client.session.get(QR_GENERATE, timeout=20).json()
    if gen.get("code") != 0:
        raise RuntimeError(f"二维码生成失败: {gen.get('message')}")

    data = gen["data"]
    qr_url = data["url"]
    qr_key = data["qrcode_key"]

    image_path = Path(__file__).resolve().parent.parent / "data" / "login_qr.png"
    rendered = _render_qr(qr_url, image_path)

    deadline = time.time() + timeout
    last_state = None
    while time.time() < deadline:
        poll = client.session.get(QR_POLL, params={"qrcode_key": qr_key}, timeout=20).json()
        body = poll.get("data") or {}
        code = body.get("code")

        if code == POLL_OK:
            cookies = _cookies_from_callback(body.get("url", ""))
            if not cookies.get("SESSDATA"):
                raise RuntimeError("扫码成功但未拿到 SESSDATA")
            for name, value in cookies.items():
                client.session.cookies.set(name, value, domain=".bilibili.com")
            client.save_cookie()
            return {"ok": True, "cookies": list(cookies.keys()), "image": str(image_path)}

        if code == POLL_EXPIRED:
            raise RuntimeError("二维码已过期，请重新执行 bili login")

        state = "waiting" if code == POLL_WAITING else "scanned"
        if on_tick and state != last_state:
            on_tick(state, qr_url, rendered, image_path)
            last_state = state
        elif not on_tick and state != last_state:
            # 没有回调时直接打印一次
            if state == "waiting":
                print(f"请用 B 站 App 扫码: {qr_url}")
                if rendered:
                    print(f"二维码图片: {image_path}")
            else:
                print("已扫码，等待手机端确认...")
            last_state = state

        time.sleep(2)

    raise RuntimeError("等待扫码超时")
