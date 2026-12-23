r"""verify_blocks.py -- 围栏代码块逐字节溯源校验（把一次性人工比对固化成机制）。

用法:
    python verify_blocks.py <task_pack_dir> <md_file>

    <md_file>  相对 <task_pack_dir> 的路径，如 draft/draft.md 或 revised/revised-r1.md

为什么需要它:
    方针铁律 2 规定代码 / 命令 / 提示词"要么一字不改地保留，要么整块删除"，此前每个任务包交付前都是
    编排器临时写一段一次性脚本去比对，没有落到 `scripts/` 里——属于该由机制承担却没承担的活。
    本脚本把它变成每次都跑的标准环节。

校验内容:
1. **溯源**：稿件里每个**原文围栏**的内容都必须能在 `input/source.md` 里找到，两档判定：
   - `逐字节` —— 原文里存在完全相同的字符串（最强证据）；
   - `去转义` —— 两边同时剥掉 markdown 转义（`\_` `\*` `\[` `\]`）后才相同。出现这档是因为
     同一段字 wording 在原文落在段落里（markdownify 会把 `_` 转义成 `\_`）、在稿件里落进了
     围栏块（围栏内不解析转义，`repair_math.py` 会还原），并非稿件改写了内容。
   - `行级` —— 整块找不到，但块内**每一行**都能在原文里单独找到（同样允许去转义后比对）。
     出现这档是因为方针 B7 强制伪代码/提示词必须进围栏，而 PaddleOCR 转出的原文伪代码是
     「空行分隔的散行」（`Algorithm 1 ...` 后每步一行、行间有空行），起草把它收进围栏必然
     改变换行结构。两害相权：放行换行规范化、守住逐行内容不改，比让 B7 与铁律 2 直接打架更合理。
     行级档会在报告里逐块列出，可见但不静默。
   三档都算通过；都找不到 → 失败（内容被改写，违反铁律 2）。
2. **翻译围栏配对**（v6.9，方针 B8）：语言标记为 `zh` 的围栏是**中文参考翻译**，不参与溯源
   （翻译内容本来就不在原文里），但必须满足三条配对约束，违反任一即 FAIL：
   - 前面必须紧跟一个**已通过溯源**的非 zh 原文围栏（孤立 zh 围栏 = 配对断裂）；
   - 前一个围栏不能也是 zh（翻译围栏不允许连排）；
   - 与前一原文围栏之间只允许空行和一行"中文参考翻译"说明行——夹了其他正文 = 配对断裂
     （防止借"翻译"名义夹带原文没有的内容）。
3. **语言标记**：列出稿件用到的围栏语言标记（```python / ```json / 无标记等），供评审与人工校对——
   标记写错（把一段 prompt 标成 ```python）不算内容错误，但会出现在本报告里被看见，便于对齐方针 B7。
非零退出 = 溯源失败或翻译配对违规。
"""
import re
import sys
from pathlib import Path

FENCE = re.compile(r"^\s{0,3}(`{3,}|~{3,})(.*)$")
ESCAPE = re.compile(r"\\([_*\[\]])")
ZH_LANG = "zh"
# 翻译围栏与原文围栏之间允许出现的说明行（B8 呈现契约，见 references/presentation.md）
LABEL_RE = re.compile(r"^\s*\*{0,2}\s*中文参考翻译[：:]?\s*\*{0,2}\s*$")


def fenced_blocks(text):
    """返回 [{"lang": str, "content": str, "gap": str}]，不解析嵌套，按围栏开关切换。
    gap = 上一围栏闭栏行到本围栏开栏行之间的原文文本（首块 = 文件开头到开栏之间），
    供 zh 翻译围栏的配对断裂检查用。未闭合围栏（到 EOF 没闭栏）不计入。"""
    blocks = []
    open_mark = None
    buf = []
    gap_buf = []
    for line in text.split("\n"):
        m = FENCE.match(line)
        if open_mark is None:
            if m:
                open_mark = m.group(1)
                lang = m.group(2).strip() or "(无)"
                blocks.append({"lang": lang, "gap": "\n".join(gap_buf), "content": None})
                gap_buf = []
                buf = [lang]
            else:
                gap_buf.append(line)
            continue
        close = line.strip()
        if close and set(close) <= {open_mark[0]} and len(close) >= len(open_mark):
            blocks[-1]["content"] = "\n".join(buf[1:])
            open_mark = None
            gap_buf = []
            continue
        buf.append(line)
    return [b for b in blocks if b["content"] is not None]


