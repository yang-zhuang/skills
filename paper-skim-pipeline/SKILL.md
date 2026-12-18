---
name: paper-skim-pipeline
description: 输入一篇 PDF 论文，经拆页→分层→裁图→起草→评审→修订的流水线，产出一份用通俗语言把论文讲清楚的中文粗读文档（读者无难点、能复述思路、知道该精读哪几节）。This skill should be used when 用户要求"粗读一篇论文 / 生成论文粗读 / 快速读懂这篇 PDF / 帮我讲清楚这篇论文在干嘛"。关键词：论文粗读、粗读文档、PDF 拆页、三档分层、脉络链、裁图、摘要换皮、逐节导航、多 agent 闭环。
agent_created: true
---

# 论文粗读（paper skim）

把一篇 PDF 论文产出为一份中文粗读文档：**用通俗的语言讲清楚，读者读完没有难点、能复述思路、知道该精读哪几节**。短是删冗余的副产品，不是目标——"30 秒看完但啥也不懂"不是本 skill 的产物。

## 什么时候用 / 不用

**用**（全部满足）：
- 输入是一个有文本层的 PDF 论文（扫描版不支持）；
- 主 agent（编排器）派发了 classify / selector / draft / evaluator / reviser 五种角色之一；
- 存在任务包 `runs/<task_id>/`（没有就先跑 `unpack_pdf.py` 构造）。

**不用**：
- 只想要"几句话摘要" → 用普通摘要即可，不要走本流水线；
- 要忠实缩编（主线全保、要素一个不丢）→ 用 `content-abridge`，那是搬运型，本 skill 是讲解型；
- 批量字段抽取与初筛 → 用 `paper-screening-pipeline`；
- 用户明确要求逐字忠实（引用原文段落、核对证明）→ 精读，不是粗读。

## 目录结构

```
skills/paper-skim-pipeline/
├── SKILL.md                    # 入口（本文件）：适用边界、角色路由、脚本速查
├── DESIGN.md                   # 设计依据与演化流程（v0.2 起，含全部定案的出处）
├── references/                 # 判断层，按角色按需读（分层：通用层 / 类型层 / 示例）
│   ├── skim-policy.md          #   通用层：铁律 + 5 类路由 + 文档维护纪律（≤8KB）
│   ├── types/                  #   类型层：一个类型一个文件，只放该类型规则
│   │   ├── model.md            #     新模型/新系统
│   │   ├── method.md           #     机制/算法/训练策略改进
│   │   ├── dataset.md          #     数据集/基准
│   │   ├── experiment.md       #     实验研究/对比评测
│   │   └── survey.md           #     综述（三层讲法 + 基石清单）
│   ├── selector.md             #   选择角色：三档分层 + bbox + 脉络链（通用流程）
│   ├── draft.md                #   起草角色：块结构 + 判断规则 1-9（通用流程）
│   ├── draft-structure.md      #   起草/修订共用：一段一角色/一节一主题/配图门槛/公式/走例
│   ├── evaluator.md            #   评审角色：10 维度、三分类、YAML 契约
│   ├── reviser.md              #   修订角色：只处理 must-fix + 禁读原文
│   └── examples/               #   示例集（不是规则；每类型 ≤3 条，防膨胀）
│       ├── common.md           #     通用形态示例（≤6 条）
│       ├── model.md / method.md / survey.md
│       └── archive/            #     退役示例（不读，只留档）
└── scripts/                    # 机制层，全部 Python，agent 只跑不写（详见 scripts/README.md）
    ├── requirements.txt        #   Python 依赖清单（仅 PyMuPDF / PyYAML，其余全标准库）
    ├── vendor/katex/dist/      #   前端静态依赖 KaTeX 0.19.1（内嵌进 HTML，无需 Node 运行时）
    ├── unpack_pdf.py           #   PDF 拆页渲染 + 文本层 + 结构提取 + 扫描版拦截
    ├── crop_figures.py         #   bbox 裁图 + 确定性测量（exit 2 = 打回重标）
    ├── compose_policy.py       #   按类型合成任务包方针快照（通用层 + 该类型，滤掉其他类）
    ├── verify_structure.py     #   块结构 / 页码 / 句长 / 导航行 / 段落角色 / 章节体量 / 基石清单
    ├── verify_assets.py        #   图片引用一致性校验
    ├── check_math.py           #   伪数学机检（公式/行内记号必须 LaTeX，FAIL = 打回重出）
    ├── verify_docs.py          #   文档结构防回潮（类型词散落 / 体量红线 / 示例上限）
    ├── verify_state.py         #   stage 与产物一致性（产物为准，--fix 回写 state）
    ├── verify_deps.py          #   import 与 requirements.txt 一致性（改脚本后跑，防清单漏包）
    ├── index_library.py        #   扫 runs/ 生成粗读库索引 INDEX.md（基石层检索入口）
    ├── validate_review.py      #   评审 YAML schema 校验
    └── aggregate.py            #   defer/policy-gap 跨任务频次聚合
```

任务包（`runs/<task_id>/`，每次运行新生成）：

