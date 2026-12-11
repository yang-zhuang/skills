#!/usr/bin/env python3
"""把微信正文里的 MathJax SVG 公式反推成 LaTeX。

SVG 里保留了 data-mml-node（MathML 节点类型）和 data-c（字符的 Unicode 码点），
按 MathML 结构递归即可重建 LaTeX。重建失败时返回空串，调用方应保留原图链接。
"""

import argparse
import json
import re
import sys
import warnings
from pathlib import Path

from bs4 import BeautifulSoup, Tag, XMLParsedAsHTMLWarning

warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

GREEK = {
    "α": r"\alpha", "β": r"\beta", "γ": r"\gamma", "δ": r"\delta",
    "ε": r"\epsilon", "ζ": r"\zeta", "η": r"\eta", "θ": r"\theta",
    "ι": r"\iota", "κ": r"\kappa", "λ": r"\lambda", "μ": r"\mu",
    "ν": r"\nu", "ξ": r"\xi", "ο": "o", "π": r"\pi", "ρ": r"\rho",
    "σ": r"\sigma", "τ": r"\tau", "υ": r"\upsilon", "φ": r"\phi",
    "χ": r"\chi", "ψ": r"\psi", "ω": r"\omega",
    "Γ": r"\Gamma", "Δ": r"\Delta", "Θ": r"\Theta", "Λ": r"\Lambda",
    "Ξ": r"\Xi", "Π": r"\Pi", "Σ": r"\Sigma", "Φ": r"\Phi",
    "Ψ": r"\Psi", "Ω": r"\Omega",
    "ϑ": r"\vartheta", "ϕ": r"\varphi", "ς": r"\varsigma",
}

OPERATORS = {
    "∑": r"\sum", "∏": r"\prod", "∫": r"\int", "∬": r"\iint",
    "∞": r"\infty", "∂": r"\partial", "∇": r"\nabla",
    "∈": r"\in", "∉": r"\notin", "∋": r"\ni", "⊂": r"\subset",
    "⊆": r"\subseteq", "⊇": r"\supseteq", "∪": r"\cup", "∩": r"\cap",
    "≤": r"\le", "≥": r"\ge", "≠": r"\ne", "≈": r"\approx",
    "≡": r"\equiv", "∼": r"\sim", "≃": r"\simeq", "≪": r"\ll",
    "≫": r"\gg", "∝": r"\propto", "×": r"\times", "⋅": r"\cdot",
    "∘": r"\circ", "±": r"\pm", "∓": r"\mp", "÷": r"\div",
    "→": r"\to", "←": r"\leftarrow", "↔": r"\leftrightarrow",
    "⇒": r"\Rightarrow", "⇔": r"\Leftrightarrow", "↦": r"\mapsto",
    "∀": r"\forall", "∃": r"\exists", "∅": r"\emptyset",
    "∧": r"\wedge", "∨": r"\vee", "¬": r"\neg",
    "∣": r"\mid", "∥": r"\parallel", "…": r"\ldots", "⋯": r"\cdots",
    "−": "-", "‐": "-", "‑": "-", "‒": "-", "–": "-", "—": "-",
    "⁡": "",  # MathJax 函数应用符，\log 等命令自带间距，不需要它
}

ESCAPE = {"#": r"\#", "$": r"\$", "%": r"\%", "&": r"\&",
          "_": r"\_", "{": r"\{", "}": r"\}", "\\": r"\backslash"}

SUBSCRIPT_DIGITS = {chr(0x2080 + i): f"_{i}" for i in range(10)}
SUPERSCRIPT_DIGITS = {"⁰": "^0", "¹": "^1", "²": "^2", "³": "^3",
                     "⁴": "^4", "⁵": "^5", "⁶": "^6", "⁷": "^7",
                     "⁸": "^8", "⁹": "^9"}


def codepoint_to_char(value):
    """data-c 是十六进制 Unicode 码点。"""
    try:
        return chr(int(value, 16))
    except (ValueError, OverflowError):
        return ""


def symbol(char):
    if char in GREEK:
        return GREEK[char] + " "
    if char in OPERATORS:
        value = OPERATORS[char]
        return value + " " if value.startswith("\\") else value
    if char in SUBSCRIPT_DIGITS:
        return SUBSCRIPT_DIGITS[char]
    if char in SUPERSCRIPT_DIGITS:
        return SUPERSCRIPT_DIGITS[char]
    if char in ESCAPE:
        return ESCAPE[char] + " "
    return char


def direct_chars(node):
    """取节点自带的字符，不深入子数学节点。"""
    out = []
    for child in node.children:
        if not isinstance(child, Tag):
            continue
        if child.name == "path" and child.get("data-c"):
            out.append(codepoint_to_char(child["data-c"]))
        elif child.name == "text":
            out.append(child.get_text())
        elif child.name == "g" and not child.get("data-mml-node"):
            out.append(direct_chars(child))
    return "".join(out)


def math_children(node):
    return [child for child in node.children
            if isinstance(child, Tag) and child.get("data-mml-node")]


