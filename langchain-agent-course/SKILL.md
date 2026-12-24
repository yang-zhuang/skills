---
name: langchain-agent-course
description: 学习 langchain / langgraph / deepagents agent 框架的自动化课程生产线。当用户说"我想学习中间件/subagent/记忆/上下文管理等某个 agent 主题"、"给我出个学习大纲"、"继续下一课"时使用。资料不预存——每次学习前用 scripts/ 里的工具拉取最新（文档增量同步、git clone/pull 源码）。流程四步——第 0 步拉取最新资料、第 1 步子 agent 产出带路径锚点的资料索引、第 2 步大纲交用户人工确认、第 3 步章节全自动（初稿 agent → 评估 agent 按 rubric 实跑核查 → 修改 agent 内容保留式合并，封顶 3 轮，无人工干预），全部章节完成后一次性交付。
agent_created: true
---

# langchain agent 课程生产线

把"学习 langchain/langgraph/deepagents 的某个主题"变成一条自动化流水线：拉取最新资料 → 索引锚点 → 大纲人工确认 → 章节全自动产出。

## 目录结构

```
langchain-agent-course/
├── SKILL.md                ← 本文件（总控流程）
├── scripts/                ← 可执行脚本（skill 标准骨架）
│   ├── check_code_fences.py 等 6 个   ← 讲义审计（含 check_prompt_docs.py 长提示词外置契约 + 对应 selftest）
│   ├── render_html.py                ← 终稿 md → 自包含交互 HTML（双语切换组件，来自 content-abridge B8）
│   ├── 博客抓取/crawl_langchain_blog.py ← 输出落 资料/博客/
│   └── 文档同步/            ← sync_all.py + crawlers/llms_txt_docs.py（来自 agent-docs-mirror）
│                              输出落 资料/文档镜像/docs/，增量状态落 资料/文档镜像/state/
├── references/             ← 参考文档（skill 标准骨架）
│   ├── 评估rubric.md        ← 评估 agent 的检查清单 + 正负样例（蒸馏自 chatqwen-export）
│   ├── 双语提示词.md        ← 英文 prompt 原文 + ```zh 中文参考翻译契约（来自 content-abridge B8）
│   ├── outline-template.md / lesson-template.md / svg-rules.md
├── 资料/                   ← 学习资料（每次学习前刷新到最新，非预存）
│   ├── 文档镜像/docs/       ← 官方文档镜像（sync 脚本产物）
│   ├── 文档镜像/state/      ← 同步增量状态（每页 sha256）
│   ├── 代码/                ← git clone 的框架源码
│   ├── 博客/                ← 博客抓取产物 + 手动补充材料
│   └── 索引.md              ← 第 1 步索引子 agent 的产出物
└── 课程/                   ← 产出物（大纲、课时讲义、评估报告）
```

**资料不预存原则**：`资料/` 下的内容是缓存，不是 skill 的一部分——每次学习都必须先刷新（见第 0 步），禁止直接使用上次缓存而不刷新。skill 真正自包含的是 scripts/ 和 references/。

## 总流程（四步，顺序不可跳）

### 第 0 步：拉取最新资料（每次学习必做，不许跳过）

代码会更新、官方文档会更新，所以**每次学习、包括隔天续学同一主题，都必须先刷新**：

1. **框架源码**：`资料/代码/` 下已有则 `git -C 资料/代码/<框架名> pull --ff-only`，没有则
   `git clone --depth 1 https://github.com/langchain-ai/deepagents.git 资料/代码/deepagents`
   （langchain 用 langchain-ai/langchain，langgraph 用 langchain-ai/langgraph；clone 后记录 HEAD commit 到 `资料/索引.md` 的资料状态表）
2. **官方文档镜像**：`"D:/Ananconda3/envs/py12/python.exe" scripts/文档同步/sync_all.py`
   （增量同步：只有官方变更的页面会重新下载，state/ 里每页 sha256 做增量判断；跑完自动汇总 OK/FAILED）
3. **第三方博客（必做，每次刷新）**：`"D:/Ananconda3/envs/py12/python.exe" scripts/博客抓取/crawl_langchain_blog.py`
   （LangChain 官方博客增量抓取，翻页更新列表 + 只补新文章正文；提供设计动机、教程与英文 prompt 原文，是源码/文档之外的第三类依据，冲突时以源码/文档为准）
4. **用户手动提供的材料**：落盘 `资料/博客/手动补充-<主题>.md`，注明来源

冲突裁决：源码 > 官方文档 > 博客。刷新结果（commit、同步日期）写入 `资料/索引.md` 底部"资料状态"表。

### 第 1 步：索引子 agent（隔离上下文，产出锚点索引）

派一个**全新子 agent**（不污染主 agent 上下文），任务自包含：

