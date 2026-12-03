# -*- coding: utf-8 -*-
"""aggregate.py -- defer / policy-gap 意见跨任务频次聚合（机制脚本）

用法:
    python aggregate.py <runs_dir>

行为:
    遍历 <runs_dir>/<task_id>/reviews/*.yaml，抽取 category=defer 与 policy-gap 的意见，
    按 (dimension, problem 前 50 字符) 分组计数，写 <runs_dir>/_defer-aggregate.json。
    count >= 3 的组合列出，交人工裁决是否升为方针规则（DESIGN.md 演化流程）。
    schema 不合法的评审文件跳过并在 stdout 提示，不中断。
"""
import glob
import json
import os
import sys

import yaml

GROUP_KEY_LEN = 50
PROMOTE_THRESHOLD = 3


def main() -> int:
    if len(sys.argv) != 2:
        print("用法: python aggregate.py <runs_dir>")
        return 1
    runs_dir = sys.argv[1]
    groups = {}
    scanned, skipped = 0, 0

    for path in sorted(glob.glob(os.path.join(runs_dir, "*", "reviews", "*.yaml"))):
        try:
            with open(path, encoding="utf-8") as f:
                data = yaml.safe_load(f)
        except (OSError, yaml.YAMLError) as e:
            print(f"SKIP（解析失败）: {path}: {e}")
            skipped += 1
            continue
        if isinstance(data, dict):
            items = data.get("items") or data.get("opinions") or []
        elif isinstance(data, list):
            items = data
        else:
            items = []
        scanned += 1
        for it in items:
            if not isinstance(it, dict):
                continue
            if it.get("category") != "defer":
                continue
            dim = str(it.get("dimension", "?"))
            key = (dim, str(it.get("problem", ""))[:GROUP_KEY_LEN])
            g = groups.setdefault(key, {"count": 0, "examples": []})
            g["count"] += 1
            if len(g["examples"]) < 3:
                g["examples"].append({"task": os.path.basename(os.path.dirname(
                    os.path.dirname(path))), "id": it.get("id"),
                    "instruction": str(it.get("instruction", ""))[:200]})

    out = {
        "scanned_review_files": scanned,
        "skipped_files": skipped,
        "groups": [
            {"dimension": k[0], "problem_prefix": k[1], "count": v["count"],
             "examples": v["examples"]}
            for k, v in sorted(groups.items(), key=lambda kv: -kv[1]["count"])
        ],
        "promote_threshold": PROMOTE_THRESHOLD,
    }
    out_path = os.path.join(runs_dir, "_defer-aggregate.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    hot = [g for g in out["groups"] if g["count"] >= PROMOTE_THRESHOLD]
    print(f"OK: 扫描 {scanned} 份评审（跳过 {skipped}），{len(groups)} 个分组 → {out_path}")
    if hot:
        print("达到人工裁决阈值（count>=%d）的分组：" % PROMOTE_THRESHOLD)
        for g in hot:
            print(f"  [{g['count']}x] {g['dimension']}: {g['problem_prefix']}")
    else:
        print("无分组达到人工裁决阈值")
    return 0


if __name__ == "__main__":
    sys.exit(main())