def locate(source, block):
    """在原文里定位块内容，返回 '逐字节' / '去转义' / '行级' / None。"""
    body = block.strip("\n")
    if not body.strip():
        return "空块"
    if body in source:
        return "逐字节"
    src_unescaped = ESCAPE.sub(r"\1", source)
    if ESCAPE.sub(r"\1", body) in src_unescaped:
        return "去转义"
    lines = [l for l in body.split("\n") if l.strip()]
    if lines and all(l in source or ESCAPE.sub(r"\1", l) in src_unescaped for l in lines):
        return "行级"
    return None


def main():
    if len(sys.argv) != 3:
        sys.exit("用法: python verify_blocks.py <task_pack_dir> <md_file>")
    pack = Path(sys.argv[1])
    md_path = pack / sys.argv[2]
    source = pack / "input" / "source.md"
    if not md_path.is_file():
        sys.exit(f"文件不存在: {md_path}")
    if not source.is_file():
        sys.exit(f"缺少原文（无法溯源）: {source}")

    src_text = source.read_text(encoding="utf-8")
    blocks = fenced_blocks(md_path.read_text(encoding="utf-8"))
    failed = []
    tiers = {"逐字节": 0, "去转义": 0, "行级": 0}
    tier_of = []           # 与 blocks 同序，zh 块记 None
    zh_ok = 0
    for i, b in enumerate(blocks, 1):
        head = b["content"].strip().split("\n")[0][:60]
        if b["lang"].lower() == ZH_LANG:
            # 配对校验（方针 B8）：不溯源，查"紧跟已通过溯源的原文围栏"
            tier_of.append(None)
            prev = blocks[i - 2] if i >= 2 else None
            prev_tier = tier_of[i - 2] if i >= 2 else None
            if prev is None:
                failed.append(f"第 {i} 块（zh）是孤立翻译围栏：前面没有任何原文围栏"
                              f"（B8：翻译围栏必须紧跟被溯源的原文围栏）: {head}")
                continue
            if prev["lang"].lower() == ZH_LANG:
                failed.append(f"第 {i} 块（zh）紧跟另一个翻译围栏（B8 不允许连排）: {head}")
                continue
            if prev_tier is None:
                failed.append(f"第 {i} 块（zh）前面的原文围栏（第 {i-1} 块）溯源失败，"
                              f"翻译围栏失去锚点: {head}")
                continue
            bad_gap = [ln for ln in b["gap"].split("\n")
                       if ln.strip() and not LABEL_RE.match(ln)]
            if bad_gap:
                failed.append(f"第 {i} 块（zh）与前一原文围栏之间夹了其他内容，配对断裂"
                              f"（B8：中间只允许空行与「中文参考翻译」说明行）: {bad_gap[0].strip()[:60]}")
                continue
            zh_ok += 1
            continue

        tier = locate(src_text, b["content"])
        tier_of.append(tier)
        if tier is None:
            failed.append(f"第 {i} 块（{b['lang']}）内容在原文里找不到，疑似改写: {head}")
            continue
        tiers[tier] = tiers.get(tier, 0) + 1
        if tier in ("去转义", "行级"):
            note = "去转义后一致" if tier == "去转义" else "行级逐行一致（换行规范化）"
            print(f"  - 第 {i} 块（{b['lang']}）{note}: {head}")

    langs = {}
    for b in blocks:
        langs[b["lang"]] = langs.get(b["lang"], 0) + 1
    n_src = len(blocks) - sum(1 for b in blocks if b["lang"].lower() == ZH_LANG)
    print(f"原文围栏 {n_src} 个：逐字节 {tiers.get('逐字节', 0)}、去转义 {tiers.get('去转义', 0)}、"
          f"行级 {tiers.get('行级', 0)}、失败 {len(failed)}；"
          f"翻译围栏（zh）{sum(1 for b in blocks if b['lang'].lower() == ZH_LANG)} 个，"
          f"配对合规 {zh_ok}；语言标记 {langs or '{}'}")

    if failed:
        print("BLOCK VERIFY FAILED:")
        for f in failed:
            print(f"  - {f}")
        sys.exit(1)
    print("ok: 原文围栏全部溯源通过，翻译围栏（如有）配对合规")


if __name__ == "__main__":
    main()
