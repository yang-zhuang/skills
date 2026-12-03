# -*- coding: utf-8 -*-
"""步骤 0（提前跑一次）：构建 编号 -> 归档文件夹 的 YAML 映射。

用法（在 example 目录下）：
    python build_mapping.py                # 默认读台账 + 扫描目标文件夹
    python build_mapping.py --check-only   # 只打印核对报告，不写 yaml
    python build_mapping.py --codes xxx.yaml  # 指定另一份代码映射 YAML

设备类型代码 -> 类别文件夹放在 category_codes.yaml，人工可改，改完重跑本脚本。

原理：
    台账「编号」形如 YL-XF001，拆成 {"公司名称": "YL", "设备类型": "XF", "序号": "001"}。
    目标文件夹两层级：
        类别文件夹  "16.消防设备"
        设备文件夹  "1.秒表（MB-1)"（叶层编号 = 台账序号，实测与 2025 年归档一致）
    本脚本扫描两层级，用台账设备名称做交叉校验，输出 device_mapping.yaml。

产物字段（每个编号一条）：
    YL-XF001:
      公司名称: YL
      设备类型: XF
      序号: "001"
      设备名称: 秒表
      类别文件夹: 16.消防设备
      设备文件夹: 1.秒表（MB-1)
      相对路径: 16.消防设备/1.秒表（MB-1)
      名称核对: 一致 | 相似 | 不一致(设备文件夹名: xxx)
"""
import argparse
import os
import re
import sys

import openpyxl
import yaml

import config

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

def load_code_map(path=None):
    """读人工维护的代码->类别文件夹 YAML；缺失或格式错则明确报错。"""
    path = path or config.CATEGORY_CODES_YAML
    if not os.path.exists(path):
        raise FileNotFoundError("缺少代码映射文件: %s" % path)
    with open(path, "r", encoding="utf-8") as f:
        doc = yaml.safe_load(f)
    if not isinstance(doc, dict) or not doc:
        raise ValueError("代码映射 YAML 顶层必须是「代码: 文件夹名」的字典: %s" % path)
    out = {}
    for code, cat in doc.items():
        code = str(code).strip().upper()
        cat = str(cat).strip()
        if not code or not cat:
            continue
        if code in out:
            raise ValueError("代码映射 YAML 有重复代码: %s" % code)
        out[code] = cat
    return out

NUM_RE = re.compile(r"^YL-([A-Z]{2})(\d+)$")
# 叶文件夹编号一般带点（"25."），但存在缺点的（"25激光测距仪"），编号部分必须能单独提出
LEAF_RE = re.compile(r"^(\d+)")


def read_ledger():
    wb = openpyxl.load_workbook(config.LEDGER_XLSX, read_only=True, data_only=True)
    ws = wb[config.LEDGER_SHEET]
    rows = list(ws.iter_rows(values_only=True))
    header = [str(v).strip() if v is not None else "" for v in rows[config.LEDGER_HEADER_ROW - 1]]
    out = []
    for i, row in enumerate(rows[config.LEDGER_HEADER_ROW:], start=config.LEDGER_HEADER_ROW + 1):
        vals = ["" if v is None else str(v).strip() for v in row]
        if not any(vals):
            continue
        rec = {header[j]: vals[j] for j in range(min(len(header), len(vals))) if header[j]}
        rec["_row"] = i
        out.append(rec)
    wb.close()
    return out


def scan_leaf_folders():
    """扫描类别文件夹下的叶文件夹，返回 {类别文件夹: {叶编号: 叶名}}。"""
    tree = {}
    for cat in sorted(os.listdir(config.FINAL_OUT_DIR)):
        cat_path = os.path.join(config.FINAL_OUT_DIR, cat)
        if not os.path.isdir(cat_path) or not LEAF_RE.match(cat):
            continue
        leaves = {}
        for leaf in os.listdir(cat_path):
            leaf_path = os.path.join(cat_path, leaf)
            m = LEAF_RE.match(leaf)
            if os.path.isdir(leaf_path) and m:
                leaves[int(m.group(1))] = leaf
        tree[cat] = leaves
    return tree


