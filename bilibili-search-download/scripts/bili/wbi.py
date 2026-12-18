"""B 站 WBI 签名。

算法：把 img_key 与 sub_key 拼接，按固定表重排取前 32 位得到 mixin_key，
再把请求参数按 key 排序拼成 query，md5(query + mixin_key) 即 w_rid。

这两个 key 从 /x/web-interface/nav 拿，未登录也能拿到，所以搜索类接口
不需要登录就能签名通过。
"""

import hashlib
import time
import urllib.parse

# B 站前端写死的重排表，改动会导致签名全错
MIXIN_KEY_ENC_TAB = [
    46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35, 27, 43, 5, 49,
    33, 9, 42, 19, 29, 28, 14, 39, 12, 38, 41, 13, 37, 48, 7, 16, 24, 55, 40,
    61, 26, 17, 0, 1, 60, 51, 30, 4, 22, 25, 54, 21, 56, 59, 6, 63, 57, 62, 11,
    36, 20, 34, 44, 52,
]

# 这些字符会被 B 站过滤掉，签名前必须剔除
_STRIP_CHARS = "!'()*"


def mixin_key_from(raw: str) -> str:
    return "".join(raw[i] for i in MIXIN_KEY_ENC_TAB)[:32]


def _clean(value) -> str:
    if isinstance(value, bool):
        value = "true" if value else "false"
    return "".join(c for c in str(value) if c not in _STRIP_CHARS)


class WbiSigner:
    """缓存 mixin_key（默认每小时刷新一次，B 站 key 会滚动）。"""

    def __init__(self, client, ttl: int = 3600):
        self._client = client
        self._ttl = ttl
        self._mixin = ""
        self._expire_at = 0.0

    def _refresh(self) -> None:
        # 注意：未登录时 nav 返回 code=-101，但 data 里照样有 wbi_img，
        # 所以这里必须用不校验 code 的原始请求
        payload = self._client.get_raw("/x/web-interface/nav")
        img = payload["data"]["wbi_img"]
        img_key = img["img_url"].rsplit("/", 1)[-1].split(".")[0]
        sub_key = img["sub_url"].rsplit("/", 1)[-1].split(".")[0]
        self._mixin = mixin_key_from(img_key + sub_key)
        self._expire_at = time.time() + self._ttl

    def sign(self, params: dict) -> dict:
        if not self._mixin or time.time() > self._expire_at:
            self._refresh()
        signed = dict(params)
        signed["wts"] = int(time.time())
        clean = {k: _clean(v) for k, v in signed.items()}
        query = urllib.parse.urlencode(sorted(clean.items()))
        clean["w_rid"] = hashlib.md5((query + self._mixin).encode()).hexdigest()
        return clean
