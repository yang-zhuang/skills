# -*- coding: utf-8 -*-
"""verify_assets.py -- 粗读稿图片引用一致性校验（机制脚本）

用法:
    python verify_assets.py <task_dir> <md_file>

校验项（任一 FAIL 即非零退出）:
  1. 稿内每个图片引用可解析、文件真实存在（fig-NNN.png 相对 md 目录或 task_dir/input/）
  2. fig-NNN.png 引用必须在 figures-manifest 里（不许引用 manifest 之外的裁图）
  3. manifest 里 ok/fallback 状态的图必须被稿子引用或被评审核裁（v4.1）：
     - `adjudicated: "pass"`     → 评审已判"裁而不用"，不再重复告警（汇总一行）
     - `adjudicated: "must-fix"` → 评审要求补引用却没补，FAIL
     - 无 adjudicated 字段        → WARN，交评审裁决
  4. diagram-*.svg（起草/修订角色生成的示意图）：不必在 manifest，但 XML 必须可解析
"""
import json
import os
import re
import sys
import xml.etree.ElementTree as ET

IMG_RE = re.compile(r"!\[[^\]]*\]\(([^)]+)\)")
DIAGRAM_RE = re.compile(r"^assets/diagram-[A-Za-z0-9_-]+\.svg$")


def main() -> int:
    if len(sys.argv) != 3:
        print("用法: python verify_assets.py <task_dir> <md_file>")
        return 1
    task_dir, md_path = sys.argv[1], sys.argv[2]
    if not os.path.isfile(md_path):
        print(f"FAIL: 找不到 {md_path}")
        return 1

    md_dir = os.path.dirname(os.path.abspath(md_path))
    with open(md_path, encoding="utf-8") as f:
        text = f.read()

    man_path = os.path.join(task_dir, "input", "figures-manifest.json")
    if not os.path.isfile(man_path):
        print(f"FAIL: 缺少 {man_path}（先跑 crop_figures.py）")
        return 1
    with open(man_path, encoding="utf-8") as f:
        manifest = json.load(f)

    errors = []
    refs = IMG_RE.findall(text)
    ref_names = set()

    for ref in refs:
        if not ref.startswith("assets/"):
            errors.append(f"图片引用形式不合规（只允许 assets/...）：{ref}")
            continue
        name = os.path.basename(ref)
        # 解析文件位置（相对 md 所在目录，兜底 task_dir/input/）
        cand = os.path.join(md_dir, ref)
        if not os.path.isfile(cand):
            cand = os.path.join(task_dir, "input", ref)
        if not os.path.isfile(cand):
            errors.append(f"图片文件不存在：{ref}")
            continue
        if DIAGRAM_RE.match(ref):
            # 生成型示意图：不在 manifest 体系内，但 XML 必须合法（防手写残缺 SVG）
            try:
                ET.parse(cand)
            except ET.ParseError as e:
                errors.append(f"SVG XML 解析失败（{ref}）：{e}")
            ref_names.add(name)
            continue
        ref_names.add(name)
        entry = next((m for m in manifest if os.path.basename(m.get("file", "")) == name), None)
        if entry is None:
            errors.append(f"引用了 manifest 之外的图：{ref}")
        elif entry.get("status") == "suspect":
            errors.append(f"引用了 suspect 状态的图（应先解决裁图问题）：{ref}")

    warnings, settled, unmet = [], [], []
    for m in manifest:
        if m.get("status") in ("ok", "fallback"):
            name = os.path.basename(m.get("file", ""))
            if name and name not in ref_names:
                # v4.1：评审核裁过的"裁而不用"不再每次报 WARN（否则狼来了，真 WARN 被忽略）
                adj = m.get("adjudicated")
                if adj == "pass":
                    settled.append(f"{m['id']}（{m.get('adjudicated_by') or '评审核裁'}）")
                elif adj == "must-fix":
                    unmet.append(f"{m['id']} 经评审裁决 must-fix（须补引用）但仍未被稿子引用")
                else:
                    warnings.append(f"manifest 中 {m['id']}（{m['status']}）未被稿子引用")
    errors.extend(unmet)

    if errors:
        print(f"FAIL: {len(errors)} 处图片引用问题：")
        for e in errors:
            print(f"  - {e}")
        print("RESULT: 打回重出")
        return 1
    # 裁而不用降为 WARN（定标自 task-002：selector 全裁是职责，draft 按
    # 铁律 9"不过度呈现"选图是正当行为；用不用归评审核裁，机器只报事实）
    if warnings:
        print(f"WARN: {len(warnings)} 张裁图未被稿子引用（评审核裁：必需信息→must-fix 补引用；文字+页码已交代→pass）：")
        for w in warnings:
            print(f"  - {w}")
    if settled:
        print(f"OK: {len(settled)} 张裁图经评审核裁不引用（已回写 manifest.adjudicated，不再重复告警）："
              f"{'、'.join(settled)}")
    print(f"OK: 图片引用一致（稿内 {len(refs)} 处引用，manifest {len(manifest)} 条）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
