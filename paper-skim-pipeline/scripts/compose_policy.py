# -*- coding: utf-8 -*-
"""compose_policy.py -- 按类型与档位合成任务包方针快照（机制脚本）

用法:
    python compose_policy.py <type> <out_md> [stage] [--depth skim|derive]

    type   : model | method | dataset | experiment | survey
    stage  : 可选 selector | draft | evaluator；给定则只保留该角色的类型小节
             （focus-profile / 讲法骨架 / 判定信号始终保留）
    depth  : 可选 skim（默认，入口/决策型产物）| derive（替代原文型，追加
             references/depths/derive.md 的六个动作与判图流程）

为什么要合成而不是整份复制：
    references/ 是分层的一份源文件（skim-policy.md 通用层 + types/<type>.md 类型层
    + depths/<depth>.md 档位层），但发给 agent 的快照只含「通用铁律 + 该类型 +
    该档位」——其他四类的 focus-profile、另一档位的规则全不进上下文，
    跨类型/跨档位稀释在源头消除。源文件改动后重新跑本脚本即可，diff 仍在源文件里看。

输出（out_md）：
    # 任务方针快照（type = ... / depth = ...）
    > 合成说明 + 组成清单 + 源文件 sha256 前 8 位
    ---
    （通用层：标题/版本/分层纪律/§0 铁律/§1 类型路由/§1.5 深度路由/§2 未知类型）
    （类型层：判定信号/focus-profile/讲法骨架/判断细则/对 <stage> 的要求）
    （档位层：depth=derive 时追加六个动作与判图流程；skim 无第三段）

过滤掉：通用层的「文档维护纪律」「变更记录」（给维护者看，对执行角色是噪音）、
        类型层与档位层的「变更记录」。
退出码：0 成功；1 参数/文件错误（type/depth 不存在即报错，不静默兜底）。
"""
import argparse
import hashlib
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REFS = os.path.join(ROOT, "references")
TYPES = ("model", "method", "dataset", "experiment", "survey")
DEPTHS = ("skim", "derive")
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
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("type")
    ap.add_argument("out_md")
    ap.add_argument("stage", nargs="?", default=None)
    ap.add_argument("--depth", default="skim", choices=DEPTHS)
    try:
        a = ap.parse_args()
    except SystemExit:
        print(f"  type: {' | '.join(TYPES)}")
        print(f"  stage: {' | '.join(STAGES)}（可选）")
        print(f"  --depth: {' | '.join(DEPTHS)}（默认 skim）")
        return 1
    ptype, out_path, stage = a.type, a.out_md, a.stage
    depth = a.depth

    if ptype not in TYPES:
        print(f"FAIL: 未知类型 {ptype!r}，应为 {' / '.join(TYPES)}")
        return 1
    if stage is not None and stage not in STAGES:
        print(f"FAIL: 未知 stage {stage!r}，应为 {' / '.join(STAGES)}")
        return 1

    policy_path = os.path.join(REFS, "skim-policy.md")
    type_path = os.path.join(REFS, "types", f"{ptype}.md")
    depth_path = os.path.join(REFS, "depths", f"{depth}.md")
    for p in (policy_path, type_path):
        if not os.path.isfile(p):
            print(f"FAIL: 缺源文件 {p}")
            return 1
    # skim 档没有独立规则文件（通用层已含），derive 档必须有
    if depth != "skim" and not os.path.isfile(depth_path):
        print(f"FAIL: 缺档位文件 {depth_path}")
        return 1

    with open(policy_path, encoding="utf-8") as f:
        policy_md = f.read()
    with open(type_path, encoding="utf-8") as f:
        type_md = f.read()
    depth_md = ""
    if os.path.isfile(depth_path):
        with open(depth_path, encoding="utf-8") as f:
            depth_md = f.read()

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

    # 档位层：整份保留（去掉变更记录），skim 档无此段
    depth_kept = []
    if depth_md:
        db = split_sections(depth_md)
        depth_kept = [db[0][1]] + [blk for t, blk in db[1:] if "变更记录" not in t]

    parts = ["\n\n".join(policy_kept), "\n\n".join(type_kept)]
    if depth_kept:
        parts.append("\n\n".join(depth_kept))

    comp = f"`skim-policy.md`（通用层）+ `types/{ptype}.md`（类型层）"
    fps = f"policy={sha8(policy_path)} type={sha8(type_path)}"
    if depth_kept:
        comp += f" + `depths/{depth}.md`（档位层）"
        fps += f" depth={sha8(depth_path)}"

    header = [
        f"# 任务方针快照（type = {ptype} / depth = {depth}）",
        "",
        "> 由 `scripts/compose_policy.py` 从 `references/` 合成，**勿手改**——改规则改源文件后重新合成。",
        f"> 版本：{ver}；组成：{comp}；角色过滤：{stage or '全量'}",
        f"> 源文件指纹：{fps}",
        "",
        "---",
        "",
    ]
    out = "\n".join(header) + "\n\n---\n\n".join(parts) + "\n"

    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(out)

    n_lines = out.count("\n") + 1
    n_bytes = len(out.encode("utf-8"))
    print(f"OK: {out_path}（type={ptype}, depth={depth}, stage={stage or '全量'}, "
          f"{n_lines} 行 / {n_bytes} 字节, 版本 {ver}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
