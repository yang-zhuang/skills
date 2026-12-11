# -*- coding: utf-8 -*-
"""verify_state.py -- 任务包状态机与产物一致性机检

用法:
    python verify_state.py <task_dir>          # 只检查（exit 0 一致 / 1 不一致）
    python verify_state.py <task_dir> --fix    # 不一致时回写 state.json（先备份 .bak）

为什么要它:
    state.json 是人/agent 手写的，产物是脚本与角色真实落盘的。实跑证据：task-003、
    task-004 早已交付（评审 3 轮 + HTML 都在），state.json 却还停在 select-pending——
    按 state 派工会重跑 selector、覆盖 selection.yaml 与已验收的裁图。**以产物为准**。

查什么:
    1. state.stage 与产物推导值是否一致
    2. meta.type 是否在五类内、page_count 是否有效
    3. policy/skim-policy.md 快照存在、type 与 meta 一致、源文件指纹是否过期
       （指纹过期 = 规则改了没重新合成，任务包还在用旧规则）
不查什么: 稿子内容（归 verify_structure.py 与 evaluator）
"""
import glob
import hashlib
import json
import os
import re
import shutil
import sys

import yaml

TYPES = ("model", "method", "dataset", "experiment", "survey")
SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
POLICY_SRC = os.path.join(SKILL_ROOT, "references", "skim-policy.md")
TYPES_DIR = os.path.join(SKILL_ROOT, "references", "types")