- 输入：学习主题 + `资料/` 全部路径
- 输出：把条目追加进 `资料/索引.md`，格式为「主题 → 资料类别 → 文件路径 → 函数/行号锚点 → 一句话说明」
- 硬要求：① 锚点必须精确到函数名/行号，不许只给文件；② 每条一句话说明该锚点与主题的关系；③ 产出必须落盘成文件（后续评估 agent 要拿它对照复核）

判断标准：对着"学 X"能直接回答"去哪个文件、看哪个函数、第几行"。

**索引完成后必须向用户展示**：主 agent 读取 `资料/索引.md`，把本主题的清单按资料类别分组呈现（表格：类别/路径/锚点/说明）。**只展示，不要求确认**——用户有异议随时提出，索引即时修订；无异议则直接进入第 2 步。这是唯一在确认点之前就给用户看的中间产物，因为大纲和所有课时都建立在它之上。

### 第 2 步：大纲（唯一的人工确认点）

主 agent 根据 `资料/索引.md` + `references/outline-template.md` 起草 `课程/00-课程大纲.md`：模块 → 课时 → 每课"你将能做什么"（可验证行为）→ 前置依赖 → 每课结尾埋钩子。**大纲必须列出每课将外置的长提示词清单**（提示词名 + 来源锚点），让人工关口就能看到哪些 prompt 被抽走、抽到哪个文件。

**用户确认大纲之前，禁止进入第 3 步。** 大纲修改升版本号（v1→v2）。用户确认后，后续所有章节自动推进，不再打断用户。

### 第 3 步：章节全自动生产线（无人工干预）

**章节严格串行**（前序课时的修正会影响后续内容，禁止并行）。每个课时依次过三道工序：

1. **初稿子 agent**（全新上下文）：输入 = 索引条目 + 大纲中本课条目 + `references/lesson-template.md` + 已完成的前序课时文件路径。产出 `课程/第N课-<标题>/r1-初稿.md`。**硬规则：讲义开头必须有「本课资料出处」段**——表格列出本课实际引用的索引条目（类别/路径/函数+行号），让读者知道每个结论来自哪份材料，可自行回溯核对。**源码里的长提示词（>15 行或 >600 字符，契约见 `references/双语提示词.md` 第 4 节）随初稿一并外置**为课时目录内 `提示词-<对象>.md`（英文原文配 zh 翻译，原生中文不配），终稿正文链接渲染后的 .html。
2. **评估子 agent**（全新上下文）：逐条过 `references/评估rubric.md`，**必须实际运行讲义中的示例代码**（用 `D:/Ananconda3/envs/py12/python.exe`），产出 `课程/第N课-<标题>/r<R>-评估报告.md`（表格：检查项/结果/位置/问题/建议修法）。英文 prompt 按 `references/双语提示词.md` 配 `zh` 中文参考翻译。
3. **修改子 agent**（全新上下文）：按评估报告做**内容保留式合并**——历史铁律"需要一字不拉，不要有任何省略"；合并后与修改前 diff，无理由删减 = 违规必须回退。产出 `课程/第N课-<标题>/r<R>-修改稿.md`。

修改后**仅重评被改动的部分**，循环封顶 3 轮。3 轮后仍有不通过项的，原样记录在评估报告里随讲义交付，不阻塞下一课时。

**中间产物全量保留（强制）**：每轮的稿子和评估报告都按版本号落盘，**禁止覆盖**——目录结构：

```
课程/
├── 00-课程大纲.md          ← 终版；大纲被修改时旧版另存 00-课程大纲-v1.md（升版本号，不覆盖）
└── 第1课-<标题>/
    ├── r1-初稿.md          ← 第 1 轮初稿
    ├── r1-评估报告.md
    ├── r2-修改稿.md        ← 第 2 轮（如触发）
    ├── r2-评估报告.md
    ├── 终稿.md             ← 循环结束后复制一份终版（唯一内容正典，交付物就指它）
    ├── 终稿.html           ← 由 scripts/render_html.py 从终稿.md 自动渲染（读者视图，带双语切换）
    └── 提示词-<对象>.md/.html ← 长提示词外置文档（>15 行或 >600 字符；md 正典 + 渲染 HTML，契约见 references/双语提示词.md 第 4 节）
```

**格式裁决（md 正典 + HTML 视图）**：课时内容只写一份 `终稿.md`——三 agent 循环、6 个审计脚本、版本 diff 全部在 md 上做；读者看自动渲染的 `终稿.html`（英文提示词原文/中文翻译切换 + 页首「全部切换」，默认显示原文）。禁止手写 HTML 或同时维护两份内容。

每个课时的终稿落盘并渲染后，主 agent **git commit 一次**（不 push），保证迭代历史同时进 git。

