#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""审计 Markdown 正文段落长度：渲染后挤成 4 行以上的长段落（反例样式）扫出。

背景（2026-10-11 用户反馈）：答疑/正文里出现 200+ 字的单段文字，渲染后
挤成密密麻麻一整块，阅读体验差。规则：一个自然段渲染后不超过约 3 行；
超限的长解释必须拆成短段落或列表（一句话结论在前，展开在后）。

判定：一个非空行 = 一个自然段（md 源文件里段落不换行）。
仅统计"正文段落"：跳过代码块内、标题、表格行、引用块、列表项、img 行。
阈值 150 字符（约渲染 3~4 行），超过即标记。

附加检查（2026-12-23 用户反馈"这些内容怎么没有换行？"）：引用块里相邻两行都以
`> **` 开头时，中间必须有 `>` 空行，否则 markdown 会把多条合并成一个 <p> 段落。

用法（位置参数，无选项，fresh-env 可跑）:
    python check_prose_length.py <md文件或目录>

发现问题输出清单（文件:行号 字数），退出码 1；通过退出码 0。
"""
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

THRESHOLD = 150
CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮"


def scan_file(path):
    problems = []
    lines = path.read_text(encoding="utf-8").splitlines()
    in_fence = False
    fence_char = ""
    prev_bold_quote_line = -1
    for i, line in enumerate(lines, 1):
        stripped = line.strip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            if not in_fence:
                in_fence = True
                fence_char = stripped[0]
            elif stripped[0] == fence_char and set(stripped) <= {fence_char}:
                in_fence = False
            continue
        if in_fence:
            continue
        # 引用块内相邻加粗条目必须空 `>` 分隔，否则渲染成 HTML 会合并成一段
        is_bold_quote = stripped.startswith("> **")
        if is_bold_quote and prev_bold_quote_line == i - 1:
            problems.append(f"{path}:{i} 引用块相邻加粗条目间缺 `>` 空行，渲染 HTML 会合并成一段")
        prev_bold_quote_line = i if is_bold_quote else 0
        # 跳过结构性内容：标题/表格/引用/列表/图片/空行
        if (not stripped
                or stripped.startswith(("#", "|", ">", "![", "<img", "- ", "* ", "+ "))
                or (len(stripped) >= 2 and stripped[0].isdigit() and stripped[1] in ".）)")
                or stripped.startswith("<")):
            continue
        if len(stripped) > THRESHOLD:
            problems.append(f"{path}:{i} 段落 {len(stripped)} 字（阈值 {THRESHOLD}），渲染后超过约 3 行，需拆分")
            continue
        # 序号枚举挤一行：正文段落里出现 ≥2 个圈号（①②③…）且不是极短引用句
        # （2026-10-11 用户反馈：有明显序号却挤压在一行，应拆条目）
        marks = sum(1 for c in CIRCLED if c in stripped)
        if marks >= 2 and len(stripped) > 60:
            problems.append(f"{path}:{i} 段落内含 {marks} 个圈号序号挤在一行，应拆成条目")
    return problems


def main():
    if len(sys.argv) != 2:
        print("用法: python check_prose_length.py <md文件或目录>")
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
        print(f"发现 {len(problems)} 个长段落:")
        for p in problems:
            print(" -", p)
        return 1
    print(f"通过: {len(files)} 个 md 文件，无超长段落")
    return 0


if __name__ == "__main__":
    sys.exit(main())
