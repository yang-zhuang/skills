# 通往 AI 原生 SDLC 的路径：从哪里、怎么开始

Claude.com 上最受欢迎的文章《AI-native SDLC playbook》[1]给出了一份全面且可操作的蓝图：当软件开发生命周期（SDLC，从计划、设计、构建、测试、部署到维护的每个阶段）都被 AI 充分赋能时，企業软件开发应该是什么样。目标是让某一阶段的加速不被另一阶段卡住。

![](assets/img-001.gif)

图 1：只加快一个阶段不够。图中是一条从 Plan 到 Maintain 的管道：编写变更只需"分钟"级，但变更在 Deploy 前堆积成"天"级等待。管道下方列出三个卡点——评审队列（等评审人）、变更委员会（等签字）、发布窗口（等发布档期），三者都卡住 Deploy。

**加快一个阶段是不够的。** AI 辅助编码让更多工作流动起来，但会在代码评审和发布证据环节积压。

这份蓝图基于我们在 Anthropic 的经验[2]（节奏很快），以及我们与大型受监管企业合作、推动其雄心勃勃转型的经验。治理与可审计性是每一步都必需的组成部分。

自那篇文章发表以来，有两件事促使我们补充它的指引：

1. 我们与合作过的团队，在成熟度、技术债、预算和组织结构上更加多样。
2. 我们推出了 Claude Ship[3]，并对 Claude Security[4]做了重要更新，为团队提供了更多选项，用来打通从构建到维护的流程。

原文和免费的 Claude Academy 课程[5]仍是理解"最终状态"的最佳去处。本文要深入的是技术和业务领导者最常问的一个问题："我们该怎么开始？"

我们会先讲这一演进的前提条件，再讲三个步骤，帮你判断从哪里入手、做出看得见的进展，并在此基础上继续推进。

![](assets/img-002.png)

图 2：从首次使用 Claude Code 到 AI 原生 SDLC 的三步。四个方框从左到右：Before you begin（让它成为团队习惯，由高层领导做倡议者）→ Step 1 定目标（一个可达成的 SDLC 未来状态）→ Step 2 找瓶颈（影响最大、有单一负责人和基线的瓶颈）→ Step 3 修瓶颈（把一个真实变更送上生产）。底部有一条从 Step 3 回到 Step 2 的回路箭头：第一个变更上线后，清掉一个瓶颈，再找下一个。

你不必一次改变所有东西。找到工作等待最久的阶段，用一个团队把它修好，再转向下一个。先从前提条件讲起。

## 开始前：前提条件

当下面这些说法对至少一个团队成立时，你就可以进入 Step 1 了。

**1. 团队每周都在真实工作上使用 Claude Code**。换句话说，构建阶段先起步。如果你是第一次铺开 Claude Code，就把配置做得简单。[Stripe 把 Claude Code 部署给了 1,370 名工程师][6]，用的是零配置方案，在每位开发者的机器上开箱即用。

**2. Agent 能读取和检查你的代码库与工单系统。** 从一个 Claude 容易拿到完整上下文的仓库入手，比如已经修正并合并了仓库地图、并有一份简短共享 `CLAUDE.md` 的仓库。确保能在那里跟踪所有会话，这样你就能产出评估集（eval，为团队定义正确结果的测试用例）用于后续迭代。Claude 还应能连上编码团队使用的工具，无论是内部工具还是第三方插件。

你还要检查各项特性与你的技术栈如何配合。例如 Code Review[7]是 Claude Ship[3]的一部分，需要 GitHub 仓库和 Claude Team 或 Enterprise 套餐。Claude Ship 不支持零数据保留（ZDR）、HIPAA 配置或客户自管的加密密钥。要弄清你的团队是直接使用 Claude，还是通过云服务商使用；要识别出哪些东西必须留在自己的网络内。有些特性[取决于服务商][8]，所以在选工具之前就要把这一点定下来。

![](assets/img-003.gif)

图 3：Claude Ship 的三个能力，竖向排列——Review（Code Review，对应 PR）、Fix（PR Steward，标注 BETA）、Approve（Claude Approvals，标注 BETA）。底部一行声明：Claude Ship 使用 AI，可能漏掉 bug、安全漏洞或其他问题。

