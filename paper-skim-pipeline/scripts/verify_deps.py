#!/usr/bin/env python
"""检查 requirements.txt 与 scripts/*.py 的实际 import 是否一致。

用途：改动脚本后跑一次，确认没有"代码用了某个包但清单没写"（换机器会装不上），
也没有"清单写了但没人用"（多余的装包时间与体积）。

用法：
    <python> scripts/verify_deps.py            # 只检查
    <python> scripts/verify_deps.py -v         # 连带列出每个模块被谁引用

退出码：0 = 一致；1 = 有 MISSING（缺清单）或 UNUSED（清单多余）。
纯标准库，不依赖任何第三方包 —— 它要在装依赖之前就能跑。
"""

import ast
import glob
import os
import re
import sys

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
REQ_PATH = os.path.join(SCRIPTS_DIR, "requirements.txt")

# 包名 → import 名。键是归一化后的包名（小写、-/_/. 统一成 -）。
# 只有归一化后对不上的才需要写在这里；pymupdf 归一化后与 import 名相同，不用列。
IMPORT_ALIASES = {
    "pyyaml": "yaml",
    "pillow": "pillow",  # import PIL，见 ALIAS_IMPORT_NAMES
    "beautifulsoup4": "beautifulsoup4",
    "opencv-python": "opencv-python",
}
# 少数包 import 名与包名毫无关系，单独一张表
ALIAS_IMPORT_NAMES = {
    "pyyaml": "yaml",
    "pillow": "PIL",
    "opencv-python": "cv2",
    "beautifulsoup4": "bs4",
    "scikit-learn": "sklearn",
}

STDLIB = getattr(sys, "stdlib_module_names", frozenset())


def norm(name: str) -> str:
    """包名归一化：PyMuPDF / pymupdf / Py-MuPDF → pymupdf。"""
    return re.sub(r"[-_.]+", "-", name).strip().lower()


def parse_requirements(path: str) -> dict:
    """返回 {归一化包名: 行号}。跳过注释、空行与 -r/-e 等选项行。"""
    pkgs = {}
    with open(path, encoding="utf-8") as f:
        for lineno, raw in enumerate(f, 1):
            line = raw.split("#", 1)[0].strip()
            if not line or line.startswith("-"):
                continue
            m = re.match(r"([A-Za-z0-9][A-Za-z0-9._-]*)", line)
            if m:
                pkgs[norm(m.group(1))] = lineno
    return pkgs


def scan_imports(paths: list) -> dict:
    """返回 {import 名: set(引用它的文件名)}，含相对导入之外的本地模块。"""
    local = {os.path.splitext(os.path.basename(p))[0] for p in paths}
    found = {}
    for path in paths:
        with open(path, encoding="utf-8") as f:
            tree = ast.parse(f.read(), path)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                mods = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                # 相对导入（from . import x）没有第三方含义，跳过
                mods = [(node.module or "").split(".")[0]] if node.level == 0 else []
            else:
                continue
            for mod in mods:
                if not mod or mod in local:
                    continue
                found.setdefault(mod, set()).add(os.path.basename(path))
    return found


def main() -> int:
    verbose = "-v" in sys.argv or "--verbose" in sys.argv

    if not STDLIB:
        print("WARN: 当前 Python 无 sys.stdlib_module_names（需 3.10+），"
              "无法区分标准库与第三方，结论不可信。")
        return 1
    if not os.path.isfile(REQ_PATH):
        print(f"FAIL: 找不到 {REQ_PATH}")
        return 1

    paths = sorted(glob.glob(os.path.join(SCRIPTS_DIR, "*.py")))
    paths = [p for p in paths if os.path.basename(p) != "verify_deps.py"]
    imports = scan_imports(paths)
    declared = parse_requirements(REQ_PATH)

    third = {m: fs for m, fs in imports.items() if m not in STDLIB}
    std_count = len(imports) - len(third)

    declared_import_names = {
        ALIAS_IMPORT_NAMES.get(pkg, IMPORT_ALIASES.get(pkg, pkg)) for pkg in declared
    }

    missing = sorted(m for m in third if m not in declared_import_names)
    unused = sorted(
        pkg for pkg in declared
        if ALIAS_IMPORT_NAMES.get(pkg, IMPORT_ALIASES.get(pkg, pkg)) not in third
    )

    print(f"扫描 {len(paths)} 个脚本（不含本脚本） | 标准库模块 {std_count} 个 | "
          f"第三方 import {len(third)} 个")
    print(f"requirements.txt 声明 {len(declared)} 条")

    if verbose:
        print("\n第三方 import 明细：")
        for mod in sorted(third):
            print(f"  {mod:<14} <- {', '.join(sorted(third[mod]))}")
        print("\n清单声明明细：")
        for pkg, lineno in sorted(declared.items()):
            imp = ALIAS_IMPORT_NAMES.get(pkg, IMPORT_ALIASES.get(pkg, pkg))
            print(f"  {pkg:<14} 第 {lineno} 行  → import {imp}")

    failed = False
    if missing:
        failed = True
        print("\nFAIL: 代码 import 了但清单没写（换机器会装不上）：")
        for mod in missing:
            print(f"  {mod}  <- {', '.join(sorted(third[mod]))}")
    if unused:
        failed = True
        print("\nFAIL: 清单写了但没有任何脚本 import（多余依赖）：")
        for pkg in unused:
            print(f"  {pkg}  第 {declared[pkg]} 行")

    if failed:
        return 1
    print(f"\nOK: 依赖清单与代码一致（{', '.join(sorted(third))}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
