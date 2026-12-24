# -*- coding: utf-8 -*-
"""check_prompt_docs.py 自测：1 个正例 + 6 个反例 + 渲染脚本中文场景。"""
import subprocess
import shutil
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

SKILL = Path(r"D:/Code/skills/langchain-agent-course")
PY = r"D:/Ananconda3/envs/py12/python.exe"
CHECKER = SKILL / "scripts" / "check_prompt_docs.py"
RENDER = SKILL / "scripts" / "render_html.py"
BILINGUAL = SKILL / "scripts" / "check_bilingual_prompts.py"
FX = SKILL / "资料"
SRC1 = FX / "_fixture_提示词源.txt"
SRC2 = FX / "_fixture_提示词源2.txt"
LESSONS = FX / "_fixture_课程"

EN_SRC = [
    "You are a memory manager for a persistent agent.",
    "Read the instruction block and apply it verbatim.",
    "Never delete existing user facts.",
    "Merge conflicting facts by newest timestamp.",
    "Reply with the exact string MEMORY_APPLIED.",
]
ZH_SRC = [
    "你是持久代理的记忆管理器，负责维护用户的长期记忆文件。",
    "阅读记忆指令块并逐字应用到用户画像，不得虚构任何内容。",
    "冲突事实按最新时间戳合并，删除操作必须先请求用户确认。",
    "全部应用完成后回复字符串 MEMORY_APPLIED 表示应用成功。",
]

EN_DOC = """# 提示词-英文测试

> 来源锚点：资料/_fixture_提示词源.txt L1-L5

```text
""" + "\n".join(EN_SRC) + """
```

**中文参考翻译：**

```zh
你是持久代理的记忆管理器。
阅读指令块并逐字应用。
不得删除已有用户事实。
冲突事实按最新时间戳合并。
回复字符串 MEMORY_APPLIED。
```
"""

ZH_DOC = """# 提示词-中文测试

> 来源锚点：资料/_fixture_提示词源2.txt L1-L4

```text
""" + "\n".join(ZH_SRC) + """
```
"""

ZH_DOC_WITH_ZH = ZH_DOC + """
**中文参考翻译：**

```zh
多余 translation
```
"""

LESSON_PASS = """# 测试课

## 短提示词

```text
Summarize the user profile in three bullet points.
```

**中文参考翻译：**

```zh
用三个要点概括用户画像。
```

长提示词全文：[英文测试](提示词-英文测试.html)、[中文测试](提示词-中文测试.html)。
"""

LONG_INLINE = "\n".join(f"Line {i} of the memory instruction block used for threshold testing." for i in range(1, 17))
LESSON_M6 = LESSON_PASS + f"""

## 违规内嵌长提示词

```text
{LONG_INLINE}
```
"""


def make_lesson(name, en_doc, zh_doc, lesson_md, html_names=("提示词-英文测试.html", "提示词-中文测试.html")):
    d = LESSONS / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "终稿.md").write_text(lesson_md, encoding="utf-8")
    if en_doc:
        (d / "提示词-英文测试.md").write_text(en_doc, encoding="utf-8")
    if zh_doc:
        (d / "提示词-中文测试.md").write_text(zh_doc, encoding="utf-8")
    for h in html_names:
        (d / h).write_text("<html>placeholder</html>", encoding="utf-8")
    return d


def run(target):
    r = subprocess.run([PY, str(CHECKER), str(target)], capture_output=True, text=True, encoding="utf-8")
    return r.returncode, (r.stdout + r.stderr)


def report(case, code, out, expect_fail, expect_sub):
    ok = (code != 0) if expect_fail else (code == 0)
    if expect_sub and expect_sub not in out:
        ok = False
    tag = "OK " if ok else "BAD"
    first = next((l.strip() for l in out.splitlines() if l.strip()), "")
    print(f"[{tag}] {case}: exit={code} {first[:80]}")
    if not ok and expect_sub:
        print(f"      期望包含: {expect_sub}\n      实际输出:\n{out}")
    return ok


results = []
SRC1.write_text("\n".join(EN_SRC) + "\n", encoding="utf-8")
SRC2.write_text("\n".join(ZH_SRC) + "\n", encoding="utf-8")

# 正例
d = make_lesson("pass", EN_DOC, ZH_DOC, LESSON_PASS)
code, out = run(d)
results.append(report("pass 正例", code, out, False, "PASS"))

# 反例 1：锚点行区间错位（L2-L5 少一行）
d = make_lesson("m1", EN_DOC.replace("L1-L5", "L2-L5"), ZH_DOC, LESSON_PASS)
code, out = run(d)
results.append(report("m1 锚点错位", code, out, True, "行"))

# 反例 2：缺来源锚点行
d = make_lesson("m2", EN_DOC.replace("> 来源锚点：资料/_fixture_提示词源.txt L1-L5\n", ""), ZH_DOC, LESSON_PASS)
code, out = run(d)
results.append(report("m2 缺锚点", code, out, True, "缺来源锚点行"))

# 反例 3：中文原文配了翻译（多此一举）
d = make_lesson("m3", EN_DOC, ZH_DOC_WITH_ZH, LESSON_PASS)
code, out = run(d)
results.append(report("m3 中文配翻译", code, out, True, "不需要（也不应该）配中文参考翻译"))

# 反例 4：课时直链 .md
d = make_lesson("m4", EN_DOC, ZH_DOC, LESSON_PASS.replace("(提示词-英文测试.html)", "(提示词-英文测试.md)"))
code, out = run(d)
results.append(report("m4 直链md", code, out, True, "不许直链 .md"))

# 反例 5：孤儿外置文档（终稿没链接中文测试）
d = make_lesson("m5", EN_DOC, ZH_DOC, LESSON_PASS.replace("、[中文测试](提示词-中文测试.html)", ""))
code, out = run(d)
results.append(report("m5 孤儿文档", code, out, True, "孤儿外置文档"))

# 反例 6：内嵌提示词超过阈值
d = make_lesson("m6", EN_DOC, ZH_DOC, LESSON_M6)
code, out = run(d)
results.append(report("m6 内嵌超阈值", code, out, True, "必须外置"))

# 渲染脚本：中文原文（无 zh 围栏）→ 应 exit 0 且无切换组件
render_dir = LESSONS / "render_zh"
render_dir.mkdir(parents=True, exist_ok=True)
md = render_dir / "中文提示词.md"
md.write_text("# 中文提示词\n\n```text\n" + "\n".join(ZH_SRC) + "\n```\n", encoding="utf-8")
r = subprocess.run([PY, str(RENDER), str(md), str(render_dir / "中文提示词.html"), "--source-lang", "zh"],
                   capture_output=True, text=True, encoding="utf-8")
results.append(report("render 中文原文", r.returncode, r.stdout + r.stderr, False, "双语组件 0 组"))

# 双语契约脚本：中文围栏不要求配 zh
r = subprocess.run([PY, str(BILINGUAL), str(md)], capture_output=True, text=True, encoding="utf-8")
results.append(report("bilingual 中文围栏", r.returncode, r.stdout + r.stderr, False, "PASS"))

# 清理
shutil.rmtree(LESSONS, ignore_errors=True)
SRC1.unlink(missing_ok=True)
SRC2.unlink(missing_ok=True)
print("\n清理完成:", not LESSONS.exists() and not SRC1.exists() and not SRC2.exists())
print("总计:", sum(results), "/", len(results), "通过")
