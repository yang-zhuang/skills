#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""审计课程图片质量（三组检查）：

1. md 内图片引用规范：必须用 Markdown 原生 ![描述](assets/x.svg)，
   禁 raw HTML <img>（2026-11-03 实测：过滤型渲染器整行吞掉，页面上
   一张图都没有）；引用行必须顶格、前后空行、alt 非空、路径纯 ASCII、
   文件存在。
2. md 内 ASCII 图检测：出现制表符（box-drawing）字符即疑似 ASCII 关系图，
   应改为 SVG。
3. svg 内容质量：必须含 <text> 文本；检测占位文案；检测疑似灰色占位条
   （灰色 fill 且尺寸像"条/块"），命中后需人工复核。

用法（位置参数，无选项，fresh-env 可跑）:
    python check_svg_quality.py <md或svg文件或目录>

传目录时递归扫描所有 *.md 和 *.svg。发现问题输出清单，退出码 1；通过退出码 0。
"""
import base64
import re
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

GRAY_FILLS = {
    "#ccc", "#cccccc", "#c0c0c0", "#d3d3d3", "#ddd", "#dddddd", "#d9d9d9",
    "#e0e0e0", "#eee", "#eeeeee", "silver", "gray", "grey", "lightgray", "lightgrey",
}
# 中文占位词用子串匹配；拉丁词用词边界（\btodo\b 不误伤 todos/TodoListMiddleware，
# 2026-10-11 课时10 审计发现子串匹配把合法的 todos 字段名误报为占位文案，据此修正）
PLACEHOLDER_SUBSTRINGS = ("占位", "示例文本")
PLACEHOLDER_WORDS = re.compile(
    r"\b(placeholder|lorem|todo|xxx)\b", re.IGNORECASE
)
ASCII_BOX = re.compile(r"[├└┌┐┬┴┼─│║╔╗╚╝═]")
IMG_TAG = re.compile(r"<img\s", re.IGNORECASE)
MD_IMG = re.compile(r"^\s*!\[([^\]]*)\]\(([^)]+)\)\s*$")
DATA_SVG = re.compile(r"^data:image/svg\+xml;base64,([A-Za-z0-9+/=]+)$")


def check_md(path, problems):
    lines = path.read_text(encoding="utf-8").splitlines()
    for i, line in enumerate(lines):
        n = i + 1
        if ASCII_BOX.search(line):
            problems.append(f"{path}:{n} 疑似 ASCII 图（含制表符字符），关系图应改为 SVG")
        if IMG_TAG.search(line):
            problems.append(
                f"{path}:{n} 使用 raw HTML <img>（预览渲染器过滤 raw HTML，整行被吞），"
                f"改用 ![描述](data:image/svg+xml;base64,...)")
            continue
        m = MD_IMG.match(line)
        if not m:
            continue
        alt, src = m.group(1), m.group(2)
        if not alt.strip():
            problems.append(f"{path}:{n} ![]() 的 alt 描述为空，补一句图在讲什么")
        if line != line.lstrip():
            problems.append(f"{path}:{n} 图片行未顶格（行首有缩进），放列表/引用块内不渲染")
        else:
            if i > 0 and lines[i - 1].strip() != "":
                problems.append(f"{path}:{n} 图片行上一行不是空行")
            if i + 1 < len(lines) and lines[i + 1].strip() != "":
                problems.append(f"{path}:{n} 图片行下一行不是空行")
        dm = DATA_SVG.match(src)
        if dm:
            try:
                raw = base64.b64decode(dm.group(1))
            except Exception as e:
                problems.append(f"{path}:{n} 内联 data URI base64 解码失败: {e}")
                continue
            if b"<svg" not in raw[:400]:
                problems.append(f"{path}:{n} 内联 data URI 解码后不像 SVG（前 400 字节无 <svg）")
            elif b"<text" not in raw:
                problems.append(f"{path}:{n} 内联 SVG 无任何 <text>，疑似占位图")
        elif src.startswith("data:"):
            problems.append(f"{path}:{n} 内联图片只支持 data:image/svg+xml;base64 形式: {src[:40]}")
        elif (not src.isascii()) or " " in src:
            problems.append(f"{path}:{n} 图片路径非纯 ASCII 或含空格: {src}")
        else:
            problems.append(
                f"{path}:{n} 引用本地相对路径 {src}——预览渲染器的 CSP 是 "
                f"img-src 'self' data: blob: https:，本地路径加载不到，图会显示为空白；"
                f"须把该 SVG 转成 data:image/svg+xml;base64 内联")


def check_svg(path, problems):
    text = path.read_text(encoding="utf-8", errors="replace")
    if "<text" not in text:
        problems.append(f"{path} 整张图没有任何 <text> 文本，疑似占位图")
    low = text.lower()
    for w in PLACEHOLDER_SUBSTRINGS:
        if w in low:
            problems.append(f"{path} 含占位文案 {w!r}，需人工复核")
    for m in PLACEHOLDER_WORDS.finditer(text):
        problems.append(f"{path} 含占位文案 {m.group(0)!r}，需人工复核")
    for tag in re.findall(r"<(?:rect|ellipse|circle)\b[^>]*>", text):
        fill_m = re.search(r"fill=[\"']([^\"']+)[\"']", tag)
        if not fill_m:
            continue
        fill = fill_m.group(1).strip().lower()
        if fill not in GRAY_FILLS:
            continue
        wm = re.search(r"\bwidth=[\"']([\d.]+)", tag)
        hm = re.search(r"\bheight=[\"']([\d.]+)", tag)
        rm = re.search(r"\br=[\"']([\d.]+)", tag)
        rxm = re.search(r"\brx=[\"']([\d.]+)", tag)
        looks_like_bar = False
        if wm and hm and float(wm.group(1)) >= 40 and float(hm.group(1)) >= 8:
            looks_like_bar = True
        if rm and float(rm.group(1)) >= 20:
            looks_like_bar = True
        if rxm and not wm and float(rxm.group(1)) >= 20:
            looks_like_bar = True
        if looks_like_bar:
            problems.append(f"{path} 疑似灰色占位条(fill={fill})，需人工复核: {tag[:90]}")


def main():
    if len(sys.argv) != 2:
        print("用法: python check_svg_quality.py <md或svg文件或目录>")
        return 2
    target = Path(sys.argv[1])
    if target.is_file():
        files = [target]
    elif target.is_dir():
        files = sorted(target.rglob("*.md")) + sorted(target.rglob("*.svg"))
    else:
        print(f"路径不存在: {target}")
        return 2
    problems = []
    for f in files:
        if f.suffix.lower() == ".md":
            check_md(f, problems)
        elif f.suffix.lower() == ".svg":
            check_svg(f, problems)
    if problems:
        print(f"发现 {len(problems)} 个问题:")
        for p in problems:
            print(" -", p)
        return 1
    print(f"通过: {len(files)} 个文件，图片嵌入规范、无 ASCII 图、无占位内容")
    return 0


if __name__ == "__main__":
    sys.exit(main())
