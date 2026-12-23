# -*- coding: utf-8 -*-
"""双语提示词围栏审计（契约见 references/双语提示词.md）。

用法：
    python scripts/check_bilingual_prompts.py <课时md文件 或 课程目录>

校验：
1. ```zh 围栏必须紧跟一个非 zh 原文围栏，中间只允许空行和一行 **中文参考翻译：**
2. 不允许连续 ```zh 围栏
3. 英文提示词围栏（text/prompt/无标记，且含英文散文）必须配 ```zh 翻译围栏
"""
import re
import sys
from pathlib import Path

FENCE_RE = re.compile(r"^(\s*)```([a-zA-Z0-9_-]*)\s*$")
LABEL_RE = re.compile(r"^\s*\*\*中文参考翻译：\*\*\s*$")
ENGLISH_WORD_RE = re.compile(r"\b[A-Za-z]{2,}\b")
NON_PROMPT_LANGS = {
    "python", "py", "bash", "sh", "shell", "powershell", "ps1", "json", "yaml",
    "yml", "toml", "xml", "html", "css", "javascript", "js", "typescript", "ts",
    "sql", "diff", "git", "csv", "svg", "text", "text",
}
# text 是提示词常用标记，因此单独判定内容是否为代码
PROMPT_LANGS = {"", "text", "txt", "prompt", "md", "markdown"}


def is_prompt(lang, body):
    low = lang.lower()
    # 明确代码/命令/数据语言一律跳过（text 除外，靠内容判）
    if low in NON_PROMPT_LANGS and low != "text":
        return False
    if low not in PROMPT_LANGS:
        return False
    words = ENGLISH_WORD_RE.findall(body)
    if len(words) < 6:
        return False
    # 代码特征：导入/赋值/括号调用占多数则视为代码
    code_signals = len(re.findall(r"(?:^|\n)\s*(?:import |from |def |class |if |for |return |#|\$|[a-z_]+\s*=)", body))
    if code_signals >= 2:
        return False
    return len(words) >= 6


def check_file(path):
    lines = path.read_text(encoding="utf-8").splitlines()
    blocks = []
    i = 0
    while i < len(lines):
        m = FENCE_RE.match(lines[i])
        if m:
            start = i + 1
            lang = m.group(2)
            i += 1
            body = []
            while i < len(lines) and not FENCE_RE.match(lines[i]):
                body.append(lines[i])
                i += 1
            blocks.append({"start": start, "end": i + 1, "lang": lang, "body": "\n".join(body)})
        i += 1

    errors = []
    for idx, b in enumerate(blocks):
        if b["lang"].lower() == "zh":
            if idx == 0:
                errors.append(f"{path}:{b['start']} ```zh 前面没有原文围栏")
                continue
            prev = blocks[idx - 1]
            if prev["lang"].lower() == "zh":
                errors.append(f"{path}:{b['start']} 连续的 ```zh 围栏")
                continue
            between = lines[prev["end"]:b["start"] - 1]
            non_empty = [l for l in between if l.strip()]
            if len(non_empty) > 1 or (non_empty and not LABEL_RE.match(non_empty[0])):
                errors.append(f"{path}:{b['start']} 原文与 ```zh 之间只允许空行和一行 **中文参考翻译：**")
            continue
        if is_prompt(b["lang"], b["body"]):
            nxt = blocks[idx + 1] if idx + 1 < len(blocks) else None
            if not nxt or nxt["lang"].lower() != "zh":
                errors.append(f"{path}:{b['start']} 英文提示词围栏未配 ```zh 中文参考翻译")
    return errors


def main():
    if len(sys.argv) < 2:
        print("用法: python check_bilingual_prompts.py <md文件或目录>")
        sys.exit(2)
    targets = []
    for arg in sys.argv[1:]:
        p = Path(arg)
        if p.is_dir():
            targets.extend(sorted(p.rglob("*.md")))
        elif p.is_file():
            targets.append(p)
    errors = []
    for t in targets:
        errors.extend(check_file(t))
    if errors:
        print(f"FAIL: {len(errors)} 处双语提示词问题")
        for e in errors:
            print("  " + e)
        sys.exit(1)
    print(f"PASS: {len(targets)} 个文件双语提示词契约合规")


if __name__ == "__main__":
    main()