**逐课自动交付（不设确认门禁）**：每课 `终稿.md` 落盘 → 6 个审计 PASS → 渲染 `终稿.html` 后，主 agent **立即用 present_files 打开预览交付给用户**，然后自动进入下一课。**不等待用户确认、不暂停、不阻塞**——用户不插话就一路跑完 8 课；用户随时可插话反馈，反馈按「反馈收集与固化」即时处理，并应用到后续课时（早发现系统性偏差，避免 8 课连锁返工）。

8 课全部跑完后给一份汇总：各课终稿路径 + 哪些课满 3 轮 + 遗留什么问题 + 本轮反馈固化记录。

### 交付前审计（每课时收尾必跑，跑在终稿上）

```
"D:/Ananconda3/envs/py12/python.exe" scripts/check_code_fences.py 课程/第N课-<标题>/终稿.md
"D:/Ananconda3/envs/py12/python.exe" scripts/check_svg_quality.py 课程/第N课-<标题>/终稿.md
"D:/Ananconda3/envs/py12/python.exe" scripts/check_prose_length.py 课程/第N课-<标题>/终稿.md
"D:/Ananconda3/envs/py12/python.exe" scripts/check_evidence_style.py 课程/第N课-<标题>/终稿.md
"D:/Ananconda3/envs/py12/python.exe" scripts/check_bilingual_prompts.py 课程/第N课-<标题>/终稿.md
"D:/Ananconda3/envs/py12/python.exe" scripts/check_prompt_docs.py 课程/第N课-<标题>
```

退出码非 0 即整改重跑，不许"目测检查"替代。

### 渲染交付 HTML（6 个审计全部 PASS 后执行）

```
"D:/Ananconda3/envs/py12/python.exe" scripts/render_html.py 课程/第N课-<标题>/终稿.md 课程/第N课-<标题>/终稿.html --source-lang en
```

脚本不改写 md，仅把 `references/双语提示词.md` 约定的「原文围栏 + ```zh 翻译围栏」配对渲染为切换组件（单文件离线可开，无 CDN；依赖 Python `markdown` 包，`D:/Ananconda3/envs/py12` 已装 3.11.4）。渲染完用 present_files 打开 `终稿.html` 预览。

## 子 agent 分工速查

| 工序 | 是否子 agent | 为什么 | 产出落点 |
|---|---|---|---|
| 资料索引 | 是 | 避免大量源码阅读污染主上下文 | 资料/索引.md |
| 大纲起草 | 否（主 agent） | 需要全局视野，量小 | 课程/00-课程大纲.md |
| 课时初稿 | 是 | 隔离上下文 + 注意力不被稀释 | 课程/第N课-*/r1-初稿.md |
| 评估 | 是 | 必须实跑代码 + 逐条过 rubric，上下文重 | 课程/第N课-*/rR-评估报告.md |
| 修改 | 是 | 内容保留式合并，机械性任务 | 课程/第N课-*/rR-修改稿.md（每轮新文件，不覆盖） |

派发子 agent 时 prompt 必须自包含：写明 skill 目录绝对路径、输入文件路径、产出文件路径、对应 rubric/模板路径。子 agent 看不到本对话的任何内容。

## 与 interactive-course-builder 的关系

课时内容标准（概念先于代码、三栏精华分析、学习对象原则、SVG 规则）已随 `references/` 内置进本 skill；审计脚本已随 `scripts/` 内置。本 skill 新增的是**资料刷新管道 + 多 agent 编排 + 评估 rubric**。两侧规则冲突时，以本 skill 的 `references/评估rubric.md` 为准。

## 反馈收集与固化（强制，沿自 interactive-course-builder 并升级）

**用户的任何反馈都是 skill 的养料**——学课时中、课后、甚至隔天想起来的都算。每次反馈必走四步：

1. **记录**：append 到 `课程/反馈记录.md`（原话摘要，append-only，不改写）
2. **即时修复**：修当前受影响的讲义/索引/大纲
3. **固化**：按 `课程/反馈记录.md` 里的分类对照表落到 skill 对应文件，**注明来源（日期 + 反馈摘要）**，让规则可追溯。评估判断类反馈**优先转成 rubric 正负样例**（反例=反馈针对的真实翻车内容，正例=修复后写法，见 `课程/反馈记录.md` 的转化规则）
4. **提交**：git commit（不 push），一个反馈一个 commit

**固化完成前，该次交付不算收尾。禁止只修当前课时不改 skill**——修讲义是治标，改 skill 是治本。

触发升级规则（详见 `课程/反馈记录.md`）：同类问题第二次出现 → 固化位置升级（如从讲义修正升级为审计脚本）；连续 3 条反馈落在同一位置 → 主动重新审视该环节设计而不是继续打补丁。

每课终稿交付时，主动提示用户："对本课有任何反馈直接说，我会记录并固化进 skill。"
