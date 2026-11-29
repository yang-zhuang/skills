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
grep -c 'class="katex"' /tmp/k.html    # >0 说明公式渲染正常
```
