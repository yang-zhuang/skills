# -*- coding: utf-8 -*-
"""长提示词外置契约审计（契约见 references/双语提示词.md 第 5 节，2026-12-24 固化）。

用法：
    python scripts/check_prompt_docs.py <课时目录 或 课时终稿md文件>

契约：
1. 课时 md 里内嵌的提示词围栏（text/无标记等，判定逻辑与 check_bilingual_prompts 同源，
   中文提示词同样计入），超过 15 行或 600 字符（任一超）= 必须外置，FAIL。
   ```zh 翻译围栏不参与本条（翻译跟随原文，原文外置则翻译也在外置文档里）。
2. 课时目录下每个 `提示词-*.md`：
   a. 必须带来源锚点行：`> 来源锚点：<源码相对skill根的路径> L<起>-L<止>`
   b. 锚点行后（允许空行）紧跟的第一个围栏 = 逐字原文，与源码对应行区间逐行比对
   c. 原文是英文（>=6 个英文单词）必须紧跟 **中文参考翻译：** + ```zh 围栏；
      原文是中文（>=30 个汉字且英文词 <6）不配翻译，配了反而 FAIL（多此一举）
   d. 源码文件不存在 / 行区间越界 / 内容对不上 = FAIL（防 refresh 后漂移）
3. 课时 md 中链接 `提示词-*.html`：对应 md 与 html 必须存在；直接链 .md = FAIL
   （读者点击打开的是渲染后的 HTML）。
4. 课时目录下每个 `提示词-*.md` 必须被终稿 md 链接（孤儿外置文档 = FAIL）。
5. html 比 md 旧 = FAIL（md 改过没重新渲染）。
"""
import re
import sys
from pathlib import Path

MAX_LINES = 15
MAX_CHARS = 600

FENCE_RE = re.compile(r"^(\s*)(`{3,})([a-zA-Z0-9_-]*)\s*$")
LABEL_RE = re.compile(r"^\s*\*\*中文参考翻译：\*\*\s*$")
ANCHOR_RE = re.compile(r"^>\s*来源锚点：(\S+)\s+L(\d+)-L(\d+)\s*$")
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
ENGLISH_WORD_RE = re.compile(r"\b[A-Za-z]{2,}\b")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")

NON_PROMPT_LANGS = {
    "python", "py", "bash", "sh", "shell", "powershell", "ps1", "json", "yaml",
    "yml", "toml", "xml", "html", "css", "javascript", "js", "typescript", "ts",
    "sql", "diff", "git", "csv", "svg",
}
PROMPT_LANGS = {"", "text", "txt", "prompt", "md", "markdown"}

SKILL_ROOT = Path(__file__).resolve().parent.parent


def fence_blocks(lines):
    """扫描围栏，返回 [{start, end, lang, body, ticks}]，start/end 为 1 起行号（含）。"""
    blocks = []
    i = 0
    while i < len(lines):
        m = FENCE_RE.match(lines[i])
        if m:
            ticks, lang, start = m.group(2), m.group(3), i + 1
            i += 1
            body = []
            while i < len(lines) and not re.match(r"^\s*`{%d,}\s*$" % len(ticks), lines[i]):
                body.append(lines[i])
                i += 1
            blocks.append({"start": start, "end": i + 1, "lang": lang, "body": "\n".join(body)})
        i += 1
    return blocks


def is_prompt_body(lang, body):
    """与 check_bilingual_prompts.is_prompt 同源 + 中文提示词判定。"""
    low = lang.lower()
    if low in NON_PROMPT_LANGS:
        return False
    if low not in PROMPT_LANGS:
        return False
    code_signals = len(re.findall(
        r"(?:^|\n)\s*(?:import |from |def |class |if |for |return |#|\$|[a-z_]+\s*=)", body))
    if code_signals >= 2:
        return False
    if len(ENGLISH_WORD_RE.findall(body)) >= 6:
        return True
    if len(CJK_RE.findall(body)) >= 30:
        return True
    return False


def is_native_chinese(body):
    return len(CJK_RE.findall(body)) >= 30 and len(ENGLISH_WORD_RE.findall(body)) < 6


