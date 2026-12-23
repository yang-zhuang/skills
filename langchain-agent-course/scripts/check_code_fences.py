#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""审计 Markdown 代码块：围栏配对、代码块内空行、块内疑似带文字的闭合行。

背景（课程踩坑记录）：
- 代码块内空行会导致部分 md 编辑器围栏配对错乱，把后续内容吞进巨型代码块；
- 闭合围栏带缩进/文字时会开新块而不闭合旧块。

用法（位置参数，无选项，fresh-env 可跑）:
    python check_code_fences.py <md文件或目录>

传目录时递归扫描所有 *.md。发现问题输出清单，退出码 1；全部通过退出码 0。
"""
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

FENCE_CHARS = ("`", "~")


def scan_file(path):
    problems = []
    lines = path.read_text(encoding="utf-8").splitlines()
    in_fence = False
    fence_char = ""
    fence_len = 0
    fence_start = 0
    for i, line in enumerate(lines, 1):
        stripped = line.strip()
        if not in_fence:
            if stripped.startswith("```") or stripped.startswith("~~~"):
                in_fence = True
                fence_char = stripped[0]
                fence_len = len(stripped) - len(stripped.lstrip(fence_char))
                fence_start = i
        else:
            if stripped.startswith(fence_char * 3):
                if set(stripped) <= {fence_char}:
                    # 纯围栏字符行：长度 >= 开栏长度才是闭合
                    if len(stripped) >= fence_len:
                        in_fence = False
                else:
                    problems.append(
                        f"{path}:{i} 代码块（起于第 {fence_start} 行）内出现疑似闭合围栏但带了文字: "
                        f"{stripped[:40]!r} —— 可能上一个围栏未闭合"
                    )
            elif stripped == "":
                problems.append(
                    f"{path}:{i} 代码块内空行（围栏起于第 {fence_start} 行）"
                )
    if in_fence:
        problems.append(f"{path}: 文件结尾存在未闭合围栏（起于第 {fence_start} 行）")
    return problems


def main():
    if len(sys.argv) != 2:
        print("用法: python check_code_fences.py <md文件或目录>")
        return 2
    target = Path(sys.argv[1])
    if target.is_file():
        files = [target]
    elif target.is_dir():
        files = sorted(target.rglob("*.md"))
    else:
        print(f"路径不存在: {target}")
        return 2
    problems = []
    for f in files:
        problems.extend(scan_file(f))
    if problems:
        print(f"发现 {len(problems)} 个问题:")
        for p in problems:
            print(" -", p)
        return 1
    print(f"通过: {len(files)} 个 md 文件，围栏配对正确，无块内空行")
    return 0


if __name__ == "__main__":
    sys.exit(main())
