# scripts/ 使用说明

paper-skim-pipeline 的全部机制程序。**只做机制**（拆页、裁图、校验、聚合），不含任何判断——判断规则在 `references/`。所有脚本接受位置参数，无 flag。

## 环境

解释器用 managed venv（绝对路径，勿用系统 python——WindowsApps 的 python stub 会静默无输出）：

```
C:\Users\lenovo\.workbuddy\binaries\python\envs\default\Scripts\python.exe
```

Python 依赖的**唯一清单是 `scripts/requirements.txt`**（只有两个第三方包，其余全标准库）：

```bash
<python> -m pip install -r scripts/requirements.txt
```

| 包 | 约束 | 用途 |
|---|---|---|
| PyMuPDF | `>=1.24.3` | PDF 拆页渲染（150 dpi，约 0.3 秒/页）、文本层提取、按 bbox 裁图。`import pymupdf`，旧名 `fitz` 已弃用 |
| PyYAML | `>=6.0` | 读写 selection / chain / review / figures-manifest 等 YAML |

已实测（2026-11-29，从零建 venv 装依赖后跑通全部脚本与三道机检）：

| 环境 | PyMuPDF | PyYAML | site-packages |
|---|---|---|---|
| Python 3.13.14（轻量） | 1.28.2 | 6.0.4 | 67 MB |
| Python 3.13.14（主用） | 2.2 | 6.0.3 | 251 MB |
| Python 3.12.11（conda py12） | 1.28.2 | 6.0.3 | — |

**PyMuPDF 2.x 会拉 180 MB 无用的东西**：它的 `Requires-Dist` 把 layout/LLM 能力声明成必装
（networkx / numpy / onnxruntime / pymupdf-layout / pymupdf4llm / psutil / tabulate）。本技能只用
`open()` / `get_pixmap()` / `get_text()` / clip 裁图。要轻量就把约束写成 `PyMuPDF>=1.24.3,<2`：
1.28.2 没有任何 Requires-Dist，且渲染产物与 2.2 **字节完全相同**（task-004 HTML 1,302,883 字节比对）。

**装不上先看源**：本机 pip 全局配置指向清华源，2026-11-29 实测清华对 **pip 的请求返回 403**
（`Sorry, you've been denied access to this page`），而 curl 同一 URL 是 200——不是网络不通，是镜像
按客户端特征拦了。换源即可（免改全局配置）：

```bash
<python> -m pip install -i https://mirrors.aliyun.com/pypi/simple/ -r scripts/requirements.txt
```

实测各源对 pip 请求的响应：阿里云 200/0.2s、腾讯云 200/0.3s、中科大 200/1.0s、华为云 200/0.3s、
官方 pypi.org 200/19.9s、清华 403。

前端侧**不需要 Node.js 运行时**：公式渲染用的 KaTeX 0.19.1 已作为静态文件放在
`scripts/vendor/katex/dist/`，由 `build_doc.py` 内嵌进 HTML（见 `scripts/vendor/README.md`，
只有升级/重建 vendor 时才需要 npm）。

改了任何脚本后用 `verify_deps.py` 自检清单是否同步（纯标准库，不需要先装依赖）：

```bash
<python> scripts/verify_deps.py      # 应输出 OK: 依赖清单与代码一致（pymupdf, yaml）
```

## 流水线顺序

```
unpack_pdf.py（拆页+文本层+结构提取，state=classify-pending）
-> [classify agent：类型判定，写 meta.json 的 type；uncertain 即终止]
-> compose_policy.py（按 type 合成 policy/skim-policy.md：通用层 + 该类型，其他类不进上下文）
-> [selector agent：逐页三档分层 + 标 bbox + 脉络链 -> input/selection.yaml]
-> crop_figures.py（裁图+确定性测量；机械错误 exit 2 = 打回 selector）
-> [裁图验收 agent：逐图看「裁图成品 + 对应整页原图」判 ok/suspect -> input/crop-review.yaml；suspect 打回 selector 重标 ≤2 轮，第 3 轮降级 bbox: null]
-> [draft agent：写 draft/draft.md]
-> verify_structure.py + verify_assets.py + check_math.py（FAIL 即打回）
-> [evaluator agent -> validate_review.py（FAIL 打回）]
-> [reviser agent（有 must-fix 才进）-> verify_structure.py + verify_assets.py + check_math.py]
-> 循环 N=3（无 must-fix 提前终止）
-> build_doc.py（打包自包含 HTML + structure-report.json）
-> verify_state.py（stage 与产物一致性；不一致 --fix 回写 state）
-> index_library.py（刷新 runs/INDEX.md，供下次 survey 基石层检索）
-> aggregate.py（跨任务，演化方针用）
```