def brace(value):
    """单个字符或简单命令不需要花括号；复合表达式必须加。"""
    value = value.strip()
    if len(value) == 1 or re.fullmatch(r"\\[A-Za-z]+", value):
        return value
    return "{" + value + "}"


def escape_text(text):
    return "".join(ESCAPE.get(ch, ch) for ch in text)


def render(node):
    if not isinstance(node, Tag):
        return ""
    kind = node.get("data-mml-node")
    children = math_children(node)

    if kind == "math" or kind in (None, "mrow", "mstyle", "mpadded", "TeXAtom"):
        return "".join(render(child) for child in children)

    if kind in ("mi", "mn", "mo"):
        chars = direct_chars(node)
        if not chars:
            return ""
        if kind == "mi" and len(chars) > 1 and chars.isalnum():
            return r"\mathrm{" + escape_text(chars) + "}"
        return "".join(symbol(ch) for ch in chars)

    if kind == "mtext":
        chars = direct_chars(node)
        if not chars:
            return ""
        if any(ord(ch) > 127 for ch in chars):
            return r"\text{" + escape_text(chars) + "}"
        return escape_text(chars)

    if kind == "msub":
        return brace(render(children[0])) + "_" + brace(render(children[1])) if len(children) >= 2 else ""
    if kind == "msup":
        return brace(render(children[0])) + "^" + brace(render(children[1])) if len(children) >= 2 else ""
    if kind == "msubsup":
        return (brace(render(children[0])) + "_" + brace(render(children[1]))
                + "^" + brace(render(children[2]))) if len(children) >= 3 else ""
    if kind == "mfrac":
        return r"\frac{" + render(children[0]) + "}{" + render(children[1]) + "}" if len(children) >= 2 else ""
    if kind == "msqrt":
        return r"\sqrt{" + "".join(render(child) for child in children) + "}"
    if kind == "mroot":
        return r"\sqrt[" + render(children[1]) + "]{" + render(children[0]) + "}" if len(children) >= 2 else ""
    if kind == "mover":
        return r"\overset{" + render(children[1]) + "}{" + render(children[0]) + "}" if len(children) >= 2 else ""
    if kind == "munder":
        return r"\underset{" + render(children[1]) + "}{" + render(children[0]) + "}" if len(children) >= 2 else ""
    if kind == "munderover":
        return (r"\underset{" + render(children[1]) + r"}{\overset{"
                + render(children[2]) + "}{" + render(children[0]) + "}}") if len(children) >= 3 else ""
    if kind == "menclose":
        return r"\boxed{" + "".join(render(child) for child in children) + "}"
    if kind == "mspace":
        return ""
    if kind == "mtable":
        rows = [render(row) for row in children]
        if not rows:
            return ""
        cols = max(len(row.split("&")) for row in rows)
        preamble = "c" * cols
        return (r"\begin{array}{" + preamble + "}"
                + r" \\ ".join(rows) + r"\end{array}")
    if kind == "mtr":
        return " & ".join(render(cell) for cell in children)
    if kind == "mtd":
        return "".join(render(child) for child in children)

    return "".join(render(child) for child in children)


def svg_to_latex(svg_text):
    """输入 SVG 文本，输出 LaTeX；无 MathML 结构时返回空串。"""
    soup = BeautifulSoup(svg_text, "html.parser")
    math = soup.find(attrs={"data-mml-node": "math"})
    if math is None:
        return ""
    result = render(math).strip()
    result = re.sub(r"\s+([_^}])", r"\1", result)
    result = re.sub(r"([{])\s+", r"\1", result)
    result = re.sub(r"\s+([,;:)\]}])", r"\1", result)
    result = re.sub(r"[ \t]{2,}", " ", result).strip()
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description="MathJax SVG → LaTeX")
    parser.add_argument("svg", nargs="?", help="单个 SVG 文件")
    parser.add_argument("--dir", help="批量转换目录下的 formula_*.svg")
    parser.add_argument("-o", "--output", help="结果写入文件（JSON）")
    parser.add_argument("--show", type=int, default=5, help="批量时打印前 N 条")
    args = parser.parse_args(argv)

    if args.dir:
        root = Path(args.dir)
        files = sorted(root.rglob("formula_*.svg"))
        data = {}
        for path in files:
            latex = svg_to_latex(path.read_text(encoding="utf-8"))
            data[str(path.relative_to(root))] = latex
        ok = sum(1 for value in data.values() if value)
        print(f"公式 {len(files)} 个，重建成功 {ok} 个，失败 {len(files) - ok} 个")
        for name in list(data)[: args.show]:
            print(f"{name}: {data[name][:180] or '(失败)'}")
        if args.output:
            Path(args.output).write_text(
                json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
        return 0

    if not args.svg:
        parser.print_help()
        return 1
    latex = svg_to_latex(Path(args.svg).read_text(encoding="utf-8"))
    if args.output:
        Path(args.output).write_text(latex + "\n", encoding="utf-8")
    else:
        print(latex or "(转换失败)")
    return 0 if latex else 1


if __name__ == "__main__":
    sys.exit(main())