**3. Claude Code 会话把遥测数据[9]导出到你已经在监控的系统。** 你能看到每个团队的使用量、成本和工具失败情况。这些数据帮你识别瓶颈、建立业务论证，并快速发现技术问题。

**4. 在给 agent 更多自主权之前，先限制它能触及的范围。** Claude Code 的沙箱（限制命令能写到哪里、能访问哪些站点的隔离环境）在我们的内部使用中[把权限提示减少了 84%][10]。Anthropic 的工程师在远程虚拟机（VM）上写代码，agent 只能访问[一份获批的目标清单][11]。[企业版编码 agent 安全指南][12]提供了详细的最佳实践指引。

**5. 你在技术上做好了成功的准备。** 测试和构建用一条命令就能跑完，这样 Claude 就能检查自己的工作。如果你在手工重复某项代码检查，就把它做成一个[验证技能][13]。Claude 至少能通过团队设计的一个工具查询一个内部系统，比如一个 [MCP 服务器][14]（模型上下文协议服务器，让 AI 连接外部系统的标准接口）。这让 Claude 获得关于你的技术栈、公司和业务领域的内部知识。

**6. 有一位直接责任人（DRI）或一个具体团队负责这次铺开，并且一位高层领导同意担任整个 initiatives 的倡议者。**

## Step 1：就总体目标达成一致

工程、安全、产品和发布必须在相同的目标和期望结果上对齐，否则团队可能各自为方向努力。你当然也可以有分阶段的目标，但总体目标有助于集中精力、限定范围。

### 设定可衡量的目标

选一个衡量速度的数字，再选一个衡量质量的数字。前者用来识别瓶颈，后者确保额外的速度不是靠降低最终产出的完整性换来的。

示例

### 一个有效设定目标的例子

在未来 30 天内，从工单到部署的中位天数从 20 天降到 15 天，同时回归率（回退的 PR 除以合并的 PR 总数）不上升。

Claude Code 团队的目标是[大多数 PR 在最多一个人参与的情况下合并][2]（含作者本人），同时回退或事故不增加。从 6 月到 9 月，向 Claude Code 代码库合并的 PR 数量翻了一倍多，而不得不回退的比例下降了 40% 以上。

[Intercom][15]用了略有差异的速度和质量指标：研发部门人均合并的 PR 数，以及由破坏性代码变更导致的停机时间。

注意

### 把 PR 当指标：利与弊

PR 对大多数团队来说都是容易取得的指标，能提供一个方向性的生产力感觉，但它并不完美。在速度方面，我们看到越来越多组织开始关注"有效产出"这类指标，试图更好地衡量所交付代码的价值。例如 Salesforce 与斯坦福一起创建的[有效产出][16]指标，考察的是每次提交的质量、复杂度和工作量。

### 设定你的风险等级

每个组织衡量和容忍风险的方式不同。这一步必不可少，因为和质量目标一样，它会对"你能消除哪些瓶颈"形成必要的约束。

请一位高级工程师和你的控制负责人，把近期的变更分成三类并说明理由：探索类、常规类、关键类。理想情况下，这些判断应基于对行业法规和影响范围的审视，以及过去事故、问题、回退和前修复（fix-forward，不撤销坏变更而是再发一个修正）的数据。

不用说，如果团队不努力让更多变更走向需要更少人工批准，瓶颈就会一直存在。这应当被明确为目标。然而常见的误解是，这意味着企业要承担更多风险。

如果每个变更都接受同样级别的评审，瓶颈就还在。目标是把评审者的精力集中在风险最高的变更上，并随着数据支持，减轻低风险变更的评审负担。

做到这一点，从更强的防护措施开始：先布置护栏来监控变更，并用 AI 减轻评审者的负担（例如用代码评审），然后才减少批准环节。

正如[《我们的 PR 每 45 天翻一倍，代码评审如何跟上》][17]所述，Claude Code 团队用一个分类器，根据产品描述和风险来识别有风险的变更（你目前可以用处于 beta 的 [Claude Approvals][18] 来做这件事）。他们还做了一些设计选择，比如开始缩减 Claude Code CLI 的启动路径，把风险隔离在更小的组件里。

