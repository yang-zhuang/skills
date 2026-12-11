# -*- coding: utf-8 -*-
"""verify_docs.py -- 文档结构防回潮机检（机制脚本）

用法:
    python verify_docs.py [skill_root]

背景（用户 2026-11-29 反馈）：类型越多、示例越多，内容会持续膨胀，注意力被稀释、
针对性下降。本脚本把"分层纪律"变成可执行检查，防止规则慢慢长回"一份大杂烩"。

检查项（任一 FAIL 即非零退出）:
  A 骨架完整
    - references/skim-policy.md 存在且含 "## 0. 通用铁律" / "## 1. 类型路由"
    - references/types/ 下五个类型文件齐全，每个含 "## 判定信号" "## focus-profile" "## 变更记录"
    - 五个角色文件齐全：selector / draft / draft-structure / evaluator / reviser
    - 通用层路由表为每个类型登记了 `types/<type>.md` 路径
  B 体量红线：references/ 下 .md（examples/archive/ 除外）≤160 行且 ≤20KB
  C 类型词不散落：角色文件不得出现类型专属词（指 `types/` 路径的行、YAML dimension 枚举行豁免）
    —— 类型规则只许待在 types/ 里，否则又会回到"通用规则中间插类型例外"
  D 示例上限：examples/<type>.md ≤3 条，examples/common.md ≤6 条（按 `## N.` 小节计）
  E 废弃路径：references/examples.md 不得存在（v4.0 已按类型分家）
  W 未登记类型：types/ 下有类型文件但通用层路由表未登记 → WARN（不失败，提示补登记）
退出码：0 全过（可含 WARN）；1 有 FAIL。
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REFS = os.path.join(ROOT, "references")
TYPES = ("model", "method", "dataset", "experiment", "survey")
ROLE_FILES = ("selector.md", "draft.md", "draft-structure.md", "evaluator.md", "reviser.md")
TYPE_REQUIRED_HEADS = ("## 判定信号", "## focus-profile", "## 变更记录")

LINE_MAX = 160
BYTE_MAX = 20 * 1024
EXAMPLES_MAX = 3
COMMON_MAX = 6

# 类型专属词：出现在角色文件里就说明类型规则泄漏回通用层了。
# 用词边界防误报（instance 不等于 stance）；"类型/focus-profile" 这类泛称不算。
TYPE_WORDS = re.compile(
    r"survey|综述|基石|foundations|\bstance\b|method paper|model paper|dataset paper|experiment paper"
)
EXEMPT_HINTS = ("types/", "dimension", "policy-gap")   # 路径指针与 YAML schema 枚举行豁免


def read(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        return f.read()


def check_skeleton(errors: list, warns: list, policy: str) -> None:
    if "## 0. 通用铁律" not in policy:
        errors.append("通用层缺 `## 0. 通用铁律`")
    if "## 1. 类型路由" not in policy:
        errors.append("通用层缺 `## 1. 类型路由`")
    for t in TYPES:
        p = os.path.join(REFS, "types", f"{t}.md")
        if not os.path.isfile(p):
            errors.append(f"缺类型文件 references/types/{t}.md")
            continue
        txt = read(p)
        for h in TYPE_REQUIRED_HEADS:
            if h not in txt:
                errors.append(f"types/{t}.md 缺必备节 `{h}`")
        if f"types/{t}.md" not in policy:
            errors.append(f"通用层路由表未登记 types/{t}.md")
    for f in ROLE_FILES:
        if not os.path.isfile(os.path.join(REFS, f)):
            errors.append(f"缺角色文件 references/{f}")

    # 取源说明书（第 0 步）：流水线从 unpack_pdf <source.pdf> 起，但"PDF 从哪来"必须
    # 有据可查，否则下一个 agent 只能重新试一遍下载通道。四节缺一不可：
    # 来源判定 / 版本 / 通道 / 失败对照。
    src = os.path.join(REFS, "source.md")
    if not os.path.isfile(src):
        errors.append("缺取源说明书 references/source.md（第 0 步没依据，agent 会重新试下载）")
    else:
        stxt = read(src)
        for h in ("## 1. 先判属于哪种输入", "## 3. 版本", "## 4. 通道", "## 6. 失败对照表"):
            if h not in stxt:
                errors.append(f"references/source.md 缺小节 `{h}`")
    # 未登记的新类型：目录里有、路由表里没有 → WARN（提示补登记与判定信号）
    for name in sorted(os.listdir(os.path.join(REFS, "types"))):
        if name.endswith(".md") and name[:-3] not in TYPES:
            warns.append(f"types/{name} 未在 TYPES 注册（新增类型需补判定信号、路由表与 examples 上限）")


def check_size(errors: list) -> None:
    for dirpath, dirnames, filenames in os.walk(REFS):
        dirnames[:] = [d for d in dirnames if d != "archive"]
        for name in filenames:
            if not name.endswith(".md"):
                continue
            p = os.path.join(dirpath, name)
            rel = os.path.relpath(p, REFS).replace("\\", "/")
            txt = read(p)
            lines = txt.count("\n") + 1
            nbytes = len(txt.encode("utf-8"))
            if lines > LINE_MAX or nbytes > BYTE_MAX:
                errors.append(f"体量超红线 {rel}：{lines} 行 / {nbytes} 字节"
                              f"（上限 {LINE_MAX} 行 / {BYTE_MAX} 字节）→ 按职责拆分或归档")


def check_type_leak(errors: list) -> None:
    for f in ROLE_FILES:
        p = os.path.join(REFS, f)
        if not os.path.isfile(p):
            continue
        in_code = False
        for i, line in enumerate(read(p).splitlines(), start=1):
            if line.strip().startswith("```"):
                in_code = not in_code
                continue
            if any(h in line for h in EXEMPT_HINTS):
                continue
            m = TYPE_WORDS.search(line)
            if m:
                errors.append(f"{f}:{i} 类型词泄漏（{m.group(0)}）：类型规则只许放 types/ → {line.strip()[:60]}")


def check_examples(errors: list) -> None:
    ex_dir = os.path.join(REFS, "examples")
    if not os.path.isdir(ex_dir):
        errors.append("缺 references/examples/ 目录")
        return
    for name in sorted(os.listdir(ex_dir)):
        if not name.endswith(".md"):
            continue
        n = len(re.findall(r"^##\s+\d+\.", read(os.path.join(ex_dir, name)), re.M))
        cap = COMMON_MAX if name == "common.md" else EXAMPLES_MAX
        if n > cap:
            errors.append(f"examples/{name} 有 {n} 条示例 > 上限 {cap}：新替旧，旧条移入 examples/archive/")


def main() -> int:
    root = sys.argv[1] if len(sys.argv) > 1 else None
    global REFS
    if root:
        REFS = os.path.join(os.path.abspath(root), "references")
    if not os.path.isdir(REFS):
        print(f"FAIL: 找不到 references 目录 {REFS}")
        return 1

    errors, warns = [], []
    if os.path.exists(os.path.join(REFS, "examples.md")):
        errors.append("references/examples.md 仍存在（v4.0 已按类型分家）→ 移入 examples/archive/")
    policy = read(os.path.join(REFS, "skim-policy.md")) if os.path.isfile(
        os.path.join(REFS, "skim-policy.md")) else ""
    check_skeleton(errors, warns, policy)
    check_size(errors)
    check_type_leak(errors)
    check_examples(errors)

    for w in warns:
        print(f"WARN: {w}")
    if errors:
        print(f"FAIL: {len(errors)} 处文档结构问题：")
        for e in errors:
            print(f"  - {e}")
        return 1
    print("OK: 骨架完整 / 体量红线 / 类型词不散落 / 示例条数上限 / 无废弃路径 全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
