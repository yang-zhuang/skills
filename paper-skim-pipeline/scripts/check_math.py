# -*- coding: utf-8 -*-
"""check_math.py -- 伪数学机检（机制脚本）

用法:
    python check_math.py <md_file> [md_file ...]

做什么:
  扫描粗读稿 markdown，检测"该写成 LaTeX 而没写"的 unicode 伪数学记号。
  判断/机制分离：写不写公式、怎么讲归 agent（references/draft.md 规则 9）；
  "有没有把公式写成 unicode 伪数学"机器能查，归本脚本。评审前跑，
  有违例即退出码 1，拦截进入评审。

检测模式（均只作用于正文——围栏代码块、行内代码、$...$/$$...$$ 数学段先剥除）:
  1. 裸希腊字母: θ φ σ µ λ α β ε π ω δ ρ τ ψ 及大写变体
  2. 带括号上标伪记号: x(o) x(p) s(o) s(p) 等
  3. E_q 伪期望记号
  4. ‖ 范数分隔符
  5. ∈ R^ / ~N( 伪集合分布记号

不做什么:
  - 不改稿子内容（只报告，裁决归评审）
  - 不检测 LaTeX 写得对不对（语义判断归 agent）
"""
import re
import sys

# 剥除顺序：围栏代码块 → 行内代码 → $$..$$ → $..$
FENCE_RE = re.compile(r"```.*?```", re.DOTALL)
INLINE_CODE_RE = re.compile(r"`[^`]*`")
DISPLAY_MATH_RE = re.compile(r"\$\$.*?\$\$", re.DOTALL)
INLINE_MATH_RE = re.compile(r"\$[^$\n]+\$")

GREEK = "θφσµλ αβεπωδρτψΓΔΘΛΣΦΨΩ".replace(" ", "")
PATTERNS = [
    ("裸希腊字母", re.compile(f"[{GREEK}]")),
    ("括号上标伪记号", re.compile(r"(?<![A-Za-z])\b[xsqhz]\((?:o|p)\)(?![A-Za-z])")),
    ("E_q 伪期望记号", re.compile(r"\bE_q[A-Za-z(]")),
    ("‖ 范数分隔符", re.compile("‖")),
    ("伪集合/分布记号", re.compile(r"∈\s*R\^|~N\(")),
]


def scan(md_text: str):
    """返回 [(行号, 模式名, 片段)]；行号按原始文件计。"""
    # 先按行收集，再在剥除后的副本上定位——为保持行号，逐行处理围栏外文本
    violations = []
    in_fence = False
    for lineno, line in enumerate(md_text.splitlines(), start=1):
        stripped = line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        # 剥除行内代码与数学段，剩余部分才是被检正文
        residue = INLINE_CODE_RE.sub("", line)
        residue = DISPLAY_MATH_RE.sub("", residue)
        residue = INLINE_MATH_RE.sub("", residue)
        for name, pat in PATTERNS:
            for m in pat.finditer(residue):
                start = max(0, m.start() - 12)
                end = min(len(residue), m.end() + 12)
                snippet = residue[start:end].strip()
                violations.append((lineno, name, snippet))
    return violations


def main() -> int:
    if len(sys.argv) < 2:
        print("用法: python check_math.py <md_file> [md_file ...]")
        return 2
    total = 0
    for path in sys.argv[1:]:
        with open(path, encoding="utf-8") as f:
            text = f.read()
        vios = scan(text)
        total += len(vios)
        rel = path.replace("\\", "/").split("/")[-1]
        if vios:
            print(f"FAIL {rel}: {len(vios)} 处伪数学")
            for lineno, name, snippet in vios:
                print(f"  L{lineno} [{name}] …{snippet}…")
        else:
            print(f"OK   {rel}: 无伪数学")
    if total:
        print(f"\n共 {total} 处。行内记号一律写 LaTeX：$q_\\phi(z \\mid x)$、"
              f"$N(\\mu, \\sigma)$、$x^{{(o)}}$（规则见 references/draft.md 判断规则 9）")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