注意

### 仍然可以由人来批准每一个变更

这些分类告诉那个人要盯得多紧。同一个迁移在一个代码库里可能是低风险，在另一个代码库里却是高风险。在 Step 3，你可以测试低风险变更能否安全地减少批准。

例如 Block 可能在一次迁移中合并上千个由 agent 编排的拉取请求（PR）。但他们负责 AI 能力的负责人说：["我们始终把向主分支合并、向生产环境部署留给人来做。"][19]

![](assets/img-004.png)

图 4：为团队代码约定风险分级。图中是一条从低风险到高风险的三级阶梯：Exploration（原型、一次性脚本，人评审"输出"）→ Routine（小而测试充分的变更，人评审"测试结果与发现"）→ Critical（支付、认证，人评审"从规格到发布的每一步"）。

### 建立一个小型评估集

评估（eval）是定义正确结果的测试用例。到你的仓库里去找它们。我们[用过去引发事故的 PR 建立了评审者的评估集][20]，连同它们的回退和前修复；懂代码的工程师确认了每个 bug。处于 beta 的 [`/eval-builder`][21]可以帮你从自己的 PR 里建一个。从下面这些开始：

- 事故、回退和前修复
- 评审漏掉的 bug
- 发现真实问题的评审意见

如果你保存了会话记录，就把 Claude 指向它们，问工程师实际上是如何使用你想评估的那个技能或工作流的。它能提取出人们交给它的任务、在哪里纠正了它、以及涉及哪些模型、设置和成本。这些纠正就是很好的测试用例。

先用小样本作为你的第一个评估集。用你自己的代码和评审者来测试 Claude 的工作。这一步不要拖长。

### 分配负责人

大多数组织需要：

- **一位高管发起人**，负责工程、安全和保障。此人是优先级上的 DRI，并同意所有团队采用同一种方法。
- **一位产品负责人**，负责规格和意图。意图说明要构建什么。
- **一位技术负责人**，负责写评审策略。
- **一位安全负责人**，从一开始就参与。Claude Code 的[安全工具][22]是在你现有扫描器之外运行的。如果你不能用我们的托管产品，这些实践依然适用。你可以自己运行 `/security-review` 和开源的安全评审 GitHub Action。
- **一位平台工程师和一位发布或变更经理**，负责构建和运行批准关卡。

## Step 2：找到你的瓶颈

这一步结束时，你应该已经识别出一个瓶颈，并给它配好了负责人和基线。

### 绘制当前状态，找到等待最长的地方

找出团队产出的工作从想法到上线的路径。收集过去一个月到三个月在每个阶段的数据。

| **阶段** | **测量哪段时间** | **数据来源** |
| --- | --- | --- |
| **计划** | 需求提出 → 需求批准 | 跟踪系统 |
| **设计** | 需求批准 → 规格批准 | 跟踪系统或设计文档 |
| **构建与测试** | 可开始构建 → PR 可评审 | 跟踪系统与 PR 历史 |
| **部署：CI** | CI 触发 → 最终结果，含排队时间和重跑 | CI 历史 |
| **部署：评审** | PR 可评审 → 所需批准完成 | PR 历史 |
| **部署：发布** | PR 合并 → 在生产环境上线 | PR 历史与部署日志 |
| **维护** | 发现问题 → 修复在生产环境上线 | 事故跟踪器与部署日志 |

找出等待时间最长的阶段。确保它有一位愿意负责的负责人，并且每周为此留出了时间。

![](assets/img-005.png)

图 5："该先修哪个阶段？"示例。左栏是各阶段一个变更的等待时间（计划 2 天、设计 2 天、构建无等待、测试 1 天、部署:评审 7 天最长、部署:发布 3 天），注记 20 天里有 15 天在等待。右栏是 agent 参与度三档——Crawl（人提示）、Walk（人批准）、Run（人设限），每阶段一个滑杆；等待最长的"部署:评审"被红框标出，滑杆从 Crawl 指向 Walk，注明"提升一级"。

