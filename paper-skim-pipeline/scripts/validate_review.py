# -*- coding: utf-8 -*-
"""validate_review.py -- 评审 YAML schema 校验（机制脚本）

用法:
    python validate_review.py <review.yaml>

校验项（任一 FAIL 即非零退出，逐条列出）:
  1. 单一 YAML 文档（正文不得出现独立的 --- 分隔行）
  2. 顶层为意见列表，或 {items: [...]} / {opinions: [...]} 包装（二者等价）
  3. 每条意见：id=E-NNN 轮内唯一；category/dimension 枚举合法；
     location/problem/instruction 非空；must-fix 的 instruction 必填
"""
import re
import sys

import yaml

CATEGORIES = {"must-fix", "defer", "no-fix"}
DIMENSIONS = {
    "comprehensibility", "chain-consistency", "opening", "layering",
    "figure-text", "density", "fact-trace", "presentation", "stance",
    "policy-gap",
}
ID_RE = re.compile(r"^E-\d{3}$")


def main() -> int:
    if len(sys.argv) != 2:
        print("用法: python validate_review.py <review.yaml>")
        return 1
    path = sys.argv[1]
    try:
        with open(path, encoding="utf-8") as f:
            raw = f.read()
    except OSError as e:
        print(f"FAIL: 读不了 {path}: {e}")
        return 1

    errors = []
    sep_lines = [i for i, line in enumerate(raw.splitlines(), 1) if line.strip() == "---"]
    if sep_lines:
        print(f"FAIL: 第 {sep_lines} 行出现独立 --- 分隔线（YAML 会解析成第二个文档，评审文件必须是单一文档）")
        print("RESULT: 打回重出")
        return 1

    try:
        data = yaml.safe_load(raw)
    except yaml.YAMLError as e:
        print(f"FAIL: YAML 解析失败：{e}")
        return 1

    if isinstance(data, dict):
        # 空意见列表 items: [] 是合法包装（falsy，不能用 or 短路合并——task-002 实跑踩过）
        items = data["items"] if "items" in data else data.get("opinions")
        if items is None:
            errors.append("顶层 dict 只允许 items / opinions 键包装意见列表")
            items = []
    elif isinstance(data, list):
        items = data
    else:
        errors.append(f"顶层必须是意见列表或 items/opinions 包装，实际为 {type(data).__name__}")
        items = []

    seen_ids = set()
    for i, it in enumerate(items, 1):
        if not isinstance(it, dict):
            errors.append(f"第 {i} 条不是映射：{type(it).__name__}")
            continue
        rid = str(it.get("id", ""))
        if not ID_RE.match(rid):
            errors.append(f"第 {i} 条 id 非法（应为 E-NNN）：{rid!r}")
        elif rid in seen_ids:
            errors.append(f"id 重复：{rid}")
        else:
            seen_ids.add(rid)
        cat = str(it.get("category", ""))
        if cat not in CATEGORIES:
            errors.append(f"{rid or i} category 非法：{cat!r}（允许 {sorted(CATEGORIES)}）")
        dim = str(it.get("dimension", ""))
        if dim not in DIMENSIONS:
            errors.append(f"{rid or i} dimension 非法：{dim!r}（允许 {sorted(DIMENSIONS)}）")
        for field in ("location", "problem"):
            if not str(it.get(field, "")).strip():
                errors.append(f"{rid or i} {field} 为空")
        instr = str(it.get("instruction", "")).strip()
        if not instr:
            if cat == "must-fix":
                errors.append(f"{rid} 是 must-fix 但 instruction 为空（修订角色无法执行）")
        if cat == "policy-gap" and dim != "policy-gap":
            errors.append(f"{rid} category=policy-gap 时 dimension 也必须是 policy-gap")

    if errors:
        print(f"FAIL: {len(errors)} 处 schema 问题：")
        for e in errors:
            print(f"  - {e}")
        print("RESULT: 打回重出")
        return 1
    print(f"OK: {len(items)} 条意见 schema 全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
