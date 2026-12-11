# DESIGN.md —— paper-skim-pipeline（论文粗读流水线）

版本：v0.1 草案（2026-11-28，待用户审定后实施）

---

## 0. 目的先行

**输入一篇 PDF 论文，产出一份中文粗读文档，用通俗的语言把论文讲清楚**——读者读完没有难点，能复述这篇论文解决什么问题、思路是什么、结果如何，并知道该精读哪几节、哪些节可以跳。

价值排序（唯一优劣标准）：①**读得懂**（术语就地解释、难点就地展开，读完不卡壳）→ ②**有全貌**（知道全文脉络与各节作用）→ ③顺带**不啰嗦**（删冗余表述、证明细节、实验流程琐碎）。

**短是删冗余的副产品，不是目标。** 增删的唯一标准是"读者是否顺畅理解"：原文一笔带过但理解必需的点，粗读文档必须展开讲；原文啰嗦冗长的点，才压缩。"30 秒看完但看完啥也不懂"的产物毫无意义，不是本包的目标。

**叙事顺序由方法论决定，不由原文决定。** 粗读稿按逻辑链（问题→为何难→思路→怎么做→结果说明什么）重组，原文顺序只在逐节导航里出现；取舍按"读者理解思路所需"不按原文篇幅占比——不面面俱到，要有重点。原文再乱，链还是那五节（§5.3 脉络链 / 方针铁律 8）。

**不是摘要**——摘要只有作者的结果宣言，没有思路；粗读文档从全文脉络重新组织、通俗化转述。
**不是缩编**——content-abridge 追求"忠实搬运、不添加不解释"；粗读是**讲解型**：允许重组转述、允许术语就地解释（边界见 5.8）。
**不是科普再创作**——解释的边界是"事实不添加"：数字、结论、实验结果必须来自原文并溯源，背景补充只许解释已有概念，不许引入原文没有的事实。

定位与现有两个包的关系：
- `content-abridge`：忠实缩编，输出是原文的完整短版。粗读是导读，输出远小于缩编。
- `paper-screening-pipeline`：批量字段抽取+评审，输出是结构化字段。粗读是单篇深度任务，输出是给人读的文档。

借鉴自两个包的核心纪律：
- **判断/机制分离**：判断规则在 `references/`，机制动作一律 `python xxx.py`（paper-screening-pipeline 核心纪律一）；
- **任务包 + 状态路由**：数据全落 `runs/<task_id>/`，角色只读自己需要的部分，中断可续跑（content-abridge）；
- **机器校验打回制**：格式错脚本直接打回，不靠 agent 自觉；
- **policy-gap 受控上报**：方针没覆盖的问题走 defer 上报，跨任务聚合后人工裁决是否升规则；
- **主 agent 少说话**：编排器只派工、念脚本结论，评估全部走子 agent（防爆上下文）。

---

## 1. 流水线总览

```
unpack_pdf.py（脚本：拆页 + 文本层 + 结构提取）
→ [classify agent：类型判定，uncertain 即终止]
→ [selector agent：逐页三档分层 + 标 bbox + 产出脉络链（副产物）]
→ crop_figures.py（脚本：按 bbox 裁图 + 合理性校验；可疑打回 selector 重标，2 轮后降级整页）
→ [draft agent：五块结构粗读文档]
→ verify_structure.py + verify_assets.py（脚本：结构/图片引用校验，FAIL 打回）
→ [evaluator agent：语义评审 + 摘要换皮判定] → validate_review.py
→ [reviser agent]（有 must-fix 才进；循环上限 N=3，无 must-fix 提前终止）
→ aggregate.py（跨任务 policy-gap 聚合，演化方针用）
```

方括号 = 子 agent（各自独立调用，输入由任务包裁剪到最小），其余为脚本。

---

## 2. 包结构

```
skills/paper-skim-pipeline/
├── SKILL.md                       # 入口：适用边界、角色路由、脚本速查
├── DESIGN.md                      # 本文件：设计依据与演化流程
├── references/                    # 判断层
│   ├── skim-policy.md             #   粗读方针（唯一删留依据）：铁律 + 分类型 focus-profile
│   ├── selector.md                #   选择角色：三档分层规则 + 脉络链输出契约 + bbox 标注规则
│   ├── draft.md                   #   起草角色：五块结构输出契约 + 一句话三条件 + 正反例
│   ├── evaluator.md               #   评审角色：维度、三分类、YAML 契约、摘要换皮判定
│   └── reviser.md                 #   修订角色：执行标准 + 禁读原文
└── scripts/                       # 机制层
    ├── README.md                  #   每个脚本的用法、参数、坑
    ├── unpack_pdf.py              #   PDF 拆页渲染 + 逐页文本层 + 结构提取
    ├── crop_figures.py            #   bbox 裁图 + 合理性校验 + 整页兜底
    ├── verify_structure.py        #   五块结构 / 导航一行一节 / 页码溯源 / 句长校验
    ├── verify_assets.py           #   图片引用一致性（借用 content-abridge 同名思路）
    ├── validate_review.py         #   评审 YAML schema 校验
    └── aggregate.py               #   policy-gap / defer 跨任务聚合
```

运行环境：managed venv `C:/Users/lenovo/.workbuddy/binaries/python/envs/default/Scripts/python.exe`。依赖 **PyMuPDF 2.2（2026-11-28 已实测装好，`import pymupdf`，旧名 `fitz` 已弃用勿用）** + PIL + pyyaml（后两者已有）。

冒烟实测（2410.06011v1，IEEE 双栏 survey，18 页）：文本层 4903 字符/页、150 dpi 渲染 1275×1650 约 0.3 秒/页、页面图文字清晰可读。两个实现注意点：①图注风格多样——IEEE 用 `Fig. 1.`、arxiv 模板用 `Figure 1`，structure.json 的图注正则必须同时覆盖；②双栏论文文本层按栏交错顺序输出，逐页文本仅供建材引用，章节归属判定以标题行 + 页码为准。

---

## 3. 任务包结构（runs/<task_id>/，每次运行新生成）

```
runs/<task_id>/
├── meta.json                  # 类型判定、页数、pdf 指纹、轮次
├── state.json                 # stage 路由：select-pending / crop-pending / draft-pending /
│                              #   review-pending / revise-pending / done
├── policy/skim-policy.md      # 本次运行的方针快照（版本以首行为准）
├── input/
│   ├── source.pdf             # 原件留档（只读）
│   ├── pages/                 # page-001.png ...（150 dpi 渲染，够看清图和排版）
│   ├── text/                  # page-001.txt ...（文本层逐页导出；供起草用，token 便宜）
│   ├── structure.json         # 章节树（标题/起止页）、图表标题清单（"Figure 3: ..."）、
│   │                          # 摘要全文、每页归属章节
│   ├── abstract.txt           # 英文摘要原文（评审判"换皮"用）
│   ├── selection.yaml         # selector 产出：逐页 {tier: must|optional|skip, reason} +
│   │                          # 必读图的 {page, bbox(归一化), caption_hint}
│   ├── chain.yaml             # 脉络链：问题→现有方法为何不行→核心思路→每步做什么→
│   │                          # 结果说明了什么（selector 副产物）
│   ├── assets/                # crop_figures.py 裁出的图
│   └── figures-manifest.json  # 每张图：页码、bbox/整页降级标记、图注、校验结果
├── draft/                     # draft.md + draft/assets/（物化后的图）
├── reviews/review-r<N>.yaml
└── revised/revised-r<N>.md
```

---

## 4. 角色划分与上下文控制（防爆上下文的关键）