然后确定你当前处于哪个成熟度阶段，以及想要的最终状态。通常是：

- **Crawl（爬行）**：人提示
- **Walk（行走）**：人批准
- **Run（奔跑）**：人设定限制和/或策略

### 诊断问题，规划你的 AI 原生方案

![](assets/img-006.png)

图 6：AI 原生 SDLC 中"谁做什么"。六个阶段从左到右：计划、设计、构建、测试、部署、维护。每阶段上排是 Claude 做的事（起草意图、写规格、先规划再写代码、跑测试修失败、评审每个 PR、诊断事故），下排是人做的事（接受意图、批准规格、批准计划、检查结果、批准 PR 和发布、决定修什么）。底部一条反馈箭头：生产问题回流到计划。

各阶段与方案的实现细节见《AI-native SDLC playbook》[1]，但在高层面上：

| **阶段** | **常见问题** | **建议的推进路径** |
| --- | --- | --- |
| **计划** | 想法（包括来自客户和一线人员的）丢失上下文，或在产品负责人能决策前停滞。 | **Crawl**：产品负责人与 Claude 一起起草 PRD。**Walk**：人让 Claude 用一个受治理的技能起草 [`intent.md`][23]，由产品负责人接受或关闭。**Run**：产品组织定义意图应该是什么样，并把这个定义作为插件分发；产品负责人带入业务背景和需求时，意图由 Claude 自动起草，并合并进 git 仓库的特性分支，供 Claude Code 作为事实来源引用。 |
| **设计** | 计划与设计之间丢失时间和细节。安全、合规、品牌或 UX 评估耗时很长，问题仍在流程后期出现。团队在有东西可试之前，花太多时间争论某件事应该怎么运作。 | **Crawl**：工程师与 Claude 一起产出设计文档；安全、合规、隐私影响评估分开做。**Walk**：Claude 以被接受的 `intent.md` 为触发，写一份涵盖需求与设计的 [`spec.md`][24]，写作时套用安全、合规、隐私团队维护的策略。**Run**：对 Claude Code，[我们现在在 PR 和原型里规划更多][25]，在设计文档里规划更少；许多内部用户试用原型，我们据其反馈行动。如果 Claude 判定一次上线为低风险，团队可以自行批准其项目安全评审。 |
| **构建** | 工程师必须引导和批准每一步，所以一次只能管几个任务。代码质量和一致性参差不齐。 | **Crawl**：在写任何代码之前，工程师与 Claude 商定方法，包括改哪些文件、跑哪些测试；Claude 工作时他们评审每一处编辑和命令。**Walk**：Claude 用共享技能、钩子和一份维护良好的 `CLAUDE.md`，在自动模式下从 `spec.md` 构建。**Run**：工程师[同时运行多个会话][26]，每个在自己的环境里、处于[你设定的限制之内][12]，并有清晰的完成定义。 |
| **测试** | 缺陷发现得晚，导致人们要反复检查 Claude 的工作。 | **Crawl**：工程师开 PR 前跑一些检查，但不成体系。**Walk**：`CLAUDE.md` 告诉 Claude 在说工作完成前先跑[构建、测试和 lint][27]；Claude 修复问题并展示结果；卡住或需要决策时工程师介入。**Run**：PR 打开前，Claude 还用[验证循环][13]和 `/code-review` 这类技能找 bug、用 `/verify` 检查变更在应用里是否真的生效。[评估][27]用真实任务来显示对 Claude 设置的改动是让它的工作变好还是变坏。 |
| **部署** | CI 因为跑了不必要的测试或作业等机器而耗时长。PR 数量超过人能评审的速度。 | **Crawl**：CI 对每个 PR 跑相同的测试；工程师手工并借助 Claude 评审同事的 PR；作者修订后再请求评审。**Walk**：Claude[帮助诊断 CI 失败][28]并用团队的 `REVIEW.md`[评审每个 PR][28]；工程师运行类似 [`/ship`][29]的斜杠命令来开 PR，让 Claude 处理评审意见和失败的检查；代码负责人批准每个 PR；一个钩子会拦住 Claude 的 Bash 部署命令，直到发布经理批准。**Run**：团队用[测试影响分析][30]来选择每个 PR 跑哪些测试；[PR Steward][31]（beta）处理评审反馈和失败的 CI 检查；[Claude Approvals][32]（beta）用团队设定的规则和风险等级，决定谁需要批准每个变更、以及 Claude 何时可以自行批准。 |
| **维护** | 紧急事故等人响应；两次扫描之间发现新的漏洞。 | **Crawl**：人随到随响应告警和事故；发布或审计前跑安全扫描。**Walk**：当某个指标超出正常范围，脚本会用只读权限[启动 Claude][33]；Claude 调查并写一份 `intent.md`，然后由服务负责人或值班工程师决定是现在修、排期还是忽略。[Claude Security][4]（beta）定期扫描代码、核查发现、并给出补丁供人评审。**Run**：对严重问题，Claude 可以开 PR 供评审，或启动一个预先批准的 runbook。[Claude Tag][34]是 Slack 里第一个响应事故的角色；人引导它并授权它的动作。团队为修复的每个事故、发现的每类漏洞加一条评估。 |