```
runs/<task_id>/
├── meta.json / state.json      # 类型判定（5 类或 uncertain）+ stage 路由
├── policy/skim-policy.md       # 本次运行方针快照：compose_policy.py 按 type 合成（勿手改）
├── input/
│   ├── source.pdf, pages/, text/, structure.json, abstract.txt   # unpack 产出
│   ├── selection.yaml          # selector 产出（分层 + bbox + 脉络链）
│   ├── assets/ + figures-manifest.json                           # crop 产出
├── draft/                      # 起草产出
├── reviews/review-r<N>.yaml    # 评审产出
└── revised/                    # 修订产出
```

## 角色路由

本轮扮演哪个角色由 `state.json` 的 stage 与任务包现状决定，**只读自己角色对应的文件**（输入清单见各角色文件，输入裁剪即上下文隔离，不许多读）：

| stage | 角色 | 执行者 | 关键输入 | 产出 |
|---|---|---|---|---|
| classify-pending | classify | 编排器（单点小判断，派子 agent 的调用开销大于收益） | structure.json 章节树 + 摘要 + 快照 §1 类型路由表 | meta.json 的 type（5 类或 uncertain，uncertain 终止）+ type_rationale |
| select-pending | selector | **子 agent（须声明具备视觉能力）**；读不了图则 blocked 声明降级，编排器另派 | 页面图（≤10 页/批）+ structure.json + 快照「对 selector 的要求」 | input/selection.yaml（分层 + bbox）+ input/chain.yaml（脉络链，独立文件） |
| draft-pending | draft | **子 agent** | chain.yaml + selection.yaml + must/optional 页 text/ + figures-manifest + 快照「对 draft 的要求」 | draft/draft.md |
| review-pending | evaluator | **子 agent（须声明具备视觉能力，只喂待核对的那几张图，不喂全 PDF）** | 粗读稿 + abstract.txt + chain.yaml + 待核对的图 + selection.yaml + must/optional 页 text/ + 快照「对 evaluator 的要求」 | reviews/review-r<N>.yaml |
| revise-pending | reviser | **子 agent（禁读原文）** | 粗读稿 + review + 快照 | revised/revised-r<N>.md + state |

**每个角色读哪些 references 文件（固定份数，与类型总数无关——这是"注意力不稀释"的机制）**：

| 角色 | 必读 | 不读 |
|---|---|---|
| classify | `skim-policy.md` §1 类型路由表 | 角色文件、类型文件、示例 |
| selector | `selector.md` + `policy/skim-policy.md`（已按类型裁剪：只有本类型 focus-profile 与「对 selector」，其他四类不在内） | draft/evaluator/reviser、示例 |
| draft | `draft.md` + `draft-structure.md` + `policy/skim-policy.md` + `examples/common.md` + `examples/<type>.md`（该类型暂无示例文件就只读 common） | selector/evaluator/reviser、其他类型的示例 |
| evaluator | `evaluator.md` + `policy/skim-policy.md` + `examples/common.md` | selector/draft/reviser、其他类型的示例 |
| reviser | `reviser.md` + `draft-structure.md` + `policy/skim-policy.md` | 原文、selector/evaluator、示例 |

**类型切换 = 快照里换一个类型文件，不是换一套 agent 文档**：角色主干（分层/起草/评审/修订流程）所有类型共用一份；类型只改变"讲什么、讲多细"（focus-profile）与少量专属契约。这样改一条通用规则只改一处，不会分叉成五套。

**执行者纪律（v1.2）：除 classify 外，四个判断角色一律派子 agent——编排器只派工、传任务包路径、收产物、跑脚本校验；子 agent 的输入由任务包裁到最小（防主 agent 上下文爆炸的机制是"输入裁剪"，不是"谁来看图"）。视觉能力不足的子 agent 按 blocked 声明降级，编排器另派，禁止凭文件名假装看过图。**唯一例外：渲染抽查（维度 10）由编排器亲自截图——那是编排器自己的收口职责，不是评审环节。

判定不了的 stage 就报告，不猜。循环上限 N=3 轮，无 must-fix 提前终止。

## 机制脚本速查

判断规则在 `references/`，机制操作一律跑脚本。Python 用 managed venv：
`C:/Users/lenovo/.workbuddy/binaries/python/envs/default/Scripts/python.exe`（**勿用系统 python**——WindowsApps stub 静默无输出）。

依赖只有两个第三方包（清单见 `scripts/requirements.txt`，其余全标准库），首次使用装一次：

```bash
<python> -m pip install -r skills/paper-skim-pipeline/scripts/requirements.txt
# PyMuPDF>=1.24.3（拆页/裁图；import pymupdf）+ PyYAML>=6.0（读写 yaml）
# 报 403 就是源拦了 pip（清华 2026-11-29 实测如此），加 -i https://mirrors.aliyun.com/pypi/simple/
# 前端无需 Node 运行时：KaTeX 0.19.1 已 vendor 在 scripts/vendor/katex/dist，build_doc 内嵌进 HTML
# 装了/改了脚本后用 verify_deps.py 自检清单（纯标准库，装依赖前也能跑）：应输出 OK（pymupdf, yaml）
```