| 角色 | 输入（任务包裁剪后） | 产出 | 视觉需求 |
|---|---|---|---|
| classify | structure.json 的章节树+摘要（纯文本） | meta.json 的 type | 无 |
| selector | 页面图（分批喂，每批 ≤10 页）+ structure.json | selection.yaml + chain.yaml | **有** |
| draft | chain.yaml + selection.yaml + 必读/可选页的 text/*.txt + figures-manifest + assets/ | draft/draft.md | 无（引用图但不看图） |
| evaluator | 粗读稿 + abstract.txt + chain.yaml + figures-manifest + **待核对的那几张图**（不是全部） | review-r<N>.yaml | **有** |
| reviser | 粗读稿 + review（意见自包含，禁读原文） | revised-r<N>.md | 无 |

- 编排器只做：派工（一次一个角色）、跑脚本、念脚本结论。任何核对、对比、统计不得用内联代码或叙述代替——能落 `python xxx.py` 的先落脚本。
- 子 agent 若实际无视觉能力，按 evaluator.md 的 **blocked 声明机制**降级 defer 并上报，编排器改派有视觉能力的角色。禁止凭文件名/上下文推断冒充"已看图"。
- 评审不读 selector 的分层推理过程（防锚定），只读 selection.yaml 的结果与理由。

---

## 5. 关键设计决定（本次讨论定案）

### 5.1 三档分层，理由入 manifest

selector 逐页标注：`must`（必读）/ `optional`（可选）/ `skip`（跳过），每页附一句话理由。
三档的用途不同：must 页 → 进粗读文档主体 + 标 bbox 裁图；optional 页 → 文档里一行带过（是什么、为什么可跳）；skip 页 → 不进文档。理由全部落 selection.yaml，评审核对"跳过理由是否成立"。

### 5.2 分类型 focus-profile（对应 retention-policy 的类型分节做法）

skim-policy.md 按论文类型分节，类型由 classify 判定，`uncertain` 即终止不许猜：

| 类型 | must 重点 | 明确降档 |
|---|---|---|
| model paper | 架构图、训练设置、数据集构成、主结果表 | 消融实验、逐项超参 |
| dataset paper | 构建/标注流程图、标注规范、统计表 | 下载格式细节 |
| experiment paper | 实验流程图、被试/基底模型、评价指标 | 单点参数敏感性 |
| survey | 分类框架图、各分支代表工作一览 | 逐篇摘要式介绍 |
| （v0.1 先做这 4 类，实跑中遇到新类型走 policy-gap 上报） | | |

### 5.3 脉络链是一句话的来源，不是凭空写

selector 在分层的同时输出脉络链（它本来就要看必读页，零额外成本）：
`问题 → 现有方法为何不行 → 核心思路（巧劲在哪）→ 每步做什么 → 结果说明了什么`。
粗读文档开头的骨架就是这条链；开篇白话段的核心思路必须取自链上"核心思路"节点，不许另行创作。

### 5.4 开篇白话段：只锁内容，不锁句式（模板=示例非格式）

文档开头用一小段白话讲清"解决什么问题、怎么解决的、结果如何"。句数不锁——短不是目标，能让人听懂思路才是；但也不许写成摘要换皮。三条内容要求（评审核）：
1. **信息超出摘要**——光读摘要写不出这段话；
2. **含机制思路**——"怎么做、巧劲在哪"，不只是做了什么；
3. **机制可溯源**——标注来源页码，页码真实存在（脚本查存在性，归属评审核）。

正反例（进 draft.md，传达标准靠例子不靠填空）：
- ✅ "把文档问答转成代码生成任务：让模型先写检索程序再执行取答案，而不是直接抽段落。"（含机制，摘要里没有）
- ❌ "我们提出了 X 模型，在 Y 基准上达到 SOTA。"（摘要换皮，零机制信息）

### 5.5 裁图：bbox 为主，整页兜底

- selector 在必读页上标 bbox（归一化坐标），crop_figures.py 按坐标裁。
- 校验三查：面积占比异常（<5% 或 >90% 警报）、跨栏切到邻栏文本块、不含图注区域。
- 可疑 → 打回 selector 重标，最多 2 轮；仍不行 → 降级整页插图（**宁整页勿错裁**）。
- `get_images` 只能取位图，矢量图必须走页面区域渲染——这是选 PyMuPDF 的根本原因。

### 5.6 粗读文档：块结构固定，各块长度由"讲清楚需要多少"决定，无篇幅概念

markdown 没有"页"，篇幅是结构的**结果**不是输入。块结构固定，但除导航外**不锁各块长度**——写到读者能懂为止，冗余另删：

```markdown
# 《标题》粗读
## 这篇论文在干嘛   ← 开篇白话段（见 5.4）：问题/思路/结果讲清
## 方法白话讲解     ← 核心块：平实语言把思路讲透，配裁图；术语首次出现必须解释；
   │                 原文一笔带过但理解必需的点必须展开讲（粗读与缩编的本质区别）
## 主结果           ← 关键数字 + 数字从哪张表/图来（必须与原文一致、可溯源）
## 逐节导航         ← 每节一行：是什么 / 读还是跳 / 为什么（唯一锁"一行一节"的块）
## 概念小注         ← 就地解释不了、需单独交代的背景概念（可选块，标注"背景补充"）
```

机器校验查结构（块齐全、导航一行一节、页码溯源存在），不查任何字数。臃肿与过度压缩都走评审意见（信息密度、可懂性两个维度对着查），不设数字红线。（先例警告：content-abridge SKILL.md 明确"30k 是机械判据不是目标长度"——本包不重蹈。）

### 5.7 评审维度与三分类

维度：①**可懂性**（达标线：只读粗读稿的人能复述论文思路；术语未解释就使用 = must-fix）；②脉络与正文一致；③开篇段三条件（含**摘要换皮判定**：对照 abstract.txt 语义比对，换皮=must-fix）；④分层理由成立性（optional/skip 是否误判）；⑤图文一致（说"图 3 是架构图"必须真看图核）；⑥信息密度（双向：过度压缩导致看不懂、冗余凑字都算）；⑦事实溯源（数字/结论与原文一致）。
三分类沿用：must-fix / defer / no-fix；policy-gap 单列上报。循环 N=3，无 must-fix 提前终止。

### 5.8 铁律：讲解型边界（与 content-abridge 的本质区别）

**放开的**（粗读是讲解，这是它存在的意义）：通俗化转述、重组结构、术语就地解释、难点就地展开——全面允许。

**仍锁死的**（事实不添加）：
1. 数字、结论、实验结果必须与原文一致并溯源到页码，一个不许编；
2. 背景补充只许**解释原文已有概念**（术语是什么、领域常识铺垫），不许引入原文没有的事实（新方法、新数字、新结论）；拿不准是不是"事实"→ 不写，上报 policy-gap；
3. 不评价论文好坏、不添加原文没有的观点；
4. 输出中文，专有名词/模型名/基准名保留英文；**目标读者 = 同领域但未读过该文的人**：领域常识可直接用，论文自造的术语必须解释。

---

## 6. 机器校验清单

| 脚本 | 查什么 | 不过则 |
|---|---|---|
| crop_figures.py | bbox 合理性（面积/跨栏/图注） | 打回重标（≤2 轮）→ 整页降级 |
| verify_structure.py | 块齐全、导航一行一节、开篇段页码存在、句长上限 | 打回重出 |
| verify_assets.py | 图引用可解析、无未引用图、引用图均在 manifest | 打回重出 |
| validate_review.py | 评审 YAML schema（字段/枚举/id 唯一/单一文档） | 打回重出 |
| aggregate.py | defer/policy-gap 跨任务频次聚合 | count≥3 人工裁决升方针 |

---

## 7. 边界与风险（v0.1 明确不做 / 待实测）

| 风险 | 处理 |
|---|---|
| 扫描版 PDF（无文本层） | v0.1 拒绝：unpack_pdf.py 检测文本层字符量 < 阈值即终止报告（后续可接 PaddleOCR 路径，content-abridge 的 convert_paddle.py 有先例） |
| 双栏排版 bbox 跨栏 | crop_figures.py 用文本块相交检测拦截，打回重标 |
| 子 agent 无视觉能力 | blocked 声明机制（evaluator.md 既有先例） |
| pip 安装静默卡 | 已排除：2026-11-28 实测 pypi.org 源装 PyMuPDF 2.2 成功，`import pymupdf` 验证通过 |
| selector 上下文（30+ 页图） | 分批喂（≤10 页/批），批间只传 YAML 结果不传推理过程 |

---

## 8. 验收标准（第一篇实跑）

1. 一篇真实 arxiv PDF 端到端跑通，产物为块结构粗读文档；
2. 开篇段经人工确认"读完摘要写不出来"；
3. **可懂性验收：未读过原文的人（或用户本人）只读粗读稿能复述论文思路，且读的过程中没有卡壳的未解释术语**；
4. 逐节导航的"跳"判定人工抽查 ≥90% 认可；
5. 裁图无切字/无错图（或降级整页有据）；
6. 校验脚本的打回路径至少实测触发一次（故意构造坏输入验证拦截）。

## 变更记录

- v0.1（2026-11-28）：初稿。基于与用户的三轮设计讨论定稿：五块无篇幅结构、一句话三条件不锁句式、bbox 裁图、评估全子 agent+输入裁剪、脉络链为 selector 副产物。待用户审定。
- v0.2（2026-11-28）：定位纠偏（用户指正"为了短而短无意义"）：粗读=通俗讲清楚、读者无难点，短是删冗余的副产品不是目标；开篇"一句话"改为"开篇白话段"（句数不锁）；文档结构改为块结构，方法白话讲解为核心块（难点就地展开），新增可选"概念小注"块；铁律改为讲解型边界（放开通俗化转述与术语解释，锁死"事实不添加"）；评审新增可懂性维度、信息密度改双向核对；验收标准新增可懂性条款。
- v0.3（2026-11-28）：方法论定案（用户"重组自由，尺子不乱"）：讲解按逻辑链重组不跟随原文叙事顺序，原文顺序只入逐节导航；取舍按"读者理解思路所需"不按原文篇幅占比，不面面俱到要有重点；skim-policy 升 v1.1（铁律 8）、draft.md 加重组规则、evaluator 可懂性维度加叙事绑架检查。
- v0.4（2026-11-28）：公式渲染纠偏（用户验收 task-002 指出"公式没用 LaTeX"）：根因两层——draft 角色文件允许围栏代码块存公式，draft agent 写出 unicode 伪数学；build_doc.py 无数学渲染管线。修复：build_doc.py 内嵌 KaTeX（scripts/vendor npm 安装，woff2 字体 base64 内嵌，单文件离线可开，渲染 $...$ 与 $$...$$）；draft.md 判断规则 9 与输出契约改"公式一律 LaTeX 标记，禁 unicode 伪数学代码块"；evaluator 渲染抽查维度加 KaTeX 渲染核对。
- v0.5（2026-11-28）：行内记号纠偏 + 流程纪律修正（用户"禁止人工后补，是 agent 还是程序的问题"）：诊断定案——规则缺口为主因（旧规则只覆盖块级公式且指定围栏代码块载体，agent 按规则产出伪数学属合规），机制无兜底为次因（校验脚本不查数学写法）；agent 无责。修复：①新增 scripts/check_math.py 伪数学机检（剥代码块/数学段后查裸希腊字母、括号上标、E_q、‖、~N( 等，exit 1 打回），接入 SKILL.md 路由表与 scripts/README.md（起草/修订后三道机检）；②draft.md 规则 9 明确"正文行内数学记号同管"；③撤销编排器手改的 draft.md/revised-r1.md（恢复 agent 原始产物），派 reviser 子 agent 重跑修订链产出 revised-r2.md，三道机检 + 内容 diff（只改记号不改内容）通过后重建 HTML，浏览器实开验证行内/块级公式全部渲染。
- v0.6（2026-11-28）：前置知识准则定案（用户提出"需要什么讲什么"，以 VAE/位置编码对照 + 多组件大模型论文为触发）：①draft 判断规则新增规则 9"前置知识=下游依赖闭包"——先圈依赖再写、指不出下游引用的句子删掉、通俗讲机制+术语锚点（讲的方式通俗、叫法与原文一致，读者精读/搜索能接上）、闭包内可细闭包外不讲；配 VAE 正反例实感对照（讲少=卡壳、讲多=搬 ELBO 推导/文献脉络）；②draft 判断规则 10（原规则 9 呈现规则顺延，全包交叉引用已同步改号）新增"多组件模型→总览图+数据流顺序+依赖驱动展开+辅助组件一句话"；③evaluator 可懂性维度加前置知识双向核对（讲少卡壳=must-fix，讲多搬运=must-fix，术语锚点错位=常规意见）；④examples.md 新增第 7 节前置知识闭包正反例与多组件对照。
- v0.7（2026-11-28）：段落墙机检定案（用户"限制太死板怕有副作用"纠偏）：否决"超 300 字 = 打回"硬规则（误伤合法线性段、并列点机器判不了、Goodhart 激励剁碎正文），采纳折中——verify_structure 加单段超长 **WARN**（>250 字符，图注/表注豁免；只量长度不判结构），evaluator 维度 8 加裁决规则（有列表/表格对应结构→must-fix 升级；线性叙述→pass 不许硬拆）。定标自实跑分布：两处真实段落墙 283/506 字符全覆盖，r3 报 2 条 WARN、r4 零 WARN（拆解后），信号干净。先例：verify_assets"裁而不用"WARN→评审裁决（fig-003）。
- 附带发现（存量，不属本次改动）：task-001 旧稿过不了现行 verify_structure 硬性契约（无速览卡、导航不在末尾、§ 小节锚点不在 structure.json）——它产出于契约收紧之前；重跑 task-001 才会合规。
- v0.8（2026-11-28）：task-003 实跑（LoopRes，arXiv 2611.31094，17 页 method）暴露两处机制缺口，均修脚本/契约、非稿子问题：①crop_figures.py 整页兜底分支（bbox=null）落盘了 assets/fig-NNN.png 但 manifest 漏登记 file 字段，verify_assets 按 file 匹配必判"manifest 之外的图"——fallback 条目与"必须被引用"规则自相矛盾，稿子怎么写都过不了。修复：fallback 分支补 entry["file"]。②selector.md 输出契约把 chain 并入 selection.yaml 顶层三键，而 draft.md 输入契约要求独立 input/chain.yaml（task-002 先例即独立文件），draft 按契约报错终止——角色文件互相矛盾。修复：selector.md 输出契约改为两文件（selection.yaml: pages+figures；chain.yaml: 脉络链），SKILL.md 角色表同步；另把 SKILL.md 速查里 draft/draft.md 省略写法改全路径（脚本按 CWD 解析，本轮 verify_structure/verify_assets/build_doc 三处均因此误报"找不到文件"）。task-003 端到端结果：裁图打回 2 轮（fig-002 正文覆盖 45%→修正；fig-003 图形本体仅 3.2% 面积，双硬约束无交集，按契约主动降级整页）、三道机检一次过、评审 r1 即 pass（must-fix 0、defer 4）、KaTeX 三条公式 + 4 图渲染逐屏截图核对通过。
- v0.9（2026-11-28）：task-003 二次返工轮（用户两条新反馈）：①公式对比与 loop 歧义 → draft 带修订简报重出 r2（残差流公式注明"原文未给"并两条并列对比；"先把'圈'讲清楚"前置节 + 沿层/沿圈两轴 + iterate 就地解释 + fig-002 四面板逐个机制句 + 残差窗口精确为"前 W 圈+当前圈"）；评审 r2 pass。期间 verify_assets 抓到 r2 初版丢 fig-002 引用（裁而不用 WARN → 打回补回）。②fig-003 整页降级被推翻：selector 降级依据（"圈入图注后覆盖超 30%"）不成立——真正元凶是 PyMuPDF 把图内标签（prelude/core/coda，5–7pt）与图注合并成块、图注续行不以 "Figure N" 开头，被误判为正文。修复 crop_figures.py：块内最大字号 < 页面正文众数字号 −0.5 一律豁免（正文 10pt / 图注 9pt / 图内标签 5–7pt），fig-003 恢复精确裁图（Figure 4 本体+图注，ok=4 fallback=0），稿文与图终于一致。③评估机制回答用户"怎么发现讲解的人没读懂"：evaluator 输入契约加 must/optional 页 text/，新增两条判断规则——机制讲解段换皮检测（句级对照原文：同义替换+保留原文句式/信息排序 = 没读懂强信号 = must-fix；真懂 = 重新因果化；豁免术语锚点/数字页码/定义性引用）与术语先用后定义（must-fix）。
- v1.0（2026-11-28）：裁图裁决架构改造（用户拍板"直接用当前论文实验多模态子 agent"）——crop_figures.py 从"裁决者"降级为"测量员"：只做确定性测量（面积/正文覆盖/字号分布/图注查找/表格检测），超参考阈值只记 advisory 不判 SUSPECT，exit 2 仅限机械错误（页码越界/坐标非法）；语义裁决归新增的裁图验收 agent（逐图看 PNG 成品判 ok/suspect + 理由，产 input/crop-review.yaml；suspect 打回 selector 重标 ≤2 轮，第 3 轮降级整页）。契约同步：SKILL.md 速查与角色表、scripts/README.md、selector.md 打回条款。**task-003 实验结果**：首轮验收即抓到两处几何校验全部漏掉的真实缺陷——fig-001 底边切进 Abstract 标题+正文（测量器仅报 3.6% 覆盖，字号豁免误伤 9pt 摘要正文，测量口径存在已知盲区）、fig-004 表格末行被底边拦腰切断（几何测量无感，"边缘切断"只能看图发现）；selector 重标 → 重裁 → 复检 4 图全 ok。已知的测量器盲区（摘要/图注同字号正文误豁免、边缘切断检测缺失）由验收 agent 兜底，不修脚本——这正是分层的意义。
- v1.1（2026-11-28）：①用户验收确认 r2 的"先把'圈'讲清楚"讲解质量跃升，追问"怎么做到的"——提炼为 examples.md 第 8 节正反例（task-003 r1/r2 真实对照，可迁移四步：回原文核实术语 / 定义前置 / 抽象结构显式化为心智模型 / 就地解释+澄清句排误读）。②用户提议"原文没画图的公式对比可补手绘 SVG"——draft.md 规则 10 扩触发场景（公式机制对比 → SVG 并排示意图，触发判据仍是"内容有对应结构"）+ 编者标注硬护栏（缺"编者示意图，原文无此图"标注 = 冒充原文图，按脱链创作处理）；evaluator.md 维度 8 补示意图核对（编者标注 + 机制正确性，画错 = must-fix）、must-fix 清单同步。机制层零改动：包初版预留的 verify_assets diagram-*.svg 白名单（XML 解析校验）与 build_doc svg mime 内嵌直接可用。task-003 实战：draft agent 产出 diagram-residual-vs-attnres.svg（6,340 字节，左右并排：标准残差流固定加法 vs AttnRes 打分加权，底部结论条），定向评审 pass（机制逐项对照 Eq.1 通过、无脑补、编者标注在位），三道机检全过（5 处图引用），HTML 重建 1,284 KB，渲染实开核对通过。
- v1.2（2026-11-28）：配图标准定案（用户追问"编者图会不会泛滥/晦涩难懂没法定义"）——核心翻译：图承载关系、表承载对比、文字承载叙述，"晦涩难懂"不是配图理由，关系结构才是。draft.md 规则 10 落"编者示意图三道门槛"（全过才画，论文原图不受限）：①来源档位（原文有图禁止重画）②必要性三查（关系结构 ≥3 对象 / 依赖闭包下游 ≥2 处引用——判据就是数引用 / 无载体重叠）③数量闸门（一篇 ≤1 张，第二张须评审裁决降级）。evaluator.md 维度 8 补必要性裁决条款（数不出引用 = must-fix 拆图降级回文字）。examples.md 第 9 节正反例：正例 = task-003 残差流对比图（4 处下游引用，全过）；反例 = 两轴画图（引用数不出，列表已承载）与 Table 1 重画柱状图（载体重叠）。判断时机：事前决定（draft 写到位置时定）、事后裁决（evaluator 按门槛核）。
- v1.3（2026-11-28）：三道门槛 A/B 实验落地（用户拍板"用全新的子 agent 跑一下，担心图泛滥"）——派零记忆 draft agent（prompt 绝对中性：不提图、不提历史反馈）对 task-003 同一论文从零起稿到 ab-test/draft-ab.md。结果：①**图泛滥防住**——全新 agent 画 0 张编者图，报告里主动引用三道门槛拒绝（"原文有 Figure 2c/d 禁重画""无 ≥3 对象关系缺口未过门槛"）；②机检抓 1 处真违规——开篇卡页码写 (p.1, p.2) 违反输出契约 (p.N) 单页格式，verify_structure 正确 FAIL；契约补一句"单页码、跨页取主出处"（v1.3）消歧义；③老问题部分复发（最有价值的发现）——Eq.1 未进正文（AttnRes 塞进概念小注）、"先把圈讲清楚"式前置节未再现（loop 雏形定义在 17 行、精确定义 60 行，轻度先用后定义），证明讲解质量层的改进源自用户验收反馈、规则文件兜不全，需 evaluator→reviser 闭环接住——若走正式流程，可懂性维度（先用后定义 must-fix）应能抓出。新数字 fact-trace 全部真实（12,000 步/lr 3e-5/235B 原回复 p.4；AIME25 14.6→27.9 为 Table 1 SFT vs LoopRes 真实分数）。实验稿保留 ab-test/ 目录作记录，正式稿 draft/ 不动。
- v1.4（2026-11-28）：task-004 全流程实跑（Competing Learning in Hybrid Architectures，arXiv 2610.26830，26 页 method，无编号章节）——新规则首次完整走闭环。流水线各环节：①下载遇 schannel TLS 握手失败（直连 arxiv.org 不通），python requests 经 export.arxiv.org 镜像成功（599,711 字节）；②selector：must 12 页/optional 2/skip 12，10 张图全裁（task-003 的 2.5 倍），chain.yaml 5 节点；③裁图验收 agent 首轮抓 2 处几何无感的边缘切断（fig-009 底边切 x 轴标题、fig-010 顶边切子图标题）→ selector 逐行墨迹重标 → 复检 10 图全 ok（混合方案第二次验证价值）；④draft：7/10 选图（裁而不用 3 张给理由）、0 编者示意图（三道门槛主动拒绝）、主动抓出 chain.yaml 两处数字不符；机检 FAIL 一次——无编号章节论文导航行自创 §N 锚点，契约要求以章节标题开头，打回修正；⑤evaluator/reviser 2 轮闭环：r1 抓 3 must-fix（解冻分水岭写反：125 是冻结步数阈值、解冻统一第 500 步；CSR 例外与 Table 1 矛盾；NoPE 先用后定义）→ reviser 修后 r2 又抓 4 条（对照基线"保持冻结"被 instruction 带错、510M 也是 CSR 例外——错误源头在 instruction 本身，评审对照原文纠正；小节标题"解冻时机定生死"构成事实不一致；L82 列表升级）→ r3 全过 pass。⑥build_doc 1,269 KB、7 图内嵌，渲染逐屏抽查通过。defer 2 条留聚合（E-005 GDN/GLA 重复、E-006 上游 chain/selection 数字污染：八个规模→六个、Recall 36.14/36.09→38.14/36.50、Qiao et al. 2020→2026、36M→3.6M——selector/draft 层的数字错误需要 fact-trace 前移到 selector 产出环节）。
- v1.7（2026-11-29）：走例规则定案（用户验收 task-004 r3 后追问"这种类似的情况该怎么避免，修改 agent 文档？增加正负样例？"）——失效模式命名：**符号化转述丢弃原文自带的例子**（层检索能力分数段只剩 $x^A$/$x^B$ 抽象记号推导，而 Figure 1 图注自带 "As an example, the sequence to copy is '123'…" 具体例子被稿子丢掉）。三层落地：①draft.md 新增判断规则 11——机制讲解必须落地为走例，先回原文找作者自带的例子（图注/示例段/图内具体输入），有则必用、无则构造最小走例（符号代入具体值，不引入新事实），自检判据"读者能不能拿一个具体输入在脑子里跑一遍"；走例默认文字/列表承载，原图在旁不画新图（规则 10 反向护栏）。②evaluator.md 维度 1 加走例缺失检查（通篇符号推导无实例化 = must-fix；专查原文自带例子被丢弃，信号词 As an example / for instance / consider；豁免一眼即懂的一句话机制）+ must-fix 清单同步。③examples.md 第 10 节正反例：反例 = task-004 r2 抽象段（三条病根）；正例 = r3 四步走例（先找例子/代入具体值逐步走/结尾收拢直觉/不画新图，可迁移四步）。本规则由用户验收反馈驱动，与 v1.3 A/B 实验结论一致：讲解质量层规则由 evaluator→reviser 闭环兜底执行。
- v1.8（2026-11-29）：task-005 用户手机端验收抓出两缺陷——①**渲染器有序列表盲区**：build_doc.py 列表正则只认 `-`/`*`，`1.`–`4.` 有序列表整块落进段落缓冲拼成段落墙；md 源码本身规范（评审与机检均无责），但编排器渲染抽查 5 屏恰好全落在无序列表区未撞见。修复：LI_RE 之外新增 OLI_RE（`^\d+[.、]\s+`），列表处理统一支持 ul/ol 及类型切换闭合重开，CSS 补 ol。渲染抽查教训：抽查必须**覆盖稿内出现过的每一种块类型**（有序列表/表格/公式/图片/引用），不能随机翻屏。②**三道关口段换皮**：用户指出"照抄原文没有自己的思想"——对照 p.4 属实（同义替换+信息排序逐条对应原文 Safe inheritance/Autonomy attribution/Reliable verification 三段）。机制根源：E-001 instruction 内嵌素材本身是再翻译，reviser 照搬，评审 r2 查换皮时拿 instruction 当对照物而非回原文——锚定在待检对象上。修复：三道关口段重新因果化重写（三关口收拢为"证据链三环：改变不坏/改变归 AI/变好可验证"，反例降为支撑，术语补英文锚点），r2 稿经机检全过重建；evaluator.md 新增"修订验收换皮检测对照物纪律"（对照物必须是原文 text 层，instruction 素材不算数）。
- v1.9（2026-11-29）：综述粗读模式定案（task-005 用户验收驱动，三轮讨论：①"综述该怎么粗读"→三层结构；②"框架不变、变的是每部分介绍"（春夏秋冬比喻）；③"你的意见"后拧三条螺丝）——policy v1.5：survey focus-profile 落"三层讲法"（地图层/基石层/补丁层），铁律 8 加 survey 例外（综述分类框架是作者的逻辑贡献，照原文走不重组）；基石选取 = 综述自己点名（用户拍板，不搞节点配额）；素材三通道按优先级（本地粗读库 > 一手 PDF > 互联网搜索仅辅助理解对应论文，不进正文机制/数字——用户拍板）。追加三条（用户征询意见后采纳）：①框架类型先判断，论证式地图的跨章节因果线拎出来当主线；②基石诚实降档（不在库内且不下载 → 综述介绍 + "本粗读未读原文"标注，禁二手补机制）；③补丁句写不出"补了哪个洞"降级纯导航句，硬编机制 = 疑似编造 must-fix；④survey 逐节导航升级为行动清单（基石=读/补丁=选/边缘=跳）。selector.md 加 survey 附加职责（chain.yaml 追加 foundations 节，≤8 条，综述没点名不自己提名）；draft.md 规则 3 加 survey 例外（框架走原文 + 三层差异化 + 禁复读逐篇几句话）。task-005 已按旧口径跑完（有立场段无 foundations 节），下篇综述按新口径执行；本轮 HCI 段落重排（三条 Observation 拆列表/走例分段/公式逐项 bullet）已重建报告。
- v1.9 追加（同日，用户追问"基石可能有多篇，全挤一篇综述稿不太好"）：基石不内嵌——综述稿当索引页，每篇基石只给定位段（≤5 句），完整机制讲解归基石论文各自的独立粗读档（独立 task 走 method 流水线），综述稿末尾附基石粗读档清单（已有档链接/未产标待产）。一篇综述 = 1 份综述粗读 + N 份基石粗读的组合，文档体量与复用性同时解决；这也是"本地粗读库检索"通道的产品形态（综述点名 → 查库 → 有档链接、无档排产）。
- v2.0（2026-11-29）：多模块拼接段拆段规则（task-005 用户手机端追问"大量这种一坨文字，为什么每次都会到这个问题？skill 没有生效？"）——根因三层：①draft.md 规则 10 匹配表只有"逐项枚举→列表"，没覆盖"定义 + ≥2 走例 + Finding/警示"这种多模块拼接；②evaluator.md 维度 8 的 WARN 裁决标准把"定义→走例→Finding"归为"线性叙述 pass"（r1 E-011 亲口裁决"不许为消 WARN 硬拆"）——规则本身就是错的；③verify_structure.py 的 WARN 提示文字也写着"线性叙述 → pass，不许硬拆"，给评审错误心理暗示。机检其实生效了（6 段 WARN：L112=313/L114=253/L126=309/L132=274/L134=292/L148=274），是裁决层放的行。三层修：draft.md 匹配表加"多模块拼接→分段+标签化，并列走例≥2→列表"；evaluator.md WARN 裁决分三类（逐项枚举未列表化 = must-fix / 多模块拼接未拆 = must-fix / 单一模块纯线性 = pass），判据换"段内有无语义模块切换"；verify_structure.py 提示文字同步改。task-005 实操：6 段全部重排（定义独立段、走例 bullet、Finding 加粗独占段）+ 2 段短拼接（L135/L148 警示+Finding）顺手拆，机检 WARN 归零、窄屏实拍 L1 段定义/两走例/Finding 层次分明。
- v2.1（2026-11-29）：短拼接段机检补盲（task-005 用户再抓 B0 段"全部挤压在一段"——L27 仅 172 字符，250 字符阈值天然漏掉）。根因：v2.0 只修了 draft/evaluator 规则与 WARN 提示文字，机检检测器仍只量长度。修：verify_structure.py 加第二类信号——≤250 字符 + ≥2 页码引用 + ≥2 模块切换词（走例/同理/Finding/警示/类比/例如/一是/二是/反例/原文自带/特征风险/分界线/好类比）→ 同出 WARN 交评审裁决。定标实证：task-003/004 历史稿 0 误报；task-005 修前备份精准命中 9 段（原 6 超长 + B0 L27 + L124/L130 两处短拼接），修后 0 告警。稿件侧：B0 段拆为定义段 + 两走例 bullet + 引出句。本案说明"规则收紧"必须配套"检测器覆盖"，否则短于阈值的同类病仍漏。
- v3.0（2026-11-29，用户问"怎么可以治本呢？？？"）：段落墙问题架构级根治（前三次 v1.8/v2.0/v2.1 都是补症状，用户连抓四次后要治本）。根因诊断：四层各自猜——draft 自由写作段落靠随手回车；verify_structure.py 自己模拟段落拼接；build_doc.py 另有一套拼接逻辑（两套必然分叉，有序列表 bug 即活证据）；评审看 md 源码看不到用户手机画面。每次补丁只是给"猜"加启发式，必有下一个盲区（250 阈值漏 172 字符 B0 段）。三层治本：①**单一真值源**——build_doc.render() 加 report 参数，渲染时同步产出 structure-report.json（每段源行号/字符数/角色标签）；verify_structure.py 直接 import 渲染器在内存生成报告做硬校验，检测对象 = 用户看到的 HTML <p>，不再自己模拟拼接。②**一段一角色硬契约**（draft.md 规则 10 + 机检 FAIL 级）：段首必须自报角色（定义/走例/机制/Finding/警示/反例/类比/总结），>120 字符无标签 FAIL、一段 ≥2 角色 FAIL、>250 字符 FAIL；删掉 v2.0/v2.1 全部启发式（MODULE_SIGNALS/PARA_WARN WARN 裁决）；evaluator.md 维度 8 改查"标签与内容是否相符 + 过度结构反向护栏"，不再裁决段落墙。③**成品验收看手机**——evaluator.md 维度 10 + SKILL.md 打包段加 ≤390px 宽度截图硬要求。回归验证：task-005 修前备份抓 10 处（6 真段落墙 + 4 拼接）、修后稿 0 处；task-004 旧稿抓到 1 个真 256 字符段落墙（非零误伤）；task-003 旧稿 13 处均为"无角色标签"（契约升级预期，零段落墙误报）。task-005 终稿补 5 处角色标签、拆 2 段才过新机检——证明契约在真稿上可执行。
- v3.1（2026-11-29，用户问"某个章节下面堆积内容非常多，但为了统一格式又要一致，该怎么解决？交给评估 agent？章节太多拆成多节、每节选适合的格式？"）：章节拆分硬契约（用户拍板"全做并返工 task-005"）。用户诊断成立——实测 task-005「主框架」一个 h3 直接下属 49 行/3361 字符（B0–L5 六级全塞一起）、「量尺」18 行/1169、「B0 天花板」14 行/1155，窄屏一屏装不下、找不到锚点。三处落地：①build_doc.py 补 H4_RE + `<h4>` 渲染 + CSS（左侧色条小标题）——不补的话 `####` 会被当普通段落渲染成裸文字（与有序列表 bug 同类）；render 时同步产出 sections 统计（每个 h2/h3/h4 直接下属的非空行数/字符数/列表项数，遇下一个标题即结算——拆成 h4 后原 h3 自动变轻）。②verify_structure.py 加 check_section_bulk：h3/h4 直接下属 >12 行或 >800 字符 → FAIL 要求拆小节；h2 是块容器不查（逐节导航 39 项整块是行动清单特例）。阈值定标自实测：超限三节 14/1155、18/1169、49/3361；正常节 11/713、11/720、7/662——恰好分开。③draft.md 加"一节一主题硬契约"：写作时就按主题切 h4，每节一个独立主题、标题自带主题词（禁"细节/补充"空标题），节内格式按角色从既有形态选（定义=段落/并列走例≥2=列表/对比=表格/公式=LaTeX），不新增渲染器不支持的新形态。明确否决"交给评估 agent 拆"——与 v3.0 同源：评审看 md 源码、reviser 禁读原文，事后拆不动；评估只查"节标题与内容是否相符、节内格式与角色匹配"。返工 task-005：三节拆出 14 个 h4（B0 三节 / 量尺三节 / 主框架八节），机检三道全过、HTML 3685 KB 重建、窄屏实拍 h4 层级清楚；稿子备份 revised-r3-presection-backup.md。踩坑记录：render 里 `report.setdefault("sections", ...)` 遇调用方预置空列表不生效，机检一度全绿——改无条件赋值后才命中预期三节，已验证正反例。
- v3.2（2026-11-29，用户读者视角反馈："读者会关注里面介绍的论文是 2024 还是 2026，大家关注距离现在最近的；关注的不是提升了多少，而是每篇文章怎么做的"）：survey 基石层加时间轴与机制优先两项硬契约，并修掉由此暴露的窄屏表格缺陷。①selector.foundations 字段 `role`→`how`、新增 `year` + `year_ref`——年份唯一来源为综述 References 文本层（`input/text/page-NNN.txt`，带 (p.N [n]) 出处），禁凭记忆/arXiv 编号/联网猜，找不到写"原文未标"；`how` 写机制不写定位话术与涨点数字。②policy v1.6/draft/evaluator/examples 第 11 节同步：基石清单表头固定五列（基石论文/年份/出处/怎么做的/独立粗读档）、按年份倒序（新→旧）、成绩数字只进主结果块。③verify_structure.py 加 check_survey_foundations（表头五列、年份格式、出处双标、机制列禁成绩百分比、倒序）FAIL 级。④**渲染器响应式表格**：原五列表格在 390px 窄屏挤成竖排（"怎么做的"列几乎不可读，直接毁掉本次诉求）——build_doc.py 表格输出改 thead/tbody + td data-label，CSS @media (max-width:600px) 转卡片式（每格显示"列名："），所有表格受益；机检不受影响（只动表格 HTML，段落报告逻辑不变）。返工 task-005：8 篇基石逐条回 References 核年份（Gödel Machine 2003 / Voyager 2023 / Gödel Agent 2025 / 其余 2026），chain.yaml + 终稿重写，正文定位段补年份与出处，L5 三案例段成绩数字撤回主结果；三道机检全过，HTML 3688 KB 重建，390px 实拍卡片式清单逐条可读。稿子备份 revised-r3-preyear-backup.md、chain.yaml.pre-year-backup。
- v3.2 修复（同日，用户手机截图"这个格式怎么损坏了？？？"）：v3.2 的响应式表格 CSS 用 `table` 全局选择器，把三列速览卡也切成卡片式——空表头渲染成刺眼的"："、每个单元格一块，用户视为格式损坏。根因：卡片化按"是否窄屏"一刀切，没按表格列数分流。修：渲染时按列数给表加 class，仅 ≥4 列标 `wide`，CSS `@media` 选择器限定 `table.wide`；三列速览卡等紧凑表保持原表格。390px 实拍两处复核：速览卡恢复三列、基石五列仍卡片式且每格带字段名。
- v4.0（2026-11-29，用户："主要是我担心的是后续每种类型补充的内容会越来越多…内容越来越多，就会注意力稀释，越来越没有针对性" + "今天时间很多，想做的彻底一点"）：**通用层与类型层分离**——架构级调整，不是再加一个检测器。
  - 问题诊断（基于磁盘真实状态）：真正的稀释不是"文件变多"，而是"类型特例插在通用规则中间"。draft.md 规则 3 讲通用的"重组自由"，后半段塞综述的三层讲法；examples.md 长到 19.7KB / 11 节，method 走例与 survey 基石清单混排，每次用户反馈只追加不删除，已成"反馈博物馆"。更硬的证据：实跑 5 个任务覆盖 4 种类型（survey×2 / model×1 / method×2），其中 **method 跑了两篇，方针里却根本没有 method 这一节**（只有 model/dataset/experiment/survey），两次都靠通用铁律 + 就近套 model 在跑，无明文契约。
  - 定案：**按稳定性分层，不按类型复制**。"拆五套完整 agent 文档"被否决——分层/裁图/起草/评审/修订流程是共用的，复制五份会让"一段一角色"这类通用规则改一处同步五处，比稀释更致命（v3.0 重构正是为消灭两套逻辑）。
  - 落地：
    ① 通用层 `skim-policy.md` v2.0 = 定位 + 价值排序 + 9 条铁律 + 类型路由表（含判定信号列）+ 未知类型 + 文档维护纪律 + 压缩的变更记录；15.8KB → 7.2KB。铁律 9 的执行细则下沉 `draft-structure.md`（原先方针与 draft 规则 10 双份维护同一批规则）。
    ② 类型层 `types/`：model / **method（新写）** / dataset / experiment / survey 各一份，统一结构「判定信号 → focus-profile → 讲法骨架 → 对 selector / 对 draft / 对 evaluator → 变更记录」。原先散在 selector 的 survey 附加职责、draft 规则 3 的 survey 例外、evaluator 维度 9 与年份溯源，全部等价迁入 survey.md。method 契约从 task-003/task-004 两次实跑提炼：机制三件套（改了什么/为什么这样改/怎么验证）、公式必带走例、术语前置、消融是证据链不是附录、与 model 的边界（主结果对比对象是整体模型还是消融自己）。
    ③ 角色文件通用化：selector / draft / evaluator / reviser 只留通用流程 + 一行指针"类型要求见快照 `## 对 <角色> 的要求`"；draft.md 拆出 `draft-structure.md`（一段一角色、一节一主题、配图三道门槛、公式 LaTeX、走例契约），17.8KB → 8.5KB + 8.8KB；evaluator 十个维度改为小节 + bullet（原维度 1 是一整段 1500 字，混了可懂性/术语/叙事绑架/换皮/走例/对照物/前置知识七件事）。
    ④ 示例分家：`examples.md`（19.7KB / 11 节）拆为 `examples/common.md`（5 条通用形态）+ `model.md`（2）+ `method.md`（3）+ `survey.md`（2），原文件移入 `examples/archive/examples-v3-legacy.md`；**每类型 ≤3 条、common ≤6 条**，超了必须新替旧或归档。
    ⑤ 机制层：新增 `compose_policy.py`（按 type 合成任务包快照 = 通用层 + 该类型，滤掉其余四类、维护纪律与变更记录；可选 stage 参数再裁到该角色——survey 全量 186 行/14.6KB，stage=draft 裁剪后 131 行/10.2KB）；新增 `verify_docs.py`（骨架完整 / 体量红线 160 行·20KB / 类型词散落 / 示例上限 / 废弃路径）。SKILL.md 补"每个角色读哪些 references 文件"固定清单——角色读的份数与类型总数无关，这是"注意力不稀释"的可检查承诺。
  - 防复发三条写进 policy §3（机检可执行）：类型规则只许待在 types/（角色文件出现 survey/综述/基石/foundations/stance 等词 = FAIL，`types/` 路径行与 YAML dimension 枚举行豁免）；单文件超 160 行或 20KB 必拆；变更记录每条 ≤2 行，演进细节归本文件。
  - 验证：task-005（survey）旧快照备份为 `skim-policy-v1.6-backup.md`，新快照重建后三道机检全过。task-004（method）暴露历史稿从未过 v3.0/v3.1 契约（10 处：8 处长段无角色标签、1 处 256 字符段落墙、1 节 17 行/1590 字符），顺手按新契约返工（备份 `revised-r3-prev32-backup.md`），过程中发现两个真缺陷：(a) **公式块被当叙述段落计入报告**——>120 字符的公式必被"长段无角色标签"误杀（task-004 Eq.6 命中），修 build_doc：整段 `$$...$$` 输出 `<div class="math-block">` 且不进段落报告，公式不该有角色、也不该被拆；(b) verify_structure 的 OK 文案对 method 也印"survey 基石…通过"，改为按 meta.type 显示。返工后两任务全绿，390px 实拍 KaTeX 公式渲染正常、`**类比**：`/`**Finding**：`/`**分界线**：` 标签与三个 h4 小节的层级清晰。
- v4.1（2026-11-29 晚，用户："能现在做的就现在做；需要更多论文才能定方案的可以晚点"）：**修掉四个"机检不可信"的机制缺陷 + 补两个空转通道**，全部基于磁盘实测，不做推演。
  - ① **导航锚点误杀（verify_structure）**：根因是 unpack 的罗马数字正则把 IEEE 子节 `C. Challenges` 的 C 当成顶层编号（C 也合法罗马数字 100），structure.json 里没有 `II.C`；而 `valid_nav_anchor` 匹配到 `§` 分支后只比编号集合、**不回退标题**，task-001 12 处合格导航被判 FAIL。修：编号命中 → 父编号命中（§III.A 有 III 即可，结构提取本就会漏子节）→ 标题前缀命中，三级回退。task-001 锚点失败 12→0，五任务全零。
  - ② **unpack 子节编号**：单字母 A–H 编号拼到最近顶层章节（`II.C`），`page_sections` 的 hits 同步用拼接后的编号（原实现拿原始 num，逐页候选仍显示 `C Challenges`）。临时目录重跑 task-001 验证：sections 出现 `II.C Challenges`、`IV.C Text-to-SQL with Fine-Tuning`；task-004（无编号格式）零影响。
  - ③ **新增 verify_state.py（状态机一致性）**：实跑证据——task-003/task-004 早已交付（评审 3 轮、HTML 在），state.json 却停在 `select-pending`，按 state 派工会重跑 selector、覆盖已验收裁图。脚本以产物推导 stage（selection→draft→review→revise→done），不一致 exit 1 并给 `--fix`；另查 meta 类型五类、page_count、快照 type 与指纹是否过期。两个任务已 `--fix` 回写（备份 state.json.bak）。`--fix` 行为经人为制造不一致后自测通过。
  - ④ **verify_assets 裁决化**：fig-005 的"裁而不用"WARN 每轮复现（评审早在 review-r1 判 pass），属狼来了噪音。manifest 条目加 `adjudicated: pass|must-fix` + `adjudicated_by`：pass 只汇总一行、must-fix 直接 FAIL（裁决不是口头结论，是落盘状态）、无字段才 WARN。evaluator.md 维度 5 同步写"裁决必须回写"。task-005 补标注后复跑：WARN→`OK: 1 张经评审核裁不引用`；临时改 must-fix 自测触发 FAIL 后还原。
  - ⑤ **三条历史 policy-gap 裁决落契约**（aggregate 记录的悬空项）：selector 通用要求由"`gap` 要有支撑句"加严为"**每节点**都要有支撑句，抽不出写原文未明说"（task-001 E-003）；`types/model.md` 要求 `idea`/`steps` 覆盖主要变体与对照的差异取舍（task-002 E-309）；`types/method.md` 新增可选 `analysis` 节点，采集"模型实际学到什么"的机制发现（task-003 E-003）。三条都能在对应实跑里指名道姓，不是凭空的规则。
  - ⑥ **新增 index_library.py + 通道①落地**：方针说基石三通道第一条是"本地粗读库直用"，但库里从来没有索引，selector 只能靠记性——task-005 的 8 篇基石全标"待产"，实际库里已有 4 篇。脚本扫 `runs/task-*` 取 meta + 终稿 H1 + mtime，产 `runs/INDEX.md`（按类型分组、日期倒序、md 与 html 双链接），首跑 5 篇识别正确（含 task-003 无 revised 时回落到 draft）；survey.md 通道①改为"先读 INDEX.md，不许凭记忆判断库里有没"。
  - ⑦ **历史稿定位（contract_at_writing）**：v3.0/v3.1 引入角色标签与章节体量契约后，task-001/002/003 累计 5/1/14 处写法差异（全属这两类，块结构/页码/锚点/基石无问题）。决定不返工（已交付、重写无收益），在 meta 写明 `contract_at_writing: v1.x`，机检把这两类降 WARN 并计数显示，其余项照旧 FAIL——不写该字段就没有豁免，不给默认降级。
  - ⑧ **vendor 精简（提交前发现）**：`scripts/vendor/node_modules` 254 文件 / 4.2MB 且未被 .gitignore 忽略，首次入库会带进去。只保留 KaTeX dist 必要文件（katex.min.js/css + contrib/auto-render.min.js + fonts/*.woff2 + LICENSE，24 文件 / 604KB），改 KATEX_DIST 路径后重跑 task-004：**HTML 与原版字节完全相同（1,302,883 / 1,302,883）**，不是目测。.gitignore 补 node_modules 与 package*.json。
  - ⑨ **清理**：`runs/task-005-src.pdf` 与 `input/source.pdf` md5 一致（3ac1d928…），删根目录那份（runs 90M→82M）；`_smoke`（11M，task-001/002 早期副本）移入 `_backup/v4.1-2026-11-29/`。
  - 验证：五任务四道机检（structure/assets/math/state）+ verify_docs 全绿；task-001/002/003 带"历史契约豁免 5/1/14 项"标注；task-004/005 快照按新源文件重新合成（指纹 policy=0719550f 不变、type 段更新），verify_state 指纹校验通过。
  - 留到下一轮（需更多论文样本才能定标）：aggregate 的分组键改 `theme` 主题聚类（现 10 条 defer 全 count=1、阈值 3 从未触发，但怎么定主题枚举要看完 3–5 篇新稿的 defer 才不拍脑袋）；裁图 webp 压缩（3.7MB→预估 1.2MB）；`state.final_path` 统一终稿路径；validate_crop_review.py。
- v4.2（2026-11-29 晚，用户："Python 和前端所需要的包都写进对应的 requirements.txt 里面了吗"）：**依赖清单从无到有**，并把"能不能在干净机器上装起来"做成实证。
  - 盘查事实：整包**没有任何** requirements.txt / pyproject.toml / package.json；依赖只在 `scripts/README.md` 里以两行自然语言存在（"PyMuPDF 2.2 已装好""pyyaml（已有）"），换台机器只能靠猜。
  - 用 AST 扫全部 14 个脚本的 import：第三方只有 `pymupdf`（unpack_pdf / crop_figures）与 `yaml`（aggregate / crop_figures / validate_review / verify_state），其余 12 个全是标准库。据此写 `scripts/requirements.txt`（`PyMuPDF>=1.24.3`、`PyYAML>=6.0`）；下限 1.24.3 是因为顶层模块名 `pymupdf` 从该版本才有（旧 `import fitz` 脚本不用）。
  - **从零实证暴露两个真问题**：(a) 干净 venv 里 `pip install -r` 直接失败，`-vvv` 显示清华镜像对 pip 请求返回 **403**（15KB 拒绝页），pip 转述成 `Could not find a version ... (from versions: none)`——极易误判为"包不存在"；同日 curl 同 URL 200、带 `-A pip/26.1.2` 也 200，是按客户端特征拦。实测各源：阿里云 0.2s、腾讯云 0.3s、中科大 1.0s、华为云 0.3s、官方 19.9s、清华 403。已在 `scripts/README.md` 写死"报 403 就换 `-i https://mirrors.aliyun.com/pypi/simple/`"，并更新用户级记忆里那条"清华源可用"的旧结论。(b) PyMuPDF **2.x 把 layout/LLM 能力声明成必装**：2.2 的 Requires-Dist 有 networkx / numpy / onnxruntime / pymupdf-layout / pymupdf4llm / psutil / tabulate，实装 251MB（onnxruntime 54MB + numpy 55MB），而本技能只用 open/get_pixmap/get_text/clip；1.28.2 无任何 Requires-Dist，实装 67MB。清单默认不锁上限（避免把主环境的 2.2 降级），但注释给出 `>=1.24.3,<2` 轻量写法。
  - **两版本等价的硬证据**：同一份 task-004 稿，1.28.2 与 2.2 渲染出的 HTML **字节完全相同（1,302,883 / 1,302,883）**，KaTeX 内嵌段一致。
  - **只装两个包的干净环境跑通全链**（venv2 = Python 3.13.14 + PyMuPDF 1.28.2 + PyYAML 6.0.4）：`unpack_pdf` 26 页/76,282 字符/6 章节/11 图表标题；`build_doc` 1,272KB 含 7 图；task-004 与 task-005 的 structure/assets/math/state 四道机检全 OK；`verify_docs`、`index_library`、`compose_policy` 五类型全部通过；裁图 API 冒烟（150dpi 整页 1275×1650、200dpi clip 1700×660）并肉眼确认第 4 页是 Figure 1 + 公式，不是空白。
  - 前端侧：确认**不需要 Node.js 运行时**——KaTeX 已 vendor 为静态文件（0.19.1，版本号取自 katex.min.js 内 `version:"0.19.1"`，24 文件 / 600KB），由 `build_doc` 把 JS/CSS/woff2 base64 内嵌进单文件 HTML。新增 `scripts/vendor/README.md` 记来源、许可证、文件清单、升级重建步骤，并写明"不要提交整个 node_modules（4.2MB/254 文件 vs 实际用 24 文件）"。
  - 文档同步：`SKILL.md` 目录树加 requirements.txt 与 vendor 行、机制脚本速查前加一次性安装命令（含 403 换源提示）；`scripts/README.md` 环境段由自然语言改为"唯一清单是 requirements.txt" + 三套实测环境表 + 2.x 体积坑 + 各源响应实测表。
  - 验证后清理：临时 venv 253MB + 68MB 已删，不留垃圾。
- v4.3（2026-12-03，用户："所以原始的论文解读 skill 不需要修改吗"）：**加档位维度 `depth = skim | derive`**——此前只在 `corpus/` 里做语料研究，skill 本身一条规则没动，等于结论落不了地。本轮把三个月的对齐结论落成机制。
  - 依据（不是推演，是实测）：`corpus/align/{yarn,dpo,roformer}-alignment.md` 三篇逐节对齐。核心发现 ① 转换律是"证据置换"不是压缩：实验占论文 21.2%/15.4%/32.6% → 占解读 2.6%/0%/0%，方法推导 35%/10.5%/29.8% → 60%/59.4%/87.6%；② 六类动作 A 直译 / B 补步（B1 搬迁附录、B2 展开连等式）/ C 前置 / D 换路（同结论异证法，DPO 拉格朗日乘子 vs 论文 Gibbs 不等式，`Lagrang` 在 PDF 全文 0 次）/ E 增生（数值走例/机制解释/工程形态/类比/闭环/参考资料）/ F 导读；③ 同一篇论文的推导来源三篇各不同（搬附录 22.2% / 补正文 32.8% / 换证法 36.8%），所以"推导该怎么写"没有统一答案。
  - 落地六处（`_backup/2026-12-03-before-depth/` 为改动前快照，57 文件）：①新增 `references/depths/derive.md`（106 行，六动作 + 四步判图流程 + 七条硬约束 + 机检差异表）；②`skim-policy.md` v2.0→v2.1，新增 §1.5 深度路由（depth 与 type 正交），§0 价值排序第三条"证明推导一句话交代"限定为仅 skim 档（这条是本次最重要的推翻：原文它是全局铁律）；③`compose_policy.py` 加 `--depth`，derive 时追加档位层进快照（header 记录 depth 指纹；skim 132 行/11KB，derive 248 行/17KB）；④`verify_structure.py` 按 `meta.depth` 分支：derive 跳过四块契约改查三拍+实心度、段落 250→400、章节 12行/800字→32行/2400字、逐节导航可选，页码溯源两档都查（≥3 处且不越界）；⑤`unpack_pdf.py` 的 meta.json 加 `"depth": "skim"` 默认；⑥`draft.md`/`evaluator.md` 各加"档位开关"指针（derive 时快照里的 derive.md 优先；evaluator 追加三项 must-fix：增生未标注/不可复算/换路不等价）。
  - 阈值定标不用拍的：derive 章节体量 32 行/2400 字符实测自语料按 `##`/`###` 切块——YaRN 17 块行中位 18/字符中位 493/p90 1297/max 1731，RoFormer 21 块 16/619/1536/2454；取 p90 之上、max 之下。skim 档仍 12/800（定标自 task-005），两档不共用。
  - 验证：①回归——task-007 的 skim 稿用改动前后脚本跑，输出**逐字相同**（33 处 FAIL，同前 3 条），skim 行为零漂移；②切档——同一份稿临时标 `depth=derive`，33 处降到 **1 处**（L85 章节 36 行/2137 字符真该拆），证明阈值确实卡在"该拆的拆、不该拆的放"；meta.json 已还原（`depth` 字段撤除）；③`verify_docs` 全绿（骨架/体量红线/类型词不散落/示例上限）、`verify_deps` OK（argparse 标准库，清单仍是 pymupdf+yaml）；④`unpack_pdf` 实跑 task-007 源 PDF，meta 含 depth 且 unpack 仍 25 页/89411 字符正常。
  - 明确不做：没有为 derive 新开一套角色流程（与 v4.0"按稳定性分层不按类型复制"同源——档位只改判据与阈值）；没有动 `selector.md` 与分层/裁图链路（derive 与 skim 共用）；没有实跑过 derive 档一篇完整稿（下一步）。
- v4.4（2026-12-03 晚，用户："你好像都没有说现有的skill应该怎么修改吧"→"你的建议呢"→"可以"；随后"从零开始再次对DeltaNet 解读"）：**补 v4.3 留下的三处自相矛盾，并首次跑通 derive 档端到端**。
  - 三处打架（v4.3 只加了档位层，没有回头改仍在按 skim 写死的文件）：①`draft-structure.md` 顶部加「档位开关」，正文里 250/120/12行800字 全部改成引用 `verify_structure.py` 的常量名，derive 的数字**不抄进文档**（同一阈值原先存在两份，改档位要改两处，必然分叉）；②`selector.md` 加 derive 换判据：`must` = "这一页删掉，读者还能不能自己把推导走一遍"，并写明参考文献仍 skip；③`reviser.md` 第 6 条加 derive 口径。`SKILL.md` 里"derive 差异只有两处"随之改为四处（文档不能自相矛盾）。
  - 顺带修两处旧账：`depths/derive.md` §5 表里写的 24 行/1600 字符与脚本的 32/2400 不一致 → 统一为 32/2400（脚本是唯一真值源）；`verify_state.py` 的指纹校验不认识 depth，derive 任务永远报"指纹过期" → 期望指纹按 `meta.depth` 追加 `depths/<depth>.md` 的 sha8，并在快照首行缺 `depth = ` 时直接报错。
  - **首次 derive 端到端（task-008，DeltaNet arXiv:2406.06484v3）**：unpack 28 页 → classify 定 method+derive（判据写进 meta）→ compose_policy `--depth derive`（263 行/18855 字节，含档位层）→ 读 6 页图定分层与 chain → 裁图 0 张（推导为主的稿子不需要图，`verify_assets` 允许空 manifest）→ draft 约 6000 字 → 三道机检全 OK → build_doc 646KB。机器校验对 derive 的实际行为与设计一致：三拍+实心度、页码 23 处、段落墙 400、章节 32 行/2400 字。
  - **渲染抽查抓到一个真 bug（不是稿子问题，是渲染器问题）**：`$$...$$` 独占段落的 math-block 不转义 HTML，公式里的 `i<t` 被浏览器当成标签起点，文本节点被切断后 `$$` 配对失败、**整块公式不渲染，页面出现 $$ 源码**（task-008 首版截图可见）。`build_doc.py` 改为 `html_mod.escape(text)` 后重渲染正常。教训：MathJax/KaTeX 的定界符解析依赖完整文本节点，任何注入 `<` 的路径都会静默失效。
  - 内容侧的可复核发现（写进稿子 §3.2 并附复算脚本 `runs/task-008/checks/wy_check.py`）：论文式(10) 印的 `(I − tril(Diag(β)KK^T,−1))^{-1}` 与式(7) 的递推、以及 Listing 1 第 17 行 `T = -(K_beta @ K.t())` 的符号相反；随机数据（d=4, C=3, L=12）实测 `I+BL` 版误差 5.3e-15、`I−BL` 版 2.4e+01。按式(7)/伪代码实现才对。
  - 版本坑记录：同一篇论文 v3（28 页，附录 A 有 WY 归纳证明）与 v6（25 页，附录 B 有、页码全变）页码不通用；task-007 的 skim 稿用的是 v6，task-008 用 v3，两份文档交叉引用必须换算。
  - 未做（诚实边界）：独立 evaluator 子 agent 未跑（本机未验证子 agent 视觉能力，不冒充已看图评审），state 记为 `review-pending`；实验型论文的 derive 仍是 0 样本。
- v4.5（2026-12-04，用户："好像缺少一个关于论文下载的说明文档呢？"→"之前好像尝试了各种论文下载的方法，你忘记了？"）：**补上流水线第 0 步——取源**。此前 `SKILL.md` 直接从 `unpack_pdf.py <source.pdf>` 起，整份 skill 没有一句说明 PDF 从哪来；下载经验只散落在两处：本文件 v1.4（直连 schannel 握手失败、`export.arxiv.org` 镜像可通）与 `arxiv-paper-search`（curl/requests/browser 三后端实测）。下一个 agent 只能重新踩一遍。
  - 新增 `references/source.md`（115 行 / 6.9KB）：三类输入判定 → 一条命令下载 → **版本**（只认 vN）→ **通道**（本机四通道实测表）→ 验收四信号 → 失败对照表（7 种症状）→ 必写 meta 四字段 → 五条禁令（不猜 ID / abs 不是 PDF / HTML 版替代 PDF 会让页码全失效 / 不手改版本 / 失败不硬写）。
  - 新增 `scripts/fetch_pdf.py`（431 行，纯标准库，PyMuPDF 可选）：arXiv ID/URL 解析、`--list` 查版本、`--version` 指定旧版并警告、镜像降级、`%PDF-`/`%%EOF`/页数三项当场验收、sha256+速度取证、`--proxy`/`--no-proxy` 通道控制。
  - **通道实测（2026-12-04，同一篇 439KB）**：curl+用户代理 `127.0.0.1:7897` **530–695 KB/s**；curl+WorkBuddy 注入的 `56835` 56.6 KB/s；curl 直连 29–110 KB/s。差 4–13 倍。**关键坑**：Python 的 urllib/requests 会静默读 `HTTP_PROXY` 环境变量，工作台会话里这个变量常被注入成慢隧道 → "能跑但极慢且看不出原因"。故下载一律走系统 curl，代理按 `--proxy` > 本地端口探测（7897/7890/10809/1080）> 环境变量 > 直连 排序。
  - **sha256 不能当版本指纹**（实测推翻自己先前的写法）：同一个 `2406.06484v3` 两次下载，字节数 439,743、页数 28、逐页文本、PDF 元数据（Ghostscript 10.01.2 / 创建时间）全部一致，**sha256 却不同**（`6c4af243…` vs task-008 实际用的 `af6911d4…`）。结论：版本只信 `vN`；sha256 只回答"unpack 进去的是不是这次下的这份"。
  - **取源信息自动闭环**：`fetch_pdf` 在 PDF 旁落 `<stem>.meta.json` 侧车（arxiv_id/arxiv_version/source_url/pdf_sha256）；`unpack_pdf` 自动并入 `meta.json`，并用 sha256 交叉校验——侧车与目标文件字节不一致时**整组拒绝吸收**并告警（实测：伪造 v6 + 假哈希，meta 里只有实际文件的哈希，来源字段全无）。手抄 `arxiv_version` 是版本写错的主要来源，能自动就不给人抄。
  - `verify_docs.py` 加骨架检查项：`references/source.md` 必须存在且含「输入判定 / 版本 / 通道 / 失败对照表」四节（反向验证：挪走文件 → FAIL，恢复 → OK），防止这页以后被静默删掉。
  - `SKILL.md` 加「## 第 0 步：先拿到 PDF」（三条必记：版本只认 vN、通道差 4–13 倍、下载成功≠能用）、目录树登记两个新文件、脚本速查首位加 `fetch_pdf.py`；「什么时候用」补一句"手上还没有 PDF 就先按 source.md 取源"。
  - 历史任务回填：`runs/task-008/meta.json` 补 `arxiv_id/arxiv_version/source_url/source_note`（保留它实际使用的 `af6911d4…`，并注明与重下版本字节不同的原因）。