## Step 3：修好你选中的瓶颈

把你选的方案用在一个真实变更上，用你自己的代码和控制措施。这一步结束时，变更已上线，你可以把结果与基线对比。

### 为新流程做准备

一种做法是办一场工作坊，让团队一起构建一个特性。下面这些要早点开始准备，因为有些比工作坊本身更耗时：

- 在一个现有仓库上做一个核心特性，产品负责人在场。一份有 8 个特性的 PRD 太大；一个人的变更对一个 pod（4 到 6 人的小组）来说太小。
- 真实的、脱敏后的系统输入样例，以及至少 10 个带预期结果的验收用例
- 仓库里的策略与标准，每一条都有指定的负责人
- 所有参与者的仓库和 CI 权限，以及一种部署到生产的方式
- 工具与系统的安全、单点登录和连接器批准
- 所有人到场。有人远程时，由一个人共享屏幕，并行工作停止。

在工作坊前两天一起核对这份清单。如果文档或测试用例缺失，就换一个用例。工作坊期间你不会有时间去创建它们。

### 执行变更

按 Step 2 里针对所选阶段的推进路径来做。每一步先手工提示，然后把能可靠运行的步骤自动化。要把一条策略变成强制规则，先把它写成技能。对每一条没有例外的规则，用一个钩子来实现。

![](assets/img-007.png)

图 7：自动化之前先测试 agent，三张卡从左到右：1 手工（By hand，你提示每一步，直到它能抓到你过去犯过的 bug）→ 2 影子（In shadow，Claude 评审但不采取行动，直到它不漏掉你的评审者抓到的任何严重问题）→ 3 自动化（Automated，Claude 在你批准之前先评审，若回退率上升就暂停）。底部声明：这是代码评审的示例检查，开始前请设定你自己的检查。

**先让新 agent 在影子模式下运行：**

1. 用你的评估集给它打分。
2. 让它评估真实变更，但不采取行动。
3. 把它的输出与团队的决定对比。

在 Anthropic，新的 AI 评审者[以影子模式起步][11]，人们先批准它们的意见，直到信任这个评审者。处于 beta 的 [Claude Approvals][35]有一个仅供观察的模式，用途相同。第一个变更上线后，影子模式仍可继续。当你改了规则、技能或模型时，重新跑一遍评估集。

### 对比与推广

把结果与基线对比，记录差距。如果你在保持回退平稳的同时达到了速度目标，就增加更多团队。

![](assets/img-008.png)

图 8：上线 30 天后检查试点是否奏效。是一个 2×2 四格：列为回退率（未上升＝质量保持 / 上升＝质量下降），行为交付时间（15 天 / 更久）。四格结论：15 天且质量保持→推广到更多团队；15 天但质量下降→为漏掉的 bug 补测试；更久但质量保持→复查瓶颈；更久且质量下降→退回影子模式。

**把第一批团队的标准分享出去。** 当他们就一套框架达成一致时，领导者应当支持它，并帮助新团队采用。没有统一标准，各团队就会各用各的方法。

