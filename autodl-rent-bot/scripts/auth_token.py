# -*- coding: utf-8 -*-
"""从本机真实 Chrome profile 提取 AutoDL 登录 token（JWT）。

背景（2026-12-06 实测）：Chrome 正在运行时会锁住 leveldb 活跃日志与 Cookies 数据库，
robocopy 复制出的 profile 副本经常拿不到最新登录态 —— 副本 Cookies 只有 20KB
（源 86KB），副本 leveldb 里没有任何 JWT，用副本启动浏览器就跳登录页。
但源 profile 的 leveldb 里 JWT 是明文存储的，可以直接读出并注入到新浏览器会话，
无需让用户关闭 Chrome。

用法：
    from auth_token import extract_autodl_token, token_init_script
    token = extract_autodl_token()          # 从 config.USER_DATA_DIR 读
    if token:
        ctx.add_init_script(token_init_script(token))
"""
import os
import re
import sys
import time
import json
import glob
import base64

sys.stdout.reconfigure(encoding="utf-8")

import config

DEFAULT_ORIGIN = "www.autodl.com"
DEFAULT_KEY = "token"


def _jwt_exp(jwt: str):
    """返回 JWT 的 exp 时间戳；无 exp / 解析失败返回 None。"""
    try:
        parts = jwt.split(".")
        if len(parts) < 2:
            return None
        payload = parts[1]
        payload += "=" * (-len(payload) % 4)
        data = json.loads(base64.urlsafe_b64decode(payload))
        return data.get("exp")
    except Exception:
        return None


def extract_autodl_token(profile_dir=None, origin=DEFAULT_ORIGIN, key=DEFAULT_KEY):
    """从 Chrome profile 的 Local Storage leveldb 提取**未过期**的登录 JWT。

    leveldb 里同一个 key 可能写过多次（旧 token 残留），因此遍历所有文件、所有匹配，
    只在 exp > 当前时间的 token 里取 exp 最大的那个（最新有效）。
    找不到返回 None —— 调用方据此决定是告警让用户重新登录，还是继续。
    """
    base = profile_dir or config.USER_DATA_DIR
    leveldb = os.path.join(base, "Default", "Local Storage", "leveldb")
    if not os.path.isdir(leveldb):
        return None

    # 前缀锚定域名的 localStorage key，避免误抓同文件里其它站点（如 langchain）的 JWT
    prefix = ("_https://" + origin).encode("utf-8") + b"\x00\x01" + key.encode("utf-8")
    pattern = re.compile(
        re.escape(prefix) + rb".{0,512}?"
        + rb"(eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+)",
        re.S,
    )

    best = None
    best_exp = 0.0
    now = time.time()
    # 按修改时间倒序：活跃 .log 在最前，历史 .ldb 在后
    files = sorted(
        glob.glob(os.path.join(leveldb, "*")),
        key=lambda p: os.path.getmtime(p),
        reverse=True,
    )
    for path in files:
        try:
            data = open(path, "rb").read()
        except OSError:
            continue  # Chrome 正在写的文件可能暂时读不到
        for match in pattern.finditer(data):
            jwt = match.group(1).decode("ascii", "ignore")
            exp = _jwt_exp(jwt)
            if exp and exp > now and exp > best_exp:
                best, best_exp = jwt, exp
    return best


def token_init_script(token, origin_suffix="autodl.com", key=DEFAULT_KEY):
    """生成注入 localStorage 的 init script。

    无条件覆盖副本里可能存在的旧 token —— 只写有效的新 token 才能恢复登录态。
    限定域名后缀，避免把 token 写到无关站点。
    """
    return (
        "try{if(location.hostname.endsWith(" + json.dumps(origin_suffix) + ")){"
        + "localStorage.setItem(" + json.dumps(key) + "," + json.dumps(token) + ");"
        "}}catch(e){}"
    )


if __name__ == "__main__":
    tok = extract_autodl_token()
    if not tok:
        print("未找到有效 token —— 请在真实 Chrome 中重新登录 AutoDL")
        sys.exit(1)
    exp = _jwt_exp(tok)
    import datetime
    print(
        f"token 长度={len(tok)} exp={datetime.datetime.fromtimestamp(exp):%Y-%m-%d %H:%M:%S}"
        if exp else f"token 长度={len(tok)}（无 exp）"
    )