方括号 = skill 的角色（LLM 子 agent 执行），其余为本目录脚本。
改了 `references/` 的文档后另跑 `verify_docs.py`（文档结构防回潮，与稿件无关）。

## 各脚本

### unpack_pdf.py —— PDF 拆页 + 文本层 + 结构提取

```
python unpack_pdf.py <source.pdf> <task_dir>
```

- 产出 `input/{source.pdf, pages/, text/, structure.json, abstract.txt}` + `meta.json` + `state.json`
- **扫描版拦截**：平均每页文本层字符量过低即 exit 1（v0.1 不支持扫描版 PDF）
- structure.json 的 sections 是正则候选（阿拉伯编号 + 罗马编号两种风格），可能漏/误报，角色以页面实际内容为准；captions 覆盖 `Figure 1` / `Fig. 1` / `Table 1` 三种写法
- **子节编号拼接（v4.1）**：`C. Challenges` 这类单字母编号拼到最近的顶层章节上（`II.C`）。
  单字母 A–H 本身也合法罗马数字（C=100），不拼就会被当成顶层章节，稿子写 §II.C 无处可对
- 双栏论文的文本层是按栏交错顺序输出的——章节归属判定只能以"标题行+页码"为准，这是 unpack 阶段就用 page_sections 落盘的原因

### crop_figures.py —— bbox 裁图 + 确定性测量（v1.7 测量员）

```
python crop_figures.py <task_dir>
```

- 读 `input/selection.yaml` 的 figures 列表，按 bbox 从原 PDF 200 dpi 裁图到 `input/assets/`
- 只做确定性测量（面积占比 / 正文文本块覆盖（图注块与字号小于正文众数的块豁免） /
  图注邻域查找 / bbox 内表格检测），全部记入 manifest 的 checks；超参考阈值只记
  advisory 提示，**不再判 SUSPECT**
- **语义裁决归裁图验收 agent**（v1.7）：逐图对照「裁图成品 + 对应整页原图
  `input/pages/page-NN.png`」判 ok/suspect（裁进正文段落 / 图形不完整 / 面积异常且无
  表格解释）。原图是硬要求——内容正确性与边缘切断离开原图无法判定（v1.0 task-003
  实验：Table 1 末行被切，单看成品不可辨）。产 `input/crop-review.yaml`；suspect → 编排器
  打回 selector 重标，最多 2 轮；第 3 轮仍 suspect 的图降级 bbox: null 整页重跑
- `bbox: null` = 整页兜底（status=fallback，150 dpi 整页输出）
- **exit 2 仅限机械错误**（页码越界 / 坐标非法）——无需看图即可判定，直接打回

### verify_structure.py —— 粗读稿硬性格式校验

```
python verify_structure.py <task_dir> <draft/draft.md 或 revised/revised-rN.md>
```

- 块结构：4 个必选块齐全且顺序正确（概念小注可选，在主结果之后；逐节导航必须最后）
- 开篇段：速览卡三行（问题/思路/结果）、`(p.N)` 页码在页数范围内、卡外叙述 ≤2 句且单句 ≤120 字符
- 逐节导航：每行 § 开头（列表符号可选）、锚点必须真实存在于 structure.json、含 **读**/**跳**/**选**、单行 ≤180 字符；允许一条汇总"跳"行
  - **锚点回退（v4.1）**：编号对不上时依次回退"父编号存在（§III.A → III）"与"标题出现在行内"。
    定标自 task-001：IEEE 子节 `C. Challenges` 的 C 被当成顶层编号，structure.json 里没有 `II.C`，
    稿子写 §II.C 被误杀 12 处——结构提取本身就会漏子节，不能把漏检当"编造章节"