```bash
# 构造任务包（拆页 + 文本层 + 结构提取）
python skills/paper-skim-pipeline/scripts/unpack_pdf.py <source.pdf> runs/<task_id>

# classify 定类型后：按类型合成方针快照（通用层 + 该类型，其他四类不进上下文）
python skills/paper-skim-pipeline/scripts/compose_policy.py <type> runs/<task_id>/policy/skim-policy.md
#   type: model / method / dataset / experiment / survey
#   可选第三参 selector|draft|evaluator：派该角色前重生成裁剪版（默认全量，含三节）
#   ⚠ 不要整份复制 references/skim-policy.md 进 policy/——那会把五类规则全喂给 agent

# 裁图 + 确定性测量（机械错误 exit 2 = 打回 selector；语义裁决归裁图验收 agent）
python skills/paper-skim-pipeline/scripts/crop_figures.py runs/<task_id>
# 裁图验收 agent：逐图看「裁图成品 + 对应整页原图（input/pages/page-NN.png，每图一张，
# 不喂全 PDF）」，判 ok/suspect + 理由 -> input/crop-review.yaml；看原图是硬要求——
# 内容正确性与边缘切断两类缺陷离开原图无法判定（task-003 实验：fig-004 末行切断单看成品不可辨）
# suspect 打回 selector 重标 ≤2 轮，第 3 轮仍 suspect 由编排器降级 bbox: null 整页

# 起草/修订产出后的三道机器校验（任一 FAIL 即打回重出）
python skills/paper-skim-pipeline/scripts/verify_structure.py runs/<task_id> runs/<task_id>/draft/draft.md
python skills/paper-skim-pipeline/scripts/verify_assets.py runs/<task_id> runs/<task_id>/draft/draft.md
python skills/paper-skim-pipeline/scripts/check_math.py runs/<task_id>/draft/draft.md

# 评审 YAML 校验（不合格直接打回重出）
python skills/paper-skim-pipeline/scripts/validate_review.py runs/<task_id>/reviews/review-r1.yaml

# 改了 references/ 后：文档结构防回潮机检（骨架 / 体量红线 / 类型词散落 / 示例上限）
python skills/paper-skim-pipeline/scripts/verify_docs.py

# defer 意见跨任务聚合（演化方针用）
python skills/paper-skim-pipeline/scripts/aggregate.py runs

# 刷新粗读库索引（每次任务交付后跑；survey 基石层先查 runs/INDEX.md 再决定下不下载原文）
python skills/paper-skim-pipeline/scripts/index_library.py runs

# 收口自查：stage 与产物是否一致（产物为准；不一致先看报告，确认后 --fix 回写 state）
python skills/paper-skim-pipeline/scripts/verify_state.py runs/<task_id>

# 收口：打包自包含 HTML 交付物（图片 base64 内嵌，单文件可发可看；
# 数学公式由内嵌 KaTeX 渲染 $...$ 与 $$...$$，离线可开）
# 打包后编排器必须做渲染抽查（evaluator.md 维度 10）：浏览器截图核对
# 标题层级/表格/图片/SVG/空白，渲染器 bug 修 build_doc.py 重建，不算稿子问题
# v3.0：build_doc 同步产出 output/structure-report.json（真实渲染段落清单），
#      与 skim-report.html 一并交付；评审抽查看手机宽度截图（≤390px），
#      检测对象必须是用户实际看到的画面，不是 md 源码
python skills/paper-skim-pipeline/scripts/build_doc.py runs/<task_id> runs/<task_id>/revised/revised-r<N>.md runs/<task_id>/output/skim-report.html
```

## 所有角色共同遵守

- **方针**分两层：`references/skim-policy.md`（通用层，编辑源头）+ `references/types/<type>.md`（类型层）。执行时一律读任务包内 `policy/skim-policy.md` 快照（`compose_policy.py` 合成，已含该类型、不含其余四类），版本以快照首行为准。
- **类型特例只在 types/**：改规则前先问"换个类型成立吗"——成立写通用层/角色文件，不成立写对应类型文件。写错层的规则会被 `verify_docs.py` 抓出来。
- 判断规则只存在于 `references/`；机制操作由 `scripts/` 完成，角色只产出 markdown / yaml 文本。
- 输入文件缺失 → 终止并报告，不自行补救。
- **编排器纪律（主 agent 少说话）**：只做派工（一次一个角色）、跑脚本、念脚本结论；任何核对、对比、统计不得用内联代码或叙述代替——能落 `python xxx.py` 的先落脚本。
- **子 agent 无视觉能力时**：按 evaluator.md 的 blocked 声明机制降级 defer 并上报，编排器改派；禁止凭文件名/上下文推断冒充"已看图"。
- **事实不添加**（方针铁律 1/2/3）：数字结论必须溯源页码；背景补充只解释已有概念；零评价。
- **摘要隔离**（draft/evaluator 特别注意）：粗读稿的素材来自必读页正文与脉络链，摘要只用作换皮判定的对照物——读完摘要就能写出的开篇段 = must-fix。
