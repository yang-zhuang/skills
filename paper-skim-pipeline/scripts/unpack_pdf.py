# -*- coding: utf-8 -*-
"""unpack_pdf.py -- PDF 拆页渲染 + 逐页文本层 + 结构提取（机制脚本，不做任何判断）

用法:
    python unpack_pdf.py <source.pdf> <task_dir>

产出:
    <task_dir>/input/source.pdf          原件留档（复制）
    <task_dir>/input/pages/page-NNN.png  150 dpi 渲染
    <task_dir>/input/text/page-NNN.txt   逐页文本层
    <task_dir>/input/structure.json      章节树候选 + 图表标题清单 + 每页归属
    <task_dir>/input/abstract.txt        摘要原文（评审判"换皮"用）
    <task_dir>/meta.json                 type=uncertain, page_count, pdf_sha256
    <task_dir>/state.json                stage=classify-pending

退出码:
    0 成功; 1 前置失败（扫描版 PDF / 文件不存在）
"""
import hashlib
import json
import os
import re
import shutil
import sys

import pymupdf

MIN_CHARS_PER_PAGE = 100  # 扫描版检测阈值：平均每页文本层字符量

# 章节标题候选：阿拉伯编号（1 / 1.2 / 2.1.3）或罗马编号（I. / II.）
SECTION_RE = re.compile(
    r"^(?:(\d+(?:\.\d+){0,3})|[IVXLC]+\.)\s+([^\s].{2,98})$"
)
# 图表标题：编号后必须紧跟分隔符（Fig. 1. / Figure 2: / Table 3-），
# 否则正文引用句（"Fig.1 gives an example"）会被误报
CAPTION_RE = re.compile(r"^(Figure|Fig\.?|Table)\s*(\d+)\s*[.:\-—]\s*(.*)", re.IGNORECASE)
# IEEE 风格表格标题用罗马数字且独占一行（TABLE I / TABLE II），单独一个分支
TABLE_ROMAN_RE = re.compile(r"^TABLE\s+([IVXL]+)\s*$", re.IGNORECASE)


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def page_lines(page):
    """按栏序重建阅读顺序的行清单：双栏论文 raw get_text() 的块序是乱的（页脚/版权行
    会插进正文流），按 (栏, y) 排序后文本层与阅读体验一致。
    返回 [(text, size, y0, x0, col)]，已滤旋转行（arXiv 竖排水印等）。"""
    d = page.get_text("dict")
    width = page.rect.width
    out = []
    for blk in d["blocks"]:
        if blk.get("type") != 0:
            continue
        col = 0 if blk["bbox"][0] < width / 2 else 1
        for ln in blk["lines"]:
            if abs(ln["dir"][0] - 1) > 1e-6:  # 旋转文本（竖排水印）
                continue
            txt = "".join(sp["text"] for sp in ln["spans"]).strip()
            if not txt:
                continue
            size = round(ln["spans"][0]["size"], 1)
            out.append((txt, size, ln["bbox"][1], ln["bbox"][0], col))
    out.sort(key=lambda t: (t[4], t[2], t[3]))
    return out


def body_size(lines) -> float:
    """正文字号 = 长行（真段落，≥40 字符）里最常见的字号。"""
    from collections import Counter
    c = Counter(size for txt, size, *_ in lines if len(txt) >= 40)
    if not c:
        c = Counter(size for _, size, *_ in lines)
    return c.most_common(1)[0][0] if c else 10.0


def font_headings(lines, body: float, after_y: float = None):
    """字体大小检测标题：标题字号 > 正文+0.5（ACL/AAAI 无编号标题、编号被拆行的标题都靠这条路径）。
    after_y：仅收该 y 之后的行（首页用于跳过标题/作者区）。"""
    out = []
    for txt, size, y0, _x, _c in lines:
        if after_y is not None and y0 <= after_y:
            continue
        if size < body + 0.5 or not (2 <= len(txt) <= 100):
            continue
        out.append((txt, y0))
    return out


def split_heading(line: str):
    """拆编号：'2 Model' → ('2', 'Model')；无编号 → ('', 原文)。"""
    m = re.match(r"^(\d+(?:\.\d+){0,3})\.?\s+(.+)$", line)
    if m:
        return m.group(1), m.group(2).strip()
    return "", line


def looks_like_section(number: str, title: str) -> bool:
    """过滤表格数据行等误报：编号过大、标题以小写字母开头的不算章节候选。"""
    if number.isdigit() and int(number) > 30:
        return False
    if title[:1].islower():
        return False
    return True