- **段落墙 / 一段一角色（v3.0，FAIL）**：直接调 `build_doc.render()` 拿真实 HTML 段落——
  >250 字符、一段 ≥2 个角色标签、>120 字符无标签，三者任一即打回。检测对象是用户看到的 `<p>`，
  不是 md 源码
- **章节堆积（v3.1，FAIL）**：`###`/`####` 直接下属 >12 非空行或 >800 字符即要求拆 `####` 小节
- **类型专属项（按 meta.json 开关）**：survey 的基石清单（表头五列、年份 `(p.N [n])` 出处、
  "怎么做的"不含成绩百分比、按年份倒序）
- 只查格式与契约，不查内容质量（内容归 evaluator）

### verify_assets.py —— 图片引用一致性校验

```
python verify_assets.py <task_dir> <md_file>
```

- fig-NNN.png：引用可解析、文件存在、必须在 manifest 里、suspect 图不许引用、ok/fallback 图不许裁而不用
  - **裁而不用的裁决化（v4.1）**：manifest 条目带 `adjudicated` 时按裁决处理——
    `"pass"`（评审核裁不引用）不再重复报 WARN，只汇总一行；`"must-fix"`（要求补引用却没补）直接 FAIL；
    没有该字段才报 WARN 交评审裁决。不做这一步，同一条 WARN 会每轮复现，真 WARN 被淹没
- diagram-*.svg（起草/修订角色生成的示意图）：不必在 manifest，但 XML 必须可解析（防手写残缺 SVG）
- 与 verify_structure.py 并列：起草/修订产出后三个都要跑

### check_math.py —— 伪数学机检

```
python check_math.py <md_file> [md_file ...]
```

