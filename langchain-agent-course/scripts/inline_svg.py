#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 md 里 ![](assets/x.svg) 形式的本地图片引用内联成 base64 data URI。

为什么必须内联（2026-11-03 实测，勿删）：
    WorkBuddy markdown 预览 guest 页的 CSP 是
        img-src 'self' data: blob: https:
    本地相对路径既不是 'self'（guest 的根目录是应用自己的 renderer 目录），
    也不在 data:/blob:/https: 白名单，所以 <img> 会渲染成空白。
    raw HTML <img> 更是会被整行丢弃。唯一双通（预览面板 + 任意编辑器）的形式
    是 data: URI。

用法（位置参数，无选项，fresh-env 可跑，只用标准库）:
    python inline_svg.py <md文件或目录>

传目录时递归处理其下所有 *.md。已经内联过的图片行会被跳过（幂等）。
assets 下的 SVG 源文件保持不动，便于以后改图再跑一次。
"""
import base64
import re
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

LOCAL_IMG = re.compile(r"!\[([^\]]*)\]\((assets/[A-Za-z0-9_.\-]+\.svg)\)")


def inline_one(md_path):
    text = md_path.read_text(encoding="utf-8")
    done = []

    def repl(m):
        alt, rel = m.group(1), m.group(2)
        svg = (md_path.parent / rel).resolve()
        if not svg.exists():
            print(f"  [跳过] 文件不存在: {svg}")
            return m.group(0)
        raw = svg.read_bytes()
        b64 = base64.b64encode(raw).decode("ascii")
        done.append((rel, len(raw), len(b64)))
        return f"![{alt}](data:image/svg+xml;base64,{b64})"

    new = LOCAL_IMG.sub(repl, text)
    if new != text:
        md_path.write_text(new, encoding="utf-8")
    return done


def main():
    if len(sys.argv) != 2:
        print("用法: python inline_svg.py <md文件或目录>")
        return 2
    target = Path(sys.argv[1])
    files = [target] if target.is_file() else sorted(target.rglob("*.md"))
    total = 0
    for f in files:
        done = inline_one(f)
        for rel, src_len, b64_len in done:
            print(f"[内联] {f.name} <- {rel}  {src_len}B -> {b64_len} 字符")
            total += 1
    print(f"完成：{len(files)} 个 md，新内联 {total} 张")
    return 0


if __name__ == "__main__":
    sys.exit(main())