def extract_abstract(page1_text: str) -> str:
    """从首页文本里切出摘要段。起点=Abstract 关键词；终点=Index Terms/Keywords/首个章节标题。"""
    lower = page1_text.lower()
    start = lower.find("abstract")
    if start < 0:
        return ""
    rest = page1_text[start:]
    # 去掉 "Abstract—"/"Abstract." 前缀本身
    m = re.match(r"abstract[\s:\-.—]*", rest, re.IGNORECASE)
    if m:
        rest = rest[m.end():]
    ends = []
    for pat in (r"index terms", r"keywords", r"\n1\s+\w", r"\nI\.?\s+[A-Z]", r"\n introduction", r"\n1 introduction"):
        mm = re.search(pat, rest, re.IGNORECASE)
        if mm:
            ends.append(mm.start())
    if ends:
        rest = rest[: min(ends)]
    return rest.strip()


ABSTRACT_MAX_CHARS = 3500  # 摘要合理上限（超过说明终点没切中，走栏序兑底）


def extract_abstract_ordered(lines, headings_y):
    """兑底：从栏序重建的首页行里切摘要——从 Abstract 行到首个标题行。"""
    start_i = None
    for i, (txt, size, y0, _x, _c) in enumerate(lines):
        if re.match(r"^abstract\b", txt, re.IGNORECASE):
            start_i = i + 1
            break
    if start_i is None:
        return ""
    parts = []
    for txt, size, y0, _x, _c in lines[start_i:]:
        if headings_y and y0 >= headings_y:
            break
        parts.append(txt)
    return " ".join(parts).strip()


