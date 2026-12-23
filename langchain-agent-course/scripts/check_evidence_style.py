#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""审计讲义里的"测试日志腔"：正文不得贴 [PASS]/[FAIL] 逐条自证行。

背景（2026-11-03 用户第三次指出，前两次只改了当篇、没固化）：
用户的原话是"怎么还有这种解释的东西存在？？？我前面说了很多次去掉！！！！
我要直观，直观难道一定 SVG????"。被点名的是一段 "实测（逐字引自 xxx.log）"
后面跟着 [PASS] 行清单——它是对脚本说的，不是对人说的，读者要自己把
"PASS + 破折号 + 源码行号"翻译成结论。

规则：
1. 正文（含 ```text 块）不得出现以 [PASS]/[FAIL]/[OK]/[SKIP] 开头的行；
2. 不得出现 "=== 结果: N/M PASS ===" 这类跑分横幅；
3. 实验结论改用：两列/三列表格（试了什么 → 结果）或"输入→输出"前后对照；
   日志文件名与通过数只允许在开头「证据来源」段一句话带过。

用法（位置参数，无选项，fresh-env 可跑）:
    python check_evidence_style.py <md文件或目录>

发现问题输出 文件:行号 + 原行，退出码 1；通过退出码 0。
"""
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

LOG_TAGS = ("[PASS]", "[FAIL]", "[OK]", "[SKIP]")
BANNERS = ("=== 结果:", "PASS ===")


def scan_file(path):
    problems = []
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        stripped = line.strip()
        if stripped.startswith(LOG_TAGS):
            problems.append((i, "测试日志行", stripped[:90]))
        elif any(b in stripped for b in BANNERS):
            problems.append((i, "跑分横幅", stripped[:90]))
    return problems


def collect(target):
    p = Path(target)
    if p.is_dir():
        return sorted(p.rglob("*.md"))
    return [p]


def main():
    if len(sys.argv) != 2:
        print("用法: python check_evidence_style.py <md文件或目录>")
        return 2
    files = collect(sys.argv[1])
    bad = 0
    for f in files:
        for line_no, kind, text in scan_file(f):
            print(f"{f}:{line_no} [{kind}] {text}")
            bad += 1
    if bad:
        print(f"\n发现 {bad} 处测试日志腔：改成表格或前后对照，日志只留文件名与通过数。")
        return 1
    print(f"通过: {len(files)} 个 md 文件，无测试日志行")
    return 0


if __name__ == "__main__":
    sys.exit(main())