- 扫描正文（剥除代码块/行内代码/$...$ 数学段后）中的 unicode 伪数学：裸希腊字母、
  x(o)/s(p) 括号上标、E_q 伪期望、‖、∈ R^、~N( 等
- 任一命中即 exit 1（打回重出）：公式与行内记号一律 LaTeX（draft.md 判断规则 10），
  由 build_doc.py 内嵌 KaTeX 渲染
- 只报不改；裁决归评审（视觉核对等判断性工作不在本脚本职责内）

### build_doc.py —— 打包自包含 HTML 交付物（收口用）

```
python build_doc.py <task_dir> <md_file> [output_html]
```

- md + assets 打包成单文件 HTML：图片 base64 内嵌（相对 md 目录解析，兜底 task_dir/input/），
  无相对路径断链，手机/任何预览直接看
- 数学公式：内嵌 KaTeX（scripts/vendor/katex/dist，woff2 字体 base64），渲染 $...$ 与 $$...$$，
  离线可开；vendor 缺失时降级 WARN（恢复：把 npm 包 katex 的 dist 必要文件放回 vendor/katex/dist）
- h1/h2/h3 三级标题、表格、列表、粗体渲染；移动端可读 CSS（禁用两端对齐——中英混排会撑出空隙）
- **窄屏表格（v3.2）**：≥4 列的宽表在 ≤600px 转卡片式（每格带列名），三列速览卡保持原表格——
  按列数分流，不按屏宽一刀切（曾把速览卡切成带空冒号的卡片，属格式损坏）
- 不改稿子内容，markdown 是唯一事实源；打包后编排器做渲染抽查（evaluator.md 维度 10）

### verify_state.py —— 状态机与产物一致性机检（v4.1）

```
python verify_state.py <task_dir> [--fix]
```

- **以产物为准**推导 stage：无 selection → select-pending；无 draft → draft-pending；
  无评审 → review-pending；末轮有 must-fix 且修订稿不足 → revise-pending；否则 done
- 与 `state.json` 的 stage 不一致即 exit 1，并给出 `--fix` 命令；`--fix` 先备份 `.bak` 再回写
- 另查：meta.type 是否五类之一、page_count 是否有效、policy 快照的 type 与 meta 是否一致、
  快照指纹是否过期（规则改了没重新合成 → WARN）
- 定标自 task-003/task-004：两篇早已交付，state.json 却停在 select-pending——按 state 派工会
  重跑 selector、覆盖已验收的裁图与 selection.yaml

### index_library.py —— 粗读库索引（v4.1）

```
python index_library.py <runs_dir> [out.md]
```

- 扫 `runs/task-*`：读 meta（type/page_count）、取终稿（revised 最大轮次，无则 draft）、
  从 H1 提论文名，输出 `runs/INDEX.md`（按类型分组、日期倒序、md 与 html 链接）
- 用途：survey 基石三通道第①条"本地粗读库直用"的检索入口——没有索引时这条通道靠人肉记忆，
  等于空转（task-005 的基石清单 8 篇全标"待产"，实际库里已有 4 篇）
- 幂等，可反复重生成；不改任务包

### compose_policy.py —— 按类型合成任务包方针快照

```
python compose_policy.py <type> <out_md> [stage]
```

- type：`model` / `method` / `dataset` / `experiment` / `survey`；stage（可选）：`selector` / `draft` / `evaluator`
- 合成内容 = `skim-policy.md`（通用层：铁律 + 类型路由 + 未知类型）+ `types/<type>.md`（判定信号 + focus-profile + 讲法骨架 + 对该角色的要求）
- 过滤掉：通用层的文档维护纪律与变更记录、类型层的变更记录、其他四个类型的全部内容
- 头部写明版本、组成、stage 与源文件 sha256 前 8 位——快照可追溯，勿手改
- type 不存在即 exit 1，不静默兜底

### verify_docs.py —— 文档结构防回潮机检

```
python verify_docs.py [skill_root]
```

- 骨架：通用层两节、五个类型文件（各含判定信号/focus-profile/变更记录）、五个角色文件、路由表登记
- 体量红线：`references/` 下单个 `.md` ≤160 行且 ≤20KB（超了按职责拆分或归档）
- **类型词散落**：角色文件里出现 survey/综述/基石/foundations/stance 等类型专属词 = FAIL
  （类型规则只许待在 `types/`；指针行与 YAML dimension 枚举行豁免）——这条是防"又长回大杂烩"的闸门
- 示例上限：`examples/<type>.md` ≤3 条、`examples/common.md` ≤6 条（按 `## N.` 计）
- 废弃路径：`references/examples.md` 不得存在（v4.0 已按类型分家）

### verify_deps.py —— import 与依赖清单一致性

```
python verify_deps.py [-v]
```

- 用 AST 解析 `scripts/*.py` 的全部 import，按 `sys.stdlib_module_names` 分出标准库 / 第三方
- 与 `requirements.txt` 双向比对：`MISSING`（代码用了但清单没写，换机器装不上）、
  `UNUSED`（清单写了但没人用，白装体积）；任一存在 exit 1
- 包名与 import 名不一致的走内置别名表（`PyYAML → yaml`、`Pillow → PIL`、`scikit-learn → sklearn` 等）
- **纯标准库**，装依赖之前就能跑；改了脚本就顺手跑一次，别靠记忆同步清单
- 实测三个反例：代码多 `import requests` → 报 MISSING；清单多 `requests` → 报 UNUSED；
  两边都写 → OK。`PyYAML → yaml` 别名同时验证通过（不写别名会误报 pyyaml 多余 + yaml 缺失）

### validate_review.py —— 评审 YAML schema 校验

```
python validate_review.py <review.yaml>
```

- 单一 YAML 文档（独立 `---` 行即打回）、id 唯一、category/dimension 枚举、must-fix 必须带自包含 instruction

### aggregate.py —— defer 意见跨任务频次聚合

```
python aggregate.py <runs_dir>
```

- 按 (dimension, problem 前 50 字) 分组计数写 `runs/_defer-aggregate.json`
- count ≥ 3 的组合列出，交人工裁决是否升为方针规则（演化流程）

## 已知坑

1. **不要用系统 python**：`where python` 首行若是 `...\WindowsApps\python.exe` 是 Store 占位 stub，静默退出零输出。
2. **crop 的 suspect 退出码是 2 不是 1**：1 留给"输入缺失/非法"，2 表示"校验不通过需人工/角色介入"，编排器据此区分"报错"与"打回重标"。
3. bbox 校验的正文覆盖阈值 30% 是首轮经验值：裁图占页面 60%+ 的示意图在双栏论文里可能误报，实跑 2-3 篇后按 defer 聚合结果调。