def main() -> int:
    if len(sys.argv) != 3:
        print("用法: python unpack_pdf.py <source.pdf> <task_dir>")
        return 1
    src, task_dir = sys.argv[1], sys.argv[2]
    if not os.path.isfile(src):
        print(f"FAIL: 找不到 {src}")
        return 1

    doc = pymupdf.open(src)
    n = doc.page_count

    total_chars = 0
    per_page = []
    page_lines_all = []
    for i in range(n):
        lines = page_lines(doc[i])
        page_lines_all.append(lines)
        t = "\n".join(txt for txt, *_ in lines)
        per_page.append(t)
        total_chars += len(t.strip())

    if total_chars < MIN_CHARS_PER_PAGE * n * 0.5:
        print(
            f"FAIL: 扫描版 PDF（无文本层）——全文仅 {total_chars} 字符 / {n} 页，"
            f"阈值 {MIN_CHARS_PER_PAGE * n * 0.5}。v0.1 不支持扫描版，终止。"
        )
        return 1

    inp = os.path.join(task_dir, "input")
    for sub in ("pages", "text"):
        os.makedirs(os.path.join(inp, sub), exist_ok=True)

    # 渲染 + 文本层
    for i in range(n):
        pix = doc[i].get_pixmap(dpi=150)
        pix.save(os.path.join(inp, "pages", f"page-{i+1:03d}.png"))
        with open(os.path.join(inp, "text", f"page-{i+1:03d}.txt"), "w", encoding="utf-8") as f:
            f.write(per_page[i])

    # 结构提取：双源（正则编号行 + 字体大小检测）合并去重
    # 字体检测覆盖：ACL/AAAI 无编号标题、编号与标题被拆行的格式；正则保留 IEEE 罗马编号
    sections = []
    captions = []
    page_sections = {}
    in_refs = False
    seen_titles = set()

    def add_section(num: str, title: str, page_no: int):
        title = title.strip()
        key = title.lower()
        if not title or len(title) >= 100 or key in seen_titles:
            return
        # v4.1：单字母编号是子节（IEEE 的 "C. Challenges"），拼到最近的顶层章节上，
        # 否则 "C" 会被当成顶层编号（C 也是合法罗马数字 100），导航 §II.C 对不上
        if num and re.match(r"^[A-H]$", num) and sections:
            parent = sections[-1]["number"]
            if parent and "." not in parent and not re.match(r"^[A-H]$", parent):
                num = f"{parent}.{num}"
        if num and not looks_like_section(num, title):
            return
        if not num and (title[:1].islower() or title[:1].isdigit()):
            return  # 无编号标题必须首字母大写，防正文行误报
        if not title[:1].isalpha():
            return  # 标题必须以字母开头（公式碎片如 ', . . . , w(o)' 拒收）
        seen_titles.add(key)
        sections.append({"number": num, "title": title, "page": page_no})
        return num

    # 首页：字体检测只收 Abstract 行之后的（跳过标题/作者区）
    p1_lines = page_lines_all[0]
    p1_abstract_y = None
    for txt, _size, y0, _x, _c in p1_lines:
        if re.match(r"^abstract\b", txt, re.IGNORECASE):
            p1_abstract_y = y0
            break

    for i in range(n):
        page_no = i + 1
        hits = []
        for raw in per_page[i].splitlines():
            line = raw.strip()
            # References 标题行之后的正则候选一律不收（参考文献里作者缩写 X. Huang 会误判成罗马数字章节）
            if re.match(r"^references\b", line, re.IGNORECASE) and len(line) < 30:
                in_refs = True
            if in_refs:
                continue
            ms = SECTION_RE.match(line)
            if ms:
                num = ms.group(1) or line.split(".")[0]
                title = ms.group(2).strip()
                if len(title) < 100 and looks_like_section(num, title):
                    real = add_section(num, title, page_no) or num
                    hits.append(f"{real} {title}")
            mc = CAPTION_RE.match(line)
            if mc:
                captions.append(
                    {"kind": mc.group(1).lower().rstrip("."), "number": int(mc.group(2)),
                     "page": page_no, "text": line[:200]}
                )
                continue
            mt = TABLE_ROMAN_RE.match(line)
            if mt:
                captions.append(
                    {"kind": "table-roman", "number": mt.group(1), "page": page_no,
                     "text": line[:200]}
                )
        # 字体检测源（每页独立算正文字号；标题字号 > 正文+0.5）
        bs = body_size(page_lines_all[i])
        after = p1_abstract_y if i == 0 else None
        for txt, _y in font_headings(page_lines_all[i], bs, after):
            num, title = split_heading(txt)
            if in_refs and not re.match(r"^references\b", txt, re.IGNORECASE):
                continue  # References 之后字体源也停（除 References 自身）
            before = len(sections)
            real = add_section(num, title, page_no)
            if len(sections) > before:
                hits.append((real + " " if real else "") + title)
        if hits:
            page_sections[str(page_no)] = hits

    abstract = extract_abstract(per_page[0])
    if not abstract or len(abstract) > ABSTRACT_MAX_CHARS:
        # 兜底：栏序行切（Abstract 行 → 首个字体检测标题行）
        bs1 = body_size(page_lines_all[0])
        font_y = [y for txt, sz, y, _x, _c in page_lines_all[0]
                  if sz >= bs1 + 0.5 and 2 <= len(txt) <= 100]
        fallback_y = min((y for y in font_y if y > (p1_abstract_y or 0)), default=None)
        abstract = extract_abstract_ordered(page_lines_all[0], fallback_y)

    structure = {
        "page_count": n,
        "sections": sections,
        "captions": captions,
        "page_sections": page_sections,
        "note": "sections 为双源候选（正则编号行 + 字体大小检测），number 可能为空（无编号格式）；"
                "可能漏/误报，角色判定以页面实际内容为准",
    }
    with open(os.path.join(inp, "structure.json"), "w", encoding="utf-8") as f:
        json.dump(structure, f, ensure_ascii=False, indent=2)
    with open(os.path.join(inp, "abstract.txt"), "w", encoding="utf-8") as f:
        f.write(abstract)
    shutil.copyfile(src, os.path.join(inp, "source.pdf"))

    # 取源信息：fetch_pdf.py 会在 PDF 旁边落 <stem>.meta.json，这里自动并进来。
    # 手抄 arxiv_version 是"版本写错"的主要来源，能自动就别让人抄。
    meta = {"type": "uncertain", "depth": "skim", "page_count": n,
            "pdf_sha256": sha256_file(src)}
    side = os.path.splitext(src)[0] + ".meta.json"
    if os.path.isfile(side):
        try:
            with open(side, encoding="utf-8") as f:
                got = json.load(f)
            src_sha = got.get("pdf_sha256")
            if src_sha and src_sha != meta["pdf_sha256"]:
                # 侧车与本次要拆的文件不是同一份字节——来源字段一律不信。
                # （sha256 不能标识版本，但能标识"是不是同一份文件"，正好用在这里）
                print(f"  [warn] 侧车 sha256 与实际文件不符（{src_sha[:16]} vs "
                      f"{meta['pdf_sha256'][:16]}），忽略其来源字段")
            else:
                for k in ("arxiv_id", "arxiv_version", "source_url"):
                    if got.get(k):
                        meta[k] = got[k]
                if meta.get("arxiv_version"):
                    print(f"  取源: {meta.get('arxiv_id','?')} {meta['arxiv_version']}"
                          f"（来自 {os.path.basename(side)}）")
        except Exception as e:
            print(f"  [warn] 侧车 {os.path.basename(side)} 读不了（{e}），跳过取源信息")
    with open(os.path.join(task_dir, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    with open(os.path.join(task_dir, "state.json"), "w", encoding="utf-8") as f:
        json.dump({"stage": "classify-pending"}, f, ensure_ascii=False, indent=2)

    # 方针快照：从本脚本所在包根复制（不依赖调用时的工作目录）
    skill_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    policy_src = os.path.join(skill_root, "references", "skim-policy.md")
    policy_dir = os.path.join(task_dir, "policy")
    os.makedirs(policy_dir, exist_ok=True)
    shutil.copyfile(policy_src, os.path.join(policy_dir, "skim-policy.md"))

    print(f"OK: {n} 页，文本层 {total_chars} 字符，章节候选 {len(sections)} 条，"
          f"图表标题 {len(captions)} 条，摘要 {len(abstract)} 字符")
    print(f"OK: 任务包就绪 {task_dir}，state=classify-pending（含方针快照）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
