# vendor/ —— 前端静态依赖（KaTeX）

本技能包**不需要 Node.js 运行时**：HTML 交付物里的公式由 `build_doc.py` 读取下面这些
静态文件、把 JS/CSS 与 woff2 字体 base64 内嵌进单个 HTML，离线双击即开，不依赖 CDN。

所以这里没有 `package.json`，只有 KaTeX 的 dist 成品。唯一需要 npm 的场景是
**升级或重建 vendor 目录**（见下）。

## 现有内容

| 项 | 值 |
|---|---|
| KaTeX 版本 | **0.19.1**（版本号取 `katex.min.js` 内 `version:"0.19.1"`） |
| 来源 | npm 包 `katex@0.19.1` 的 `dist/` |
| 许可证 | MIT（`katex/LICENSE`，随包保留） |
| 体量 | 24 个文件 / 600 KB |

```
vendor/katex/
├── LICENSE
└── dist/
    ├── katex.min.js                  # 渲染核心（273 KB）
    ├── katex.min.css                 # 样式（25 KB，字体路径在读取时被改写为 base64）
    ├── contrib/auto-render.min.js    # 扫描页面里的 $...$ / $$...$$ 并调用 katex
    └── fonts/*.woff2                 # 20 个 woff2 字体（只保留 woff2，woff/ttf 已剥掉）
```

`build_doc.py` 只引用这四类文件，`KATEX_DIST` 指向 `scripts/vendor/katex/dist`。

## 恢复 / 升级步骤

```bash
cd scripts
npm install --prefix /tmp katex@0.19.1        # 装到临时目录，不污染 vendor
mkdir -p vendor/katex/dist/contrib vendor/katex/dist/fonts
cp /tmp/node_modules/katex/dist/katex.min.js        vendor/katex/dist/
cp /tmp/node_modules/katex/dist/katex.min.css       vendor/katex/dist/
cp /tmp/node_modules/katex/dist/contrib/auto-render.min.js vendor/katex/dist/contrib/
cp /tmp/node_modules/katex/dist/fonts/*.woff2       vendor/katex/dist/fonts/
cp /tmp/node_modules/katex/LICENSE                  vendor/katex/
```

**不要**把整个 `node_modules` 提交进仓库：全量 katex 包约 254 个文件 / 4.2 MB，而实际
只用 24 个文件 / 600 KB。`.gitignore` 已忽略 `scripts/vendor/node_modules/` 与
`scripts/vendor/package*.json`，保留规则的原因就在这里。

升级版本后必须复验渲染：升级会让内嵌 JS 字节变化，属预期；要确认的是公式仍能渲染、页面体积
没失控。

```bash
<python> scripts/build_doc.py runs/task-004 runs/task-004/revised/revised-r3.md /tmp/k.html

# 静态检查（能判断"东西都在"，不能判断"渲染对不对"）
grep -c 'renderMathInElement' /tmp/k.html              # 2 = katex.min.js + auto-render 都在
grep -o 'data:font/woff2;base64' /tmp/k.html | wc -l   # 20 = 字体全部内嵌
```

**注意：不要用 `grep -c 'class="katex"'` 判断渲染成败。** 公式是浏览器打开时由
`auto-render.min.js` 扫描 `$...$` / `$$...$$` 后现算的，服务端写出的 HTML 里一个
`class="katex"` 都没有——这条命令永远返回 0，会把人误判成"渲染失败"。

真正的渲染效果只能开浏览器看（`file://` 直接双击，或 `python -m http.server` 后访问）：

```bash
cd /tmp && <python> -m http.server 8899 --bind 127.0.0.1   # 然后在浏览器打开 http://127.0.0.1:8899/k.html
```

实测记录（2026-11-29，最小样例含行内 `$O(n^2)$` 与块级 `\mathcal{L}`）：Chromium 打开后
行内/块级公式均正确排版，字形来自内嵌的 KaTeX_Main/Math woff2；产物 649 KB，
`<link>`/`<script src>` 外链 0 处，文本里仅有的 7 个 `http://www.w3.org` 是 MathML（3 处）
与 SVG（4 处）的 XML 命名空间字符串，不产生网络请求。