def core_name(folder_name):
    """叶文件夹名去掉编号前缀（含点）和括号里的出厂编号，得到可比对的核心名。"""
    s = re.sub(r"^\d+\s*[\.、]?", "", folder_name)
    s = re.sub(r"[（(].*?[)）]", "", s)
    return re.sub(r"\s+", "", s)


def name_similarity(a, b):
    """粗略相似度：核心名相等=3，一方包含另一方=2，有公共字符=1，否则 0。"""
    if not a or not b:
        return 0
    if a == b:
        return 3
    if a in b or b in a:
        return 2
    common = set(a) & set(b)
    if len(common) >= min(len(a), len(b)) * 0.6:
        return 1
    return 0


def parse_number(no):
    m = NUM_RE.match(no or "")
    if not m:
        return None
    return m.group(1), m.group(2).zfill(3)


def main():
    ap = argparse.ArgumentParser(description="构建编号->归档文件夹 YAML 映射")
    ap.add_argument("--out", default=config.MAPPING_YAML)
    ap.add_argument("--codes", default=config.CATEGORY_CODES_YAML, help="代码->类别文件夹 YAML")
    ap.add_argument("--check-only", action="store_true")
    args = ap.parse_args()

    code_map = load_code_map(args.codes)
    rows = read_ledger()
    tree = scan_leaf_folders()
    print("代码映射 %d 条（%s）" % (len(code_map), args.codes))
    print("台账 %d 行；目标文件夹下 %d 个类别文件夹" % (len(rows), len(tree)))

    mapping = {}
    missing_cat = {}   # 编号 -> 原因
    name_report = {"一致": 0, "相似": 0, "不一致": []}

    for r in rows:
        no = r.get(config.COL_NUMBER, "")
        parsed = parse_number(no)
        if not parsed:
            continue
        code, serial = parsed
        cat = code_map.get(code)
        name = r.get(config.COL_NAME, "")
        if not cat or cat not in tree:
            missing_cat[no] = "类型代码 %s 无对应类别文件夹" % code
            continue
        leaf = tree[cat].get(int(serial))
        if not leaf:
            missing_cat[no] = "%s 下无编号 %s 的设备文件夹" % (cat, serial)
            continue
        sim = name_similarity(core_name(leaf), re.sub(r"\s+", "", name))
        if sim >= 3:
            check = "一致"
            name_report["一致"] += 1
        elif sim >= 1:
            check = "相似"
            name_report["相似"] += 1
        else:
            check = "不一致(设备文件夹名: %s)" % leaf
            name_report["不一致"].append("%s: 台账[%s] vs 文件夹[%s]" % (no, name, leaf))
        mapping[no] = {
            "公司名称": "YL",
            "设备类型": code,
            "序号": serial,
            "设备名称": name,
            "类别文件夹": cat,
            "设备文件夹": leaf,
            "相对路径": "%s/%s" % (cat, leaf),
            "名称核对": check,
        }

    print("映射成功 %d 条；名称核对：一致 %d / 相似 %d / 不一致 %d"
          % (len(mapping), name_report["一致"], name_report["相似"], len(name_report["不一致"])))
    for line in name_report["不一致"][:15]:
        print("  [不一致]", line)
    if missing_cat:
        print("未映射 %d 条（台账有编号但找不到文件夹）：" % len(missing_cat))
        for no, why in list(missing_cat.items())[:15]:
            print("  [未映射]", no, why)

    if args.check_only:
        return

    doc = {
        "说明": "台账编号 -> 归档文件夹映射。设备类型代码与类别文件夹的对应见 category_codes.yaml（可人工修改）；"
                "叶文件夹编号 = 台账序号；括号内出厂编号仅作核对。",
        "生成依据": {
            "台账": config.LEDGER_XLSX,
            "目标文件夹": config.FINAL_OUT_DIR,
            "代码映射": args.codes,
        },
        "映射": mapping,
        "未映射": missing_cat,
    }
    with open(args.out, "w", encoding="utf-8") as f:
        yaml.safe_dump(doc, f, allow_unicode=True, sort_keys=False, width=200)
    print("映射已写出:", args.out)


if __name__ == "__main__":
    main()
