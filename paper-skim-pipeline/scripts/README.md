# scripts/ 使用说明

paper-skim-pipeline 的全部机制程序。**只做机制**（拆页、裁图、校验、聚合），不含任何判断——判断规则在 `references/`。所有脚本接受位置参数，无 flag。

## 环境

解释器用 managed venv（绝对路径，勿用系统 python——WindowsApps 的 python stub 会静默无输出）：

```
C:\Users\lenovo\.workbuddy\binaries\python\envs\default\Scripts\python.exe
```

依赖（2026-11-28 已装好并实测）：
- **PyMuPDF 2.2**（`import pymupdf`；旧名 `fitz` 已弃用，勿用）——150 dpi 拆页渲染约 0.3 秒/页
- pyyaml（已有）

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
-> ...循环 N=3（无 must-fix 提前终止）
-> build_doc.py（打包自包含 HTML + structure-report.json）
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
- 数学公式：内嵌 KaTeX（scripts/vendor，woff2 字体 base64），渲染 $...$ 与 $$...$$，
  离线可开；vendor 缺失时降级 WARN（安装：cd scripts && npm install --prefix vendor katex）
- h1/h2/h3 三级标题、表格、列表、粗体渲染；移动端可读 CSS（禁用两端对齐——中英混排会撑出空隙）
- 不改稿子内容，markdown 是唯一事实源；打包后编排器做渲染抽查（evaluator.md 维度 10）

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