所有团队使用相同的意图格式、评审策略和批准关卡。在这些限制之内，团队可以自由选择自己的工作方式，并提出对标准的修改。

把学到的东西记录在整个人公司都能用上的地方。为此，把私人在笔记本电脑上的设置，迁移到共享的技能、插件和托管设置里。

给共享插件指定明确的负责人。我们建议由来自不同团队的两到三名工程师负责，他们审核内容并保持其更新。最低限度，也要[让一个人对设置和插件有权限][36]。[托管设置][37]可以为所有人安装这些插件。

## 这一切辛苦的回报？一个新瓶颈。

修好一个瓶颈后，通常会出现一个新的。我们的副 CISO [写到][11]，根据他的经验，测试和 CI 是做出这一转变的工程团队最痛苦的瓶颈。

这并不意味着你的努力白费。每一个瓶颈，都让你离完成向 AI 原生 SDLC 的演进更近一步。

## 附录：常见问题

### 我们已经用其他工具跟踪工作，必须把所有东西都搬到 git 里的 markdown 吗？

不必。你可以把现有工具和 markdown 一起用。对每一件产物（比如一份规格或一个工单），选定一个事实来源，并把两份副本互相链接。先从每条记录链接到它的提交开始。

### 我们会不再读代码吗？

对某些代码，可能会有那么一天。如今很少有工程师读汇编了，某些源代码也可能走上同样的路。这没有一刀切——每个组织和团队都应按自己的需要来决定。

### 怎样让我们的代码库便于 agent 读取和检查？

Agent 需要两样东西：关于你代码的上下文，以及确定性的检查（比如测试和 lint 规则），用来显示它的工作是否正确。按你的代码库类型选择方法。

对团队经常改动的现代应用，让 Claude 读仓库并起草一份地图。仓库负责人修正并合并它，供后续步骤使用。地图应当包括：

- 主要的代码区域
- 每个区域如何构建和测试
- 团队的惯例
- 新工程师常见的问题

对遗留应用和单一代码仓库（monorepo），一份地图可能不够。把当前的技术和非技术文档放在 Claude 能访问的地方，比如 wiki。可以包括：

- API 文档
- 业务规则与逻辑
- 关键工作流如何运行

还要测量你的测试命令耗时多久。如果超过大约两分钟，就为你打算改动的那个区域找一个更快的测试子集。

### 我们的代码库有几十年历史，从哪里开始？

这是我们看到的最难的情况。不要从最脆弱的系统开始。从一个小任务入手，比如测试覆盖率、值班分诊或一次迁移。关于这项更大的工程，见我们的[《如何为 AI 驱动的代码现代化项目做准备》][38]。

### 我们有一个非常大的单一代码仓库，Claude Code 能处理吗？

能，但更大的仓库需要更谨慎的设置：

- 从一个包或子系统开始。从那个目录启动 Claude，这样它会加载本地的 `CLAUDE.md` 和共享的根文件。
- 给每个区域自己的测试和 lint 命令。
- 阻止读取生成的代码和第三方内置代码。
- 加一个代码智能插件，让 Claude 无需全文件扫描就能找到符号。
- 如果一个变更跨多个包，先规划好，并保持在同一个会话里。
- 给这套共享设置指定一个负责人。

[大型代码库指南][39]有相关设置。[我们关于大型代码库的文章][36]讲了铺开和所有权。

### 我们的工作分散在多个仓库和工具里，Claude 怎么找到它需要的东西？

在调整评审之前，先把 Claude 连到变更会用到的系统上：

1. 拿一个真实变更。列出每一处持有它信息的地方，比如仓库、跟踪系统和设计文档。
2. 让你当前的访问规则下，Claude 能查询每一处。
3. 用高级工程师能回答的问题来测试 Claude。如果某个答案错了，就修那个工具或删掉那份旧文档。

### 如果一个变更跨好几个服务和团队怎么办？

给这份规格指定一个负责人。每个团队写一份链接到该规格的子规格，并说明本团队的责任。构建开始前，对比各子规格之间的缺口和重叠。只有当意图跨越很多仓库时，《playbook》[1]才建议建一个专门的意图仓库。

## 参考资料