def check_lesson_dir(lesson_dir, lesson_md):
    lines = lesson_md.read_text(encoding="utf-8").splitlines()
    blocks = fence_blocks(lines)
    errors = []

    # 1. 内嵌提示词超阈值 → 必须外置
    for idx, b in enumerate(blocks):
        low = b["lang"].lower()
        if low == "zh":
            continue
        if is_prompt_body(b["lang"], b["body"]):
            n_lines = len(b["body"].splitlines())
            if n_lines > MAX_LINES or len(b["body"]) > MAX_CHARS:
                errors.append(
                    f"{lesson_md.name}:{b['start']} 内嵌提示词 {n_lines} 行/{len(b['body'])} 字符"
                    f"超过阈值（>{MAX_LINES} 行或 >{MAX_CHARS} 字符），必须外置成 提示词-*.md")

    # 2-5. 外置文档检查
    prompt_docs = sorted(lesson_dir.glob("提示词-*.md"))
    linked_htmls = set()
    for m in LINK_RE.finditer("\n".join(lines)):
        target = m.group(1)
        if target.startswith("提示词-"):
            if target.lower().endswith(".md"):
                errors.append(f"{lesson_md.name} 链接了 {target}：外置提示词必须链接渲染后的 .html，不许直链 .md")
            elif target.lower().endswith(".html"):
                linked_htmls.add(target)
                md_path = lesson_dir / (target[:-5] + ".md")
                html_path = lesson_dir / target
                if not md_path.exists():
                    errors.append(f"{lesson_md.name} 链接的 {target} 找不到对应 {md_path.name}")
                if not html_path.exists():
                    errors.append(f"{lesson_md.name} 链接的 {target} 不存在，先跑 render_html.py 渲染")
                elif md_path.exists() and html_path.stat().st_mtime < md_path.stat().st_mtime:
                    errors.append(f"{lesson_md.name} 链接的 {target} 比 {md_path.name} 旧，md 改过要重新渲染")

    for doc in prompt_docs:
        if doc.name[:-3] + ".html" not in linked_htmls:
            errors.append(f"{doc.name} 是孤儿外置文档：终稿 md 里没有链接到 {doc.name[:-3]}.html")
        errors.extend(check_prompt_doc(doc))

    return errors


def check_prompt_doc(doc):
    errors = []
    lines = doc.read_text(encoding="utf-8").splitlines()

    # a. 找来源锚点行
    anchor_line_no = None
    for i, l in enumerate(lines):
        if ANCHOR_RE.match(l):
            anchor_line_no = i
            break
    if anchor_line_no is None:
        return [f"{doc.name} 缺来源锚点行，格式：> 来源锚点：<源码路径> L<起>-L<止>"]

    m = ANCHOR_RE.match(lines[anchor_line_no])
    src_rel, l_start, l_end = m.group(1), int(m.group(2)), int(m.group(3))
    src_path = (SKILL_ROOT / src_rel).resolve()
    if not src_path.exists():
        return [f"{doc.name} 来源锚点指向的源码不存在：{src_path}"]
    src_lines = src_path.read_text(encoding="utf-8").splitlines()
    if l_start < 1 or l_end < l_start or l_end > len(src_lines):
        return [f"{doc.name} 行区间 L{l_start}-L{l_end} 越界（源码共 {len(src_lines)} 行）"]
    expected = src_lines[l_start - 1:l_end]

    # b. 锚点后（允许空行）第一个围栏 = 逐字原文
    blocks = fence_blocks(lines)
    anchor_block = None
    for b in blocks:
        if b["start"] > anchor_line_no + 1:
            anchor_block = b
            break
    if anchor_block is None:
        return [f"{doc.name} 来源锚点行后面没有紧跟原文围栏"]

    actual = anchor_block["body"].splitlines()
    if len(actual) != len(expected):
        errors.append(f"{doc.name} 原文 {len(actual)} 行 != 锚点区间 {len(expected)} 行（L{l_start}-L{l_end}）")
    else:
        for off, (a, e) in enumerate(zip(actual, expected)):
            if a != e:
                errors.append(
                    f"{doc.name} 逐字比对失败：锚点 L{l_start + off} 讲义写「{a[:60]}」源码是「{e[:60]}」")
                break

    # c. 双语规则：英文原文配 zh，中文原文不配
    nxt = next((b for b in blocks if b["start"] > anchor_block["end"]), None)
    between = lines[anchor_block["end"]:nxt["start"] - 1] if nxt and nxt["lang"].lower() == "zh" else None
    has_zh = between is not None and any(LABEL_RE.match(l) for l in between)
    if is_native_chinese(anchor_block["body"]):
        if has_zh:
            errors.append(f"{doc.name} 原文是中文，不需要（也不应该）配中文参考翻译")
    elif len(ENGLISH_WORD_RE.findall(anchor_block["body"])) >= 6 and not has_zh:
        errors.append(f"{doc.name} 英文原文缺 **中文参考翻译：** + ```zh 翻译围栏")

    return errors


def main():
    if len(sys.argv) < 2:
        print("用法: python check_prompt_docs.py <课时目录 或 终稿md文件>")
        sys.exit(2)
    errors = []
    n_targets = 0
    for arg in sys.argv[1:]:
        p = Path(arg)
        if p.is_dir():
            lesson_md = p / "终稿.md"
            if not lesson_md.exists():
                print(f"跳过 {p}（无 终稿.md）")
                continue
            n_targets += 1
            errors.extend(check_lesson_dir(p, lesson_md))
        elif p.is_file():
            n_targets += 1
            errors.extend(check_lesson_dir(p.parent, p))
        else:
            print(f"跳过不存在的路径 {arg}")
    if errors:
        print(f"FAIL: {len(errors)} 处长提示词外置契约问题")
        for e in errors:
            print("  " + e)
        sys.exit(1)
    print(f"PASS: {n_targets} 个课时长提示词外置契约合规")


if __name__ == "__main__":
    main()
