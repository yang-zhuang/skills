# -*- coding: utf-8 -*-
"""crop_figures.py -- 按 selector 标的 bbox 裁图 + 确定性测量（机制脚本，v2 测量员）

职责边界（v1.7 起）：本脚本只做确定性操作——裁图落盘、量面积/正文覆盖/字号分布、
查图注位置；**语义裁决（这张裁图好不好）归裁图验收 agent**（看 PNG 成品判
ok/suspect，产出 input/crop-review.yaml）。历史上基于文本块几何的硬裁决
（面积阈值/覆盖阈值判 SUSPECT）已废弃——PyMuPDF 文本块切分是启发式的
（图内标签与图注合并、图注续行不以 Figure N 开头），几何启发式判语义必然误判。

用法:
    python crop_figures.py <task_dir>

输入:
    <task_dir>/input/selection.yaml  的 figures 列表:
      - id: fig-001
        page: 3                        # 1 起算
        bbox: [x0, y0, x1, y1]         # 归一化坐标（相对整页）；null = 整页兜底
        caption_hint: "Figure 2: ..."  # 图注原文开头（测量项）

产出:
    <task_dir>/input/assets/fig-NNN.png      200 dpi 裁剪图
    <task_dir>/input/figures-manifest.json   每图 {id,page,bbox,status,checks,...}
                                             checks 含确定性测量：area_ratio /
                                             body_text_overlap_ratio / contains_table /
                                             caption_found / advisory（超出参考阈值的提示，
                                             供验收 agent 参考，不改变 status）

退出码:
    0 裁图与测量完成（语义裁决交验收 agent）
    2 机械错误（页码越界/坐标非法）——这类无需看图即可判定，直接打回 selector
"""
import json
import os
import sys

import pymupdf
import yaml

AREA_MIN, AREA_MAX = 0.05, 0.90      # 参考阈值（仅进 advisory 提示，不裁决）
TEXT_OVERLAP_MAX = 0.30              # 参考阈值（仅进 advisory 提示，不裁决）
CAPTION_SEARCH_MARGIN = 0.10         # 图注搜索时 bbox 外扩比例

CAPTION_PREFIX_RE = None  # 延迟编译


def is_caption_text(text: str) -> bool:
    import re
    return bool(re.match(r"^\s*(figure|fig\.?|table)\s*\d+", text, re.IGNORECASE))


def norm_rect(bbox):
    return [max(0.0, float(bbox[0])), max(0.0, float(bbox[1])),
            min(1.0, float(bbox[2])), min(1.0, float(bbox[3]))]


