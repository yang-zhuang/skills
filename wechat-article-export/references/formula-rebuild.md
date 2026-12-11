# 公式 SVG → LaTeX 规则

## 依据

微信公众号正文里的公式由 MathJax 渲染成 SVG。页面不提供 LaTeX 原文，但 SVG 保留了两类信息：

- `data-mml-node`：MathML 节点类型，如 `math`、`mi`、`mn`、`mo`、`msub`、`mfrac`、`msqrt`、`mtable`；
- `data-c`：每个 `<path>` 对应字符的十六进制 Unicode 码点，例如 `3C0` 是 π、`3B8` 是 θ。

`scripts/svg_to_latex.py` 从 `g[data-mml-node="math"]` 开始递归，按节点类型拼出 LaTeX。

## 节点映射

| 节点 | LaTeX |
| --- | --- |
| `mrow` / `mstyle` / `TeXAtom` / `mpadded` | 子节点直接拼接 |
| `mi` / `mn` / `mo` | 字符码点转 Unicode；希腊字母、运算符映射到 LaTeX 命令 |
| `mtext` | 纯 ASCII 直接输出；含中文包进 `\text{}` |
| `msub` / `msup` / `msubsup` | `_{}` / `^{}` / `_{}^{}` |
| `mfrac` | `\frac{}{}` |
| `msqrt` / `mroot` | `\sqrt{}` / `\sqrt[]{}` |
| `mover` / `munder` / `munderover` | `\overset` / `\underset` 组合 |
| `mtable` / `mtr` / `mtd` | `array` 环境，`&` 分列，`\\` 分行 |
| `menclose` | `\boxed{}` |
| `mspace` | 忽略 |

单字符和简单命令（如 `\pi`）不加花括号；复合表达式（如 `\frac{}{}`）作为下标时必须加。

## 实测与限制

对 9 篇公众号文章的 951 个公式 SVG 做过批量测试：948 个能重建，3 个失败。
失败样本是 `<text>` 中文标签构成、没有 MathML 结构的 SVG；此时脚本返回空串，
`crawl.py` 保留原来的 `![公式](...svg)` 链接，内容不会丢。

已知不精确的地方：

- 重音、超大 `mtable`、特殊 `menclose` 只给近似写法；
- 字符间距靠规则推断，不含原始 LaTeX 宏包信息（如 `\mathbb`、`\mathcal` 无法可靠还原）；
- 位图公式（真正的 PNG/JPG 图片）不在转换范围内，按普通插图处理。

## 回归检查

改了转换器后，至少跑一次：

```bash
python scripts/svg_to_latex.py --dir <某批 output/images> --show 5
```

看成功率是否仍在 99% 左右；再抓一篇带公式的文章，确认 Markdown 里出现 `$...$` / `$$...$$`，HTML 里公式仍可见。
