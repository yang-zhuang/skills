# -*- coding: utf-8 -*-
"""compose_policy.py -- 按类型合成任务包方针快照（机制脚本）

用法:
    python compose_policy.py <type> <out_md> [stage]

    type   : model | method | dataset | experiment | survey
    stage  : 可选 selector | draft | evaluator；给定则只保留该角色的类型小节
             （focus-profile / 讲法骨架 / 判定信号始终保留）

为什么要合成而不是整份复制：
    references/ 是分层的一份源文件（skim-policy.md 通用层 + types/<type>.md 类型层），
    但发给 agent 的快照只含「通用铁律 + 该类型」——其他四类的 focus-profile 与角色要求
    不进上下文，跨类型稀释在源头消除。源文件改动后重新跑本脚本即可，diff 仍在源文件里看。

输出（out_md）：
    # 任务方针快照（type = ...）
    > 合成说明 + 组成清单 + 源文件 sha256 前 8 位
    ---
    （通用层：标题/版本/分层纪律/§0 铁律/§1 类型路由/§2 未知类型）
    （类型层：判定信号/focus-profile/讲法骨架/判断细则/对 <stage> 的要求）

过滤掉：通用层的「文档维护纪律」「变更记录」（给维护者看，对执行角色是噪音）、
        类型层的「变更记录」。
退出码：0 成功；1 参数/文件错误（type 不存在即报错，不静默兜底）。
"""
import hashlib
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REFS = os.path.join(ROOT, "references")
TYPES = ("model", "method", "dataset", "experiment", "survey")
STAGES = ("selector", "draft", "evaluator")
ROLE_HEAD_RE = re.compile(r"^##\s+对\s+(selector|draft|evaluator)\s+的要求")


def split_sections(md: str) -> list:
    """按 `## ` 二级标题切块，返回 [(title, block_text)]；首块 title 为空（H1 + 前言）。"""
    lines = md.splitlines()
    blocks = []
    cur_title, cur = "", []
    for l in lines:
        if l.startswith("## "):
            blocks.append((cur_title, "\n".join(cur)))
            cur_title, cur = l[3:].strip(), [l]
        else:
            cur.append(l)
    blocks.append((cur_title, "\n".join(cur)))
    return blocks


def keep_policy_section(title: str) -> bool:
    if title.startswith("3.") or "文档维护纪律" in title:
        return False
    if "变更记录" in title:
        return False
    return True


def keep_type_section(title: str, stage: str) -> bool:
    if "变更记录" in title:
        return False
    m = ROLE_HEAD_RE.match("## " + title)
    if m:
        return stage is None or m.group(1) == stage
    return True


def sha8(path: str) -> str:
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()[:8]


def main() -> int:
    if len(sys.argv) not in (3, 4):
        print("用法: python compose_policy.py <type> <out_md> [stage]")
        print(f"  type: {' | '.join(TYPES)}")
        print(f"  stage: {' | '.join(STAGES)}（可选）")
        return 1
    ptype, out_path = sys.argv[1], sys.argv[2]
    stage = sys.argv[3] if len(sys.argv) == 4 else None

    if ptype not in TYPES:
        print(f"FAIL: 未知类型 {ptype!r}，应为 {' / '.join(TYPES)}")
        return 1
    if stage is not None and stage not in STAGES:
        print(f"FAIL: 未知 stage {stage!r}，应为 {' / '.join(STAGES)}")
        return 1

    policy_path = os.path.join(REFS, "skim-policy.md")
    type_path = os.path.join(REFS, "types", f"{ptype}.md")
    for p in (policy_path, type_path):
        if not os.path.isfile(p):
            print(f"FAIL: 缺源文件 {p}")
            return 1

    with open(policy_path, encoding="utf-8") as f:
        policy_md = f.read()
    with open(type_path, encoding="utf-8") as f:
        type_md = f.read()

    ver = re.search(r"版本：(\S+)", policy_md)
    ver = ver.group(1) if ver else "unknown"

    # 通用层：首块（H1/版本/分层纪律）+ 保留的二级节
    pb = split_sections(policy_md)
    policy_kept = [pb[0][1]]
    for title, block in pb[1:]:
        if keep_policy_section(title):
            policy_kept.append(block)

    # 类型层：按 stage 过滤角色小节，去掉变更记录
    tb = split_sections(type_md)
    type_kept = [tb[0][1]]
    for title, block in tb[1:]:
        if keep_type_section(title, stage):
            type_kept.append(block)

    header = [
        f"# 任务方针快照（type = {ptype}）",
        "",
        "> 由 `scripts/compose_policy.py` 从 `references/` 合成，**勿手改**——改规则改源文件后重新合成。",
        f"> 版本：{ver}；组成：`skim-policy.md`（通用层）+ `types/{ptype}.md`（类型层）；"
        f"角色过滤：{stage or '全量'}",
        f"> 源文件指纹：policy={sha8(policy_path)} type={sha8(type_path)}",
        "",
        "---",
        "",
    ]
    out = "\n".join(header) + "\n\n".join(policy_kept) + "\n\n---\n\n" + "\n\n".join(type_kept) + "\n"

    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(out)

    n_lines = out.count("\n") + 1
    n_bytes = len(out.encode("utf-8"))
    print(f"OK: {out_path}（type={ptype}, stage={stage or '全量'}, "
          f"{n_lines} 行 / {n_bytes} 字节, 版本 {ver}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