def sha8(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()[:8]


def count_reviews(task_dir):
    """[(path, 条目数, must-fix 数)]，按轮次升序。"""
    rows = []
    for p in sorted(glob.glob(os.path.join(task_dir, "reviews", "review-r*.yaml"))):
        try:
            with open(p, encoding="utf-8") as f:
                data = yaml.safe_load(f)
        except (OSError, yaml.YAMLError):
            rows.append((p, None, 0))
            continue
        if isinstance(data, dict):
            items = data.get("items") or data.get("opinions") or []
        elif isinstance(data, list):
            items = data
        else:
            items = []
        must = sum(1 for i in items if isinstance(i, dict) and i.get("category") == "must-fix")
        rows.append((p, len(items), must))
    return rows


def derive_stage(task_dir):
    """以产物推导 stage。返回 (stage, 依据)。"""
    def has(*parts):
        return os.path.exists(os.path.join(task_dir, *parts))

    if not has("input", "selection.yaml"):
        return "select-pending", "无 input/selection.yaml"
    if not has("draft", "draft.md"):
        return "draft-pending", "有 selection.yaml，无 draft/draft.md"
    revs = count_reviews(task_dir)
    if not revs:
        return "review-pending", "有 draft/draft.md，无评审 YAML"
    revised = [p for p in glob.glob(os.path.join(task_dir, "revised", "revised-r*.md"))
               if re.fullmatch(r"revised-r\d+\.md", os.path.basename(p))]  # 排除 *-backup.md
    revised = len(revised)
    last_must = revs[-1][2]
    if last_must > 0 and revised < len(revs):
        return "revise-pending", (
            f"末轮评审 {last_must} 条 must-fix，修订稿 {revised} 份 < 评审 {len(revs)} 轮")
    return "done", f"评审 {len(revs)} 轮、修订稿 {revised} 份、末轮 must-fix {last_must}"


def check_policy(task_dir, meta, errors, warns):
    snap = os.path.join(task_dir, "policy", "skim-policy.md")
    if not os.path.exists(snap):
        warns.append("无 policy/skim-policy.md 快照（历史任务可能早于 compose_policy；新任务必须合成）")
        return
    with open(snap, encoding="utf-8") as f:
        head = "".join(f.readline() for _ in range(6))
    meta_type = meta.get("type")
    if "type = " not in head:
        # 旧版方针是单文件四类合写，没有 type 标注——历史任务，不判错
        warns.append("快照为旧版单文件方针（无 type 标注，早于 v4.0 类型层分离）")
    elif meta_type and f"type = {meta_type}" not in head:
        errors.append(f"快照类型与 meta.type 不一致：meta={meta_type}，"
                      f"快照首行={head.splitlines()[0] if head else '(空)'}"
                      f" → 重跑 compose_policy.py {meta_type} {snap}")
    # 指纹过期检查：源文件改了没重新合成，任务包仍在用旧规则
    depth = meta.get("depth", "skim")
    if depth != "skim" and f"depth = {depth}" not in head:
        errors.append(f"快照档位与 meta.depth 不一致：meta={depth}，快照首行={head.splitlines()[0] if head else '(空)'}"
                      f" → 重跑 compose_policy.py {meta_type} {snap} --depth {depth}")
    type_src = os.path.join(TYPES_DIR, f"{meta_type}.md") if meta_type else None
    depth_src = os.path.join(os.path.dirname(POLICY_SRC), "depths", f"{depth}.md")
    if type_src and os.path.exists(type_src) and os.path.exists(POLICY_SRC):
        want = f"policy={sha8(POLICY_SRC)} type={sha8(type_src)}"
        # v2.1：derive 档多一层源文件，指纹必须一起比——否则派生规则改了不会被发现
        if depth != "skim" and os.path.exists(depth_src):
            want += f" depth={sha8(depth_src)}"
        got = next((l.strip().replace("> 源文件指纹：", "") for l in head.splitlines()
                    if "源文件指纹" in l), "")
        if got and got != want:
            warns.append(f"快照指纹过期：快照 {got} / 当前 {want} → 规则已改，"
                         f"重跑 compose_policy.py {meta_type} {snap}")


def main():
    if len(sys.argv) not in (2, 3):
        print("用法: python verify_state.py <task_dir> [--fix]")
        return 1
    task_dir = sys.argv[1].rstrip("/\\")
    do_fix = len(sys.argv) == 3 and sys.argv[2] == "--fix"

    errors, warns = [], []
    meta_path = os.path.join(task_dir, "meta.json")
    if not os.path.exists(meta_path):
        print(f"FAIL: 缺 {meta_path}")
        return 1
    with open(meta_path, encoding="utf-8") as f:
        meta = json.load(f)

    if meta.get("type") not in TYPES:
        errors.append(f"meta.type={meta.get('type')!r} 不在五类内（{', '.join(TYPES)}）")
    if not isinstance(meta.get("page_count"), int) or meta.get("page_count", 0) <= 0:
        errors.append(f"meta.page_count 无效：{meta.get('page_count')!r}")

    state_path = os.path.join(task_dir, "state.json")
    state = {}
    if os.path.exists(state_path):
        try:
            with open(state_path, encoding="utf-8") as f:
                state = json.load(f) or {}
        except json.JSONDecodeError as e:
            errors.append(f"state.json 解析失败：{e}")
    else:
        errors.append("缺 state.json")

    derived, why = derive_stage(task_dir)
    actual = state.get("stage")
    if actual != derived:
        errors.append(f"stage 不一致：state={actual!r} / 产物推导={derived!r}（{why}）")
    if derived == "done" and not os.path.exists(os.path.join(task_dir, "output", "skim-report.html")):
        warns.append("stage=done 但 output/skim-report.html 缺失（交付物未渲染）")

    check_policy(task_dir, meta, errors, warns)

    if errors and do_fix and actual != derived:
        bak = state_path + ".bak"
        if os.path.exists(state_path) and not os.path.exists(bak):
            shutil.copy2(state_path, bak)
        state["stage"] = derived
        state["stage_derived_from"] = "verify_state.py（产物推导）"
        with open(state_path, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
        errors = [e for e in errors if not e.startswith("stage 不一致")]
        actual = derived
        print(f"FIX: state.stage 写回 {derived}（备份 {os.path.basename(bak)}）")

    for w in warns:
        print(f"WARN: {w}")
    if errors:
        print(f"FAIL: {len(errors)} 处状态/产物不一致：")
        for e in errors:
            print(f"  - {e}")
        if not do_fix and any(e.startswith("stage 不一致") for e in errors):
            print(f"  → 修：python verify_state.py {task_dir} --fix")
        return 1
    print(f"OK: stage={actual} 与产物一致；meta 类型/页数有效；方针快照校验通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