def main() -> int:
    if len(sys.argv) != 2:
        print("用法: python crop_figures.py <task_dir>")
        return 1
    task_dir = sys.argv[1]
    sel_path = os.path.join(task_dir, "input", "selection.yaml")
    if not os.path.isfile(sel_path):
        print(f"FAIL: 缺少 {sel_path}")
        return 1
    with open(sel_path, encoding="utf-8") as f:
        selection = yaml.safe_load(f)
    figures = selection.get("figures") or []

    doc = pymupdf.open(os.path.join(task_dir, "input", "source.pdf"))
    n = doc.page_count

    assets_dir = os.path.join(task_dir, "input", "assets")
    os.makedirs(assets_dir, exist_ok=True)

    manifest = []
    any_suspect = False

    for fig in figures:
        fid = str(fig.get("id", "fig-???"))
        page_no = int(fig.get("page", 0))
        bbox = fig.get("bbox")
        hint = str(fig.get("caption_hint", "") or "")
        entry = {"id": fid, "page": page_no, "bbox": bbox,
                 "caption_hint": hint, "checks": {}, "status": "ok"}

        if not (1 <= page_no <= n):
            entry["status"] = "suspect"
            entry["checks"]["page"] = f"页码 {page_no} 超出范围 1..{n}"
            manifest.append(entry)
            any_suspect = True
            continue

        page = doc[page_no - 1]
        pw, ph = page.rect.width, page.rect.height

        if bbox is None:
            # 整页兜底
            out = os.path.join(assets_dir, f"{fid}.png")
            page.get_pixmap(dpi=150).save(out)
            entry["status"] = "fallback"
            entry["checks"]["fallback"] = "bbox=null，整页插图（宁整页勿错裁）"
            entry["file"] = f"assets/{fid}.png"  # 整页兜底同样登记 file，供 verify_assets 引用匹配
            manifest.append(entry)
            continue

        x0, y0, x1, y1 = norm_rect(bbox)
        if x1 <= x0 or y1 <= y0:
            entry["status"] = "suspect"
            entry["checks"]["bbox"] = f"坐标非法 {bbox}"
            manifest.append(entry)
            any_suspect = True
            continue

        # bbox 是否罩住一张真实表格（表格主体在 bbox 内）——罩住则豁免面积下限：
        # 小型真表格（如 5 行对照表）面积占比天然低于通用下限，不是标错
        # （注意：必须先于面积检查计算，否则会用上一图残留的旧值）
        table_rects = []
        try:
            for t in page.find_tables():
                table_rects.append(t.bbox)
        except Exception:
            pass  # 表格识别失败时退化为不豁免，靠 bbox 标注准确性

        contains_table = False
        bx_probe = pymupdf.Rect(x0 * pw, y0 * ph, x1 * pw, y1 * ph)
        for tr in table_rects:
            trr = pymupdf.Rect(tr)
            inter = trr & bx_probe
            if not inter.is_empty and (inter.width * inter.height) / max(1e-6, trr.width * trr.height) > 0.5:
                contains_table = True
                break

        area = (x1 - x0) * (y1 - y0)
        entry["checks"]["area_ratio"] = round(area, 4)
        entry["checks"]["contains_table"] = contains_table
        advisory = []
        if area < AREA_MIN or area > AREA_MAX:
            advisory.append(
                f"面积占比 {area:.2%} 超出参考区间 [{AREA_MIN:.0%},{AREA_MAX:.0%}]"
                + ("（bbox 内检测到真实表格，小型真表格面积天然偏低）" if contains_table else ""))

        # 正文文本块相交测量：图注块不算；表格区域不算；字号小于正文众数的块
        # 豁免（图内标签/图注续行——PyMuPDF 会把图内标签与图注合并成块，且图注
        # 续行块不以 "Figure N" 开头，靠 is_caption_text 豁免不了；实测本文正文
        # 10pt、图注 9pt、图内标签 5–7pt）。测量值供验收 agent 参考，不作裁决

        def page_modal_font_size(p) -> float:
            from collections import Counter
            sizes = Counter()
            for blk in p.get_text("dict")["blocks"]:
                if blk["type"] != 0:
                    continue
                for line in blk["lines"]:
                    for sp in line["spans"]:
                        if sp["text"].strip():
                            sizes[round(sp["size"], 1)] += len(sp["text"])
            return sizes.most_common(1)[0][0] if sizes else 0.0

        modal_size = page_modal_font_size(page)

        def inside_table(rect) -> bool:
            cx = (rect.x0 + rect.x1) / 2
            cy = (rect.y0 + rect.y1) / 2
            return any(tr[0] <= cx <= tr[2] and tr[1] <= cy <= tr[3] for tr in table_rects)

        def block_max_font_size(rect) -> float:
            max_size = 0.0
            for blk2 in page.get_text("dict")["blocks"]:
                if blk2["type"] != 0:
                    continue
                r2 = pymupdf.Rect(blk2["bbox"])
                if not (r2 & rect).is_empty or r2.intersects(rect):
                    for line in blk2["lines"]:
                        for sp in line["spans"]:
                            if sp["text"].strip():
                                max_size = max(max_size, sp["size"])
            return max_size

        text_overlap = 0.0
        bx = pymupdf.Rect(x0 * pw, y0 * ph, x1 * pw, y1 * ph)
        for blk in page.get_text("blocks"):
            bx0, by0, bx1, by1, btxt = blk[0], blk[1], blk[2], blk[3], blk[4]
            if not btxt.strip() or is_caption_text(btxt):
                continue
            r = pymupdf.Rect(bx0, by0, bx1, by1)
            if inside_table(r):
                continue
            if block_max_font_size(r) < modal_size - 0.5:
                continue  # 图内标签/图注续行：字号小于正文众数，豁免
            inter = r & bx
            if not inter.is_empty:
                text_overlap += (inter.width * inter.height)
        entry["checks"]["body_text_overlap_ratio"] = round(
            text_overlap / max(1e-6, bx.width * bx.height), 4)
        if entry["checks"]["body_text_overlap_ratio"] > TEXT_OVERLAP_MAX:
            advisory.append(
                f"正文文本块覆盖 {entry['checks']['body_text_overlap_ratio']:.0%} "
                f"> {TEXT_OVERLAP_MAX:.0%}（若裁图确含大段正文则应重标）")
        entry["checks"]["advisory"] = advisory

        # 图注测量：bbox 外扩后应能找到 caption_hint 开头（供验收 agent 参考）
        if hint:
            mx = CAPTION_SEARCH_MARGIN * pw
            my = CAPTION_SEARCH_MARGIN * ph
            zone = pymupdf.Rect(max(0, x0 * pw - mx), max(0, y0 * ph - my),
                                min(pw, x1 * pw + mx), min(ph, y1 * ph + my))
            zone_text = page.get_text(clip=zone)
            head = hint[:30].strip()
            entry["checks"]["caption_found"] = head.lower() in zone_text.lower()

        # 裁图（200 dpi，clip 用 PDF 坐标）
        out = os.path.join(assets_dir, f"{fid}.png")
        page.get_pixmap(dpi=200, clip=pymupdf.Rect(x0 * pw, y0 * ph, x1 * pw, y1 * ph)).save(out)
        entry["file"] = f"assets/{fid}.png"
        manifest.append(entry)
        if entry["status"] == "suspect":
            any_suspect = True

    man_path = os.path.join(task_dir, "input", "figures-manifest.json")
    with open(man_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)

    n_ok = sum(1 for m in manifest if m["status"] == "ok")
    n_fb = sum(1 for m in manifest if m["status"] == "fallback")
    n_sp = sum(1 for m in manifest if m["status"] == "suspect")
    print(f"OK: manifest 写入 {man_path}（ok={n_ok} fallback={n_fb} suspect={n_sp}）")
    if any_suspect:
        for m in manifest:
            if m["status"] == "suspect":
                print(f"SUSPECT {m['id']}: {m['checks']}")
        print("RESULT: 机械错误，打回 selector 重标")
        return 2
    for m in manifest:
        if m["checks"].get("advisory"):
            print(f"ADVISORY {m['id']}: {m['checks']['advisory']}")
    print("RESULT: 裁图与测量完成，语义裁决交裁图验收 agent（看 PNG 成品，产 input/crop-review.yaml）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