- [1] AI-native SDLC playbook <https://claude.com/resources/articles/the-ai-native-sdlc-playbook>
- [2] our experience at Anthropic <https://claude.dev/blog/solving-code-review-at-anthropic/>
- [3] Claude Ship <https://claude.com/product/claude-ship>
- [4] Claude Security <https://claude.com/product/claude-security>
- [5] Claude Academy course <https://academy.claude.com/courses/ai-native-sdlc-playbook>
- [6] Stripe deployed Claude Code to 1,370 engineers <https://claude.com/customers/stripe>
- [7] Code Review <https://claude.com/resources/articles/code-review-is-now-generally-available>
- [8] depend on the provider <https://code.claude.com/docs/en/feature-availability>
- [9] export telemetry <https://code.claude.com/docs/en/monitoring-usage>
- [10] cut permission prompts by 84% <https://www.anthropic.com/engineering/how-we-contain-claude>
- [11] only an approved list of destinations <https://claude.com/resources/articles/how-anthropic-secures-its-ai-native-software-development-lifecycle>
- [12] The enterprise guide to securing coding agents <https://claude.com/resources/articles/enterprise-guide-to-securing-coding-agents>
- [13] verification skill <https://claude.com/resources/articles/building-verification-loops-in-claude-code-with-skills>
- [14] MCP server <https://code.claude.com/docs/en/mcp>
- [15] Intercom <https://www.intercom.com/blog/ai-is-approving-our-pull-requests-heres-how-we-made-it-safe>
- [16] effective output <https://www.salesforce.com/news/stories/agentic-shift-for-salesforce-engineers/>
- [17] Our PRs doubled every 45 days. Here's how code review kept up <https://claude.dev/blog/our-prs-doubled-every-45-days/>
- [18] Claude Approvals <https://code.claude.com/docs/en/approvals-classifiers>
- [19] "We always leave merges to main and deploys to production up to people." <https://claude.com/resources/articles/how-block-orchestrates-claude-fable-across-thousands-of-pull-requests>
- [20] built our reviewer's eval set <https://claude.dev/blog/solving-code-review-at-anthropic/#how-we-make-the-reviewer-better>
- [21] `/eval-builder` <https://code.claude.com/docs/en/eval-builder>
- [22] security tools <https://code.claude.com/docs/en/claude-security>
- [23] `intent.md` <https://claude.com/resources/articles/the-ai-native-sdlc-playbook#sd-s1>
- [24] `spec.md` <https://claude.com/resources/articles/the-ai-native-sdlc-playbook#sd-s2>
- [25] we now plan more <https://claude.com/resources/articles/running-an-ai-native-engineering-org>
- [26] several sessions at once <https://claude.com/resources/articles/projects-redesigned>
- [27] build, tests and lint <https://claude.com/resources/articles/the-ai-native-sdlc-playbook#sd-s4>
- [28] helps diagnose CI failures <https://claude.com/resources/articles/the-ai-native-sdlc-playbook#sd-s5>
- [29] `/ship` <https://code.claude.com/docs/en/ship-command>
- [30] test impact analysis <https://claude.com/resources/articles/agentic-coding-is-straining-ci-heres-how-we-scaled-test-impact-analysis-at-anthropic>
- [31] PR Steward <https://claude.dev/blog/the-work-after-you-open-a-pr/>
- [32] Claude Approvals <https://code.claude.com/docs/en/approvals>
- [33] starts Claude <https://claude.com/resources/articles/the-ai-native-sdlc-playbook#sd-s6>
- [34] Claude Tag <https://claude.com/resources/articles/ai-ci-cd-on-call>
- [35] Claude Approvals <https://code.claude.com/docs/en/claude-ship>
- [36] give one person authority over settings and plugins <https://claude.com/resources/articles/how-claude-code-works-in-large-codebases-best-practices-and-where-to-start>
- [37] Managed settings <https://code.claude.com/docs/en/plugins/org>
- [38] preparing for AI-driven code modernization <https://claude.com/resources/articles/how-to-prepare-for-ai-driven-code-modernization-projects>
- [39] large codebase guide <https://code.claude.com/docs/en/large-codebases>
