# -*- coding: utf-8 -*-
"""verify_structure.py -- 粗读稿硬性格式校验（机制脚本）

用法:
    python verify_structure.py <task_dir> <md_file>

校验项（任一 FAIL 即非零退出，逐条列出）:
  1. 必选块齐全且顺序正确：## 这篇论文在干嘛 / ## 方法白话讲解 / ## 主结果 / ## 逐节导航
     （## 概念小注 可选，在主结果之后；## 逐节导航 必须在最后——v1.2 契约）
  2. 开篇块：必须含速览卡（三行表，第一列 问题/思路/结果）；页码标注 (p.N) 在页数范围内；
     卡片外叙述单句 ≤120 字符且 ≤2 句
  3. 逐节导航：每行以 §<编号> 开头（编号必须在 structure.json 里真实存在）或以章节标题开头
     （无编号格式，标题必须在 structure.json 里真实存在，防编造）；含 **读**/**跳**/**选** 标记；
     允许一条汇总“跳”行（含多个章节名）
  4. v3.0 段落墙硬校验（单一真值源）：直接调 build_doc.render() 拿真实渲染段落清单，
     不再自己模拟拼接——检测对象 = 用户看到的 HTML <p>。FAIL 条件：
     a) 段落 >250 字符；b) 段落含 ≥2 个角色动作（定义/走例/Finding/警示/反例/类比…）但无显式角色标签。
     豁免：开篇块卡片外叙述、图注/表注、概念小注的线性叙述由 draft 规则约束（见 draft.md）。
  5. v3.1 章节堆积硬校验：h3/h4 直接下属 >12 行或 >800 字符 FAIL。
  6. v3.2 survey 基石清单硬校验：表头五列、年份格式与 (p.N [n]) 出处、
     “怎么做的”列讲机制不堆成绩数字、按年份倒序（新→旧）。
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_doc  # v3.0：复用渲染器做段落硬校验（单一真值源，杜绝两套拼接逻辑分叉）

BLOCKS_REQUIRED = ["这篇论文在干嘛", "方法白话讲解", "主结果", "逐节导航"]
BLOCK_OPTIONAL = ["概念小注"]
SENT_MAX = 120
NAV_LINE_MAX = 180  # 合并"跳"行（多个章节名一行）天然更长，定标自 task-002 实跑
PARA_MAX = 250      # v3.0：段落硬上限（原 v1.5 WARN 升 FAIL）——检测对象为真实渲染 <p>
# v3.0 角色标签词表：段首显式声明在干嘛；一段出现 ≥2 个不同角色 = 多模块拼接 = FAIL。
# 这是 draft 规则钦定的契约词表（不是 v2.1 那种"信号词猜测"），agent 写时自报、机检验声明。
ROLE_WORDS = ("定义", "走例", "Finding", "警示", "反例", "类比", "机制",
              "特征风险", "分界线", "好类比", "总结")
ROLE_TAG_RE = re.compile(r"\*{0,2}(" + "|".join(ROLE_WORDS) + r")\*{0,2}\s*[：:]")
# v3.1 章节堆积硬阈值：h3/h4 直接下属内容超过任一阈值 → FAIL 要求拆小节。
# 定标自 task-005 实测：主框架 49 行/3361 字符、量尺 18/1169、B0 14/1155 超限；
# 九个组件 11/713、基石清单 11/720、立场 7/662 正常——阈值 12/800 恰好分开。
SECTION_MAX_LINES = 12
SECTION_MAX_CHARS = 800

# v2.1 derive 档（meta.depth = derive，替代原文型产物）：
# 语料实测推导段常 300–500 字、单个推导节 h3 下常 20+ 行，用 skim 阈值会把长处判成 must-fix。
# 依据：corpus/align/*.md 三篇逐节对齐 + PIPELINE-OPS.md §5。
DERIVE_PARA_MAX = 400
DERIVE_SECTION_MAX_LINES = 32
DERIVE_SECTION_MAX_CHARS = 2400
DERIVE_MIN_BLOCKS = 3        # 目标 / 破局 / 闭环 三拍
DERIVE_MIN_PAGE_REFS = 3     # 页码溯源不因档位放宽
DERIVE_BLOCK_MIN_CHARS = 200  # 每拍至少要写出东西，防空标题
# 32/2400 的定标依据（2026-12-03 实测语料按 ## / ### 切块）：
#   YaRN  17 块 行中位 18 / 字符中位 493 / p90 1297 / max 1731
#   RoFormer 21 块 行中位 16 / 字符中位 619 / p90 1536 / max 2454
# 取 p90 之上、max 之下：覆盖常规推导节，真正堆到 36 行才要求拆 h4。
# skim 档仍是 12/800（定标自 task-005 skim 稿），两档不共用阈值。

HEAD_RE = re.compile(r"^##\s+(.+?)\s*$")
PAGE_REF_RE = re.compile(r"\(p\.(\d+)\)")
NAV_RE = re.compile(r"^§")
HEAD_ANY_RE = re.compile(r"^#{1,3}\s+")
SKIP_PREFIX = ("#", "|", "![", "- ", "* ")
NUM_LIST_RE = re.compile(r"^\d+\.\s")


def check_rendered_paragraphs(text: str, md_dir: str, task_dir: str,
                              para_max: int = PARA_MAX,
                              require_role_tag: bool = True) -> list:
    """v3.0 单一真值源：直接调用 build_doc.render() 拿真实渲染段落清单，
    检测对象 = 用户看到的 HTML <p>，不再自己模拟拼接（杜绝 v1.x 两套逻辑分叉）。

    返回错误列表。FAIL 条件：
      a) 段落 > para_max 字符（段落墙，含"短拼接"——因为检测的是真实拼接后的 <p>）；
      b) 一段内出现 ≥2 个不同的角色标签（定义/走例/Finding/警示…）——一段只能干一件事；
      c) 段长 > 120 字符且未以显式角色标签开头（v3.0 一段一角色契约：
         长段必须自报在干嘛，读者扫一眼就知道这段是哪类内容；短段叙述不强求）。
    豁免：开篇块 / 逐节导航 / 图注表注（规则 10 明文允许的注解层形态）。

    v2.1 derive 档：para_max=400，require_role_tag=False（推导段是连续叙述，
    强制每段自报角色会把"步骤1→步骤2"打断成机检产物；一段一主题仍然要求）。
    """
    report = {"paragraphs": [], "sections": []}
    build_doc.render(text, task_dir, md_dir, report=report)

    # 定位豁免行号区间（按 ## 块标题切）
    exempt_ranges = []
    lines = text.splitlines()
    cur = None
    for i, l in enumerate(lines, start=1):
        m = HEAD_RE.match(l)
        if m:
            name = m.group(1).strip()
            if cur and cur[0] in ("这篇论文在干嘛", "逐节导航"):
                exempt_ranges.append((cur[1], i - 1))
            cur = (name, i + 1)
    if cur and cur[0] in ("这篇论文在干嘛", "逐节导航"):
        exempt_ranges.append((cur[1], len(lines)))

    errors = []
    for p in report["paragraphs"]:
        lineno, n, snippet = p["line"], p["chars"], p["text"]
        if any(a <= lineno <= b for a, b in exempt_ranges):
            continue
        if snippet.startswith(("图注", "表注")):
            continue
        if n > para_max:
            errors.append(f"L{lineno} 段落墙：渲染后 {n} 字符 > {para_max}，"
                          f"按一段一角色拆段 → {snippet[:40]}...")
            continue
        roles = set(ROLE_TAG_RE.findall(snippet))
        if len(roles) >= 2:
            errors.append(f"L{lineno} 一段多角色（{', '.join(roles)}）："
                          f"一段只能干一件事，拆段 → {snippet[:40]}...")
        if require_role_tag and n > 120 and not roles and p["role"] is None:
            errors.append(f"L{lineno} 长段（{n} 字符）无角色标签："
                          f"段首写明 **定义**/**走例**/**Finding**/**警示** 等 → {snippet[:40]}...")
    return errors


def check_section_bulk(text: str, md_dir: str, task_dir: str,
                       max_lines: int = SECTION_MAX_LINES,
                       max_chars: int = SECTION_MAX_CHARS) -> list:
    """v3.1 章节堆积硬校验（单一真值源同 v3.0）：读 build_doc.render 产出的
    sections 统计，h3/h4 直接下属内容超阈值即 FAIL，要求拆成 h4 小节。
    h2 是块容器不查（逐节导航 39 项本来就该整块，行动清单特例）。
    """
    report = {"paragraphs": [], "sections": []}
    build_doc.render(text, task_dir, md_dir, report=report)
    errors = []
    for s in report.get("sections", []):
        if s["level"] < 3:
            continue
        if s["lines"] > max_lines or s["chars"] > max_chars:
            errors.append(
                f"L{s['line']} 章节堆积：{s['title'][:26]} "
                f"直接下属 {s['lines']} 行 / {s['chars']} 字符 "
                f"（上限 {max_lines} 行 / {max_chars} 字符）→ "
                f"拆成 #### 小节，每节一个主题、节内按角色选格式"
            )
    return errors


FOUNDATION_HEADING = "基石粗读档清单"
FOUNDATION_COLS = ["基石论文", "年份", "出处", "怎么做的", "独立粗读档"]
YEAR_RE = re.compile(r"^\d{4}$")
YEAR_REF_RE = re.compile(r"\(p\.\d+\s*\[\d+\]\)")
PCT_RE = re.compile(r"\d+(?:\.\d+)?\s*%")


def check_survey_foundations(text: str, meta: dict) -> list:
    """v3.2 survey 基石清单硬校验（读者诉求：看时间.new + 看怎么做）。
    仅 meta.type == survey 且稿内含基石清单块时启用；method 类不受影响。
    校验：①表头五列逐字一致；②年份格式 YYYY 或 原文未标；
    ③出处列含正文定位 (p.N) + 年份来源 (p.N [n])；
    ④"怎么做的"列非空且不含成绩百分比；⑤按年份倒序（新→旧）。
    """
    if meta.get("type") != "survey":
        return []
    lines = text.splitlines()
    start = None
    for i, l in enumerate(lines):
        if re.match(r"^##\s+" + FOUNDATION_HEADING + r"(?:（.*?）|\s*)$", l.strip()):
            start = i
            break
    if start is None:
        return []  # 无基石可省（draft 输出契约允许）
    errors = []
    header, hi = None, None
    for i in range(start + 1, len(lines)):
        l = lines[i].strip()
        if l.startswith("#"):
            break
        if (l.startswith("|") and i + 1 < len(lines)
                and re.match(r"^\|[\s:|-]+\|?$", lines[i + 1].strip())):
            header = [c.strip() for c in l.strip("|").split("|")]
            hi = i
            break
    if header is None:
        return [f"L{start + 1} {FOUNDATION_HEADING} 缺表格（表头五列）"]
    if header != FOUNDATION_COLS:
        errors.append(f"L{hi + 1} 基石清单表头错误：{header} → 应为 {FOUNDATION_COLS}")
    years = []
    for i in range(hi + 2, len(lines)):
        l = lines[i].strip()
        if l.startswith("#"):
            break
        if not l.startswith("|"):
            continue
        cells = [c.strip() for c in l.strip("|").split("|")]
        if len(cells) != len(header):
            errors.append(f"L{i + 1} 基石清单行列数 {len(cells)} ≠ 表头 {len(header)}")
            continue
        name, year, ref, how = cells[0], cells[1], cells[2], cells[3]
        if not YEAR_RE.match(year) and year != "原文未标":
            errors.append(f"L{i + 1} 基石年份格式错误：{year}（应为 YYYY 或 原文未标）")
        if not re.search(r"\(p\.\d+\)", ref):
            errors.append(f"L{i + 1} 基石 {name} 出处列缺正文定位 (p.N)")
        if year != "原文未标" and not YEAR_REF_RE.search(ref):
            errors.append(f"L{i + 1} 基石 {name} 年份缺 References 出处 (p.N [n])")
        if not how or PCT_RE.search(how):
            errors.append(f"L{i + 1} 基石 {name} 的“怎么做的”列为空或含成绩百分比（应讲机制）")
        years.append(year)
    nums = [int(y) for y in years if YEAR_RE.match(y)]
    if nums != sorted(nums, reverse=True):
        errors.append(f"基石清单未按年份倒序（新→旧）：{years}")
    return errors


def main() -> int:
    if len(sys.argv) != 3:
        print("用法: python verify_structure.py <task_dir> <md_file>")
        return 1
    task_dir, md_path = sys.argv[1], sys.argv[2]
    if not os.path.isfile(md_path):
        print(f"FAIL: 找不到 {md_path}")
        return 1

    with open(md_path, encoding="utf-8") as f:
        text = f.read()
    with open(os.path.join(task_dir, "meta.json"), encoding="utf-8") as f:
        meta = json.load(f)
    page_count = int(meta.get("page_count", 0))
    depth = meta.get("depth", "skim")
    derive = depth == "derive"

    errors = []

    # 1. 块结构（derive 档不套四个固定块，改查三拍，见下方）
    lines = text.splitlines()
    heads = [(i, HEAD_RE.match(l)) for i, l in enumerate(lines)]
    found = [(m.group(1).strip()) for _, m in heads if m]
    order = []
    for name in found:
        if name in BLOCKS_REQUIRED or name in BLOCK_OPTIONAL:
            order.append(name)
    if not derive:
        for name in BLOCKS_REQUIRED:
            if name not in order:
                errors.append(f"缺必选块：## {name}")
        # 顺序校验（按 BLOCKS_REQUIRED 的顺序出现）
        idx = -1
        for name in BLOCKS_REQUIRED:
            if name in order:
                pos = order.index(name)
                if pos < idx:
                    errors.append(f"块顺序错误：## {name} 出现在前一必选块之前")
                    break
                idx = pos
        if "逐节导航" in order and order[-1] != "逐节导航":
            errors.append("## 逐节导航 必须放在最后（v1.2 契约：只想看懂思路的读者不读它）")
        if "概念小注" in order and "逐节导航" in order and order.index("概念小注") > order.index("逐节导航"):
            errors.append("可选块 ## 概念小注 必须在 ## 逐节导航 之前")

    # 按块切内容
    def block_body(name: str) -> list:
        out, grab = [], False
        for l in lines:
            m = HEAD_RE.match(l)
            if m:
                grab = m.group(1).strip() == name
                continue
            if grab:
                out.append(l)
        return out

    # 1b. derive 档：块序自由，但三拍必须在且每拍写实、页码要在
    if derive:
        if len(found) < DERIVE_MIN_BLOCKS:
            errors.append(f"derive 档二级块过少（现 {len(found)} 个，至少 {DERIVE_MIN_BLOCKS} 个）："
                          f"骨架可自由搭，但 目标 / 关键破局 / 闭环 三拍不可省")
        for name in found:
            body = re.sub(r"\s", "", "\n".join(block_body(name)))
            if len(body) < DERIVE_BLOCK_MIN_CHARS:
                errors.append(f"derive 档空壳块 ## {name}（{len(body)} 字符 < {DERIVE_BLOCK_MIN_CHARS}）")
        refs = [int(m.group(1)) for m in PAGE_REF_RE.finditer(text)]
        if len(refs) < DERIVE_MIN_PAGE_REFS:
            errors.append(f"derive 档页码溯源不足：全文 {len(refs)} 处 (p.N)，至少 {DERIVE_MIN_PAGE_REFS} 处"
                          f"（推导每一步、每个数字都要能回原文位置）")
        bad = sorted({p for p in refs if not (1 <= p <= page_count)})
        if bad:
            errors.append(f"页码超出范围 1..{page_count}：{bad[:6]}")

    # 2. 开篇块（速览卡 v1.4）
    opening_lines = block_body("这篇论文在干嘛")
    opening = "\n".join(opening_lines)
    if derive:
        pass  # derive 档无速览卡契约：讲清目标即可，不要求三行表
    elif not opening.strip():
        errors.append("开篇段为空")
    else:
        # 速览卡检查：必须存在三行表，第一列分别为 问题/思路/结果
        card_rows = [
            l for l in opening_lines
            if l.strip().startswith("|") and re.match(r"^\|\s*\*{0,2}(问题|思路|结果)\*{0,2}\s*\|", l.strip())
        ]
        labels = [re.match(r"^\|\s*\*{0,2}(\S+?)\*{0,2}\s*\|", l.strip()).group(1) for l in card_rows]
        for want in ("问题", "思路", "结果"):
            if want not in labels:
                errors.append(f"开篇块缺速览卡行：{want}（三行表，第一列 问题/思路/结果）")
        # 卡片行不计入句长检查；只查卡外叙述行
        prose = "\n".join(l for l in opening_lines if not l.strip().startswith("|"))
        prose_sentences = [s.strip() for s in re.split(r"[。！？]", prose) if s.strip()]
        if len(prose_sentences) > 2:
            errors.append(f"开篇块卡片外叙述超过 2 句（现 {len(prose_sentences)} 句，速览卡即内容，不另起段落复述）")
        for m in PAGE_REF_RE.finditer(opening):
            p = int(m.group(1))
            if not (1 <= p <= page_count):
                errors.append(f"开篇段页码 (p.{p}) 超出范围 1..{page_count}")
        if "(p." in opening and not PAGE_REF_RE.search(opening):
            errors.append("开篇段页码格式错误（应为 (p.N)）")
        for s in prose_sentences:
            if len(s) > SENT_MAX:
                errors.append(f"开篇块叙述单句超长（{len(s)} > {SENT_MAX}）：{s[:40]}...")

    # 3. 逐节导航（锚点必须真实存在于 structure.json，防编造章节）
    with open(os.path.join(task_dir, "input", "structure.json"), encoding="utf-8") as f:
        structure = json.load(f)
    sec_numbers = {s.get("number", "") for s in structure.get("sections", []) if s.get("number")}
    sec_titles = {s.get("title", "").strip().lower() for s in structure.get("sections", []) if s.get("title")}

    def valid_nav_anchor(stripped: str) -> bool:
        """v4.1：编号匹配失败必须回退标题匹配。

        实跑依据（task-001）：IEEE 子节 "C. Challenges" 被 unpack 的罗马数字正则当成
        顶层编号 C，structure.json 里没有 "II.C"，稿子写 §II.C 就被误杀 12 处。
        标题本来就在 structure.json 里，编号对不上不代表章节是编造的。
        """
        m = re.match(r"^§\s*([A-Za-z0-9.]+)", stripped)
        if m:
            num = m.group(1).rstrip(".")
            if num in sec_numbers:
                return True
            # 子节编号（III.A）只需父章（III）真实存在：structure.json 的结构提取本就会漏
            # 子节（note 已声明"可能漏/误报"），拿漏检当"编造"会误杀
            if num.split(".")[0] in sec_numbers:
                return True
        plain = stripped.lower().lstrip("*-·• ").strip("* ")
        plain = re.sub(r"^§\s*[a-z0-9.]+\s*", "", plain)  # 剥掉 "§II.C " 前缀再比标题
        for t in sec_titles:
            if t and plain.startswith(t):
                return True
        return False

    nav = [l.strip() for l in block_body("逐节导航") if l.strip()]
    if not nav and not derive:
        errors.append("逐节导航为空")
    unnumbered_ok = re.compile(r"^(references|appendix)", re.IGNORECASE)
    for l in nav:
        stripped = re.sub(r"^[-*]\s+", "", l)  # 列表符号无害，剥去后检查锚点
        if not (valid_nav_anchor(stripped) or unnumbered_ok.match(stripped)):
            errors.append(f"导航行锚点不存在于 structure.json（§编号或章节标题）：{l[:50]}")
        if not re.search(r"\*\*(读|跳|选)\*\*", l):
            errors.append(f"导航行缺 **读**/**跳**/**选** 标记：{l[:50]}")
        if len(l) > NAV_LINE_MAX:
            errors.append(f"导航行超长（{len(l)} > {NAV_LINE_MAX}）：{l[:50]}...")

    # v3.0：段落墙硬校验（读真实渲染段落，不再是 WARN）
    if derive:
        writing = check_rendered_paragraphs(
            text, os.path.dirname(os.path.abspath(md_path)), task_dir,
            para_max=DERIVE_PARA_MAX, require_role_tag=False)
        writing += check_section_bulk(
            text, os.path.dirname(os.path.abspath(md_path)), task_dir,
            max_lines=DERIVE_SECTION_MAX_LINES, max_chars=DERIVE_SECTION_MAX_CHARS)
    else:
        writing = check_rendered_paragraphs(text, os.path.dirname(os.path.abspath(md_path)), task_dir)
        # v3.1：章节堆积硬校验（同一份渲染报告，h3/h4 超阈值拆小节）
        writing += check_section_bulk(text, os.path.dirname(os.path.abspath(md_path)), task_dir)
    # 历史稿豁免：meta.contract_at_writing 标注了写作时的契约版本（v3.0 之前没有角色标签/
    # 章节体量契约）→ 这两类降 WARN 并标注，其余（块结构/页码/锚点/基石）照旧 FAIL。
    # 不写这个字段 = 按现行契约判，不给默认豁免。
    legacy = []
    if meta.get("contract_at_writing"):
        legacy = [e for e in writing if "长段" in e or "章节堆积" in e]
        writing = [e for e in writing if e not in legacy]
    errors.extend(writing)
    # v3.2：survey 基石清单（年份出处 + 机制优先 + 倒序）
    errors.extend(check_survey_foundations(text, meta))

    if legacy:
        ver = meta["contract_at_writing"]
        print(f"WARN: 历史契约 {ver} 共 {len(legacy)} 项写法差异（不返工，不影响块结构/页码/锚点判定）：")
        for w in legacy[:3]:
            print(f"  - {w[:72]}")
        if len(legacy) > 3:
            print(f"  ... 其余 {len(legacy) - 3} 项同类")
    if errors:
        print(f"FAIL: {len(errors)} 处格式问题：")
        for e in errors:
            print(f"  - {e}")
        print("RESULT: 打回重出")
        return 1
    extra = " / survey 基石年份与机制" if meta.get("type") == "survey" else ""
    tail = f"，历史契约豁免 {len(legacy)} 项写法差异" if legacy else ""
    if derive:
        print(f"OK: derive 档 三拍块+实心度 / 页码溯源 / 可选导航锚点 / 段落墙 {DERIVE_PARA_MAX} "
              f"/ 章节体量 {DERIVE_SECTION_MAX_LINES}行·{DERIVE_SECTION_MAX_CHARS}字{extra} "
              f"全部通过（{page_count} 页口径，type={meta.get('type')}, depth=derive{tail}）")
    else:
        print(f"OK: 块结构 / 开篇段页码与句长 / 逐节导航 / 渲染段落墙与角色契约 / 章节体量{extra} "
              f"全部通过（{page_count} 页口径，type={meta.get('type')}{tail}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
