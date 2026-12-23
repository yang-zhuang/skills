# 构建持久化 Agent（Building Persistent Agents）

过去几年，构建 agent 的大部分工作都花在让模型把某个具体任务做得够好。如今模型和 harness（包裹模型、管理上下文与执行的外壳）已经足够强，我们可以把 agent 推得更远：去完成更宏大的目标，而不是一次性任务。我们把这类新 agent 称为**持久化 agent（persistent agents）**，它们：

- 朝着一个跨越单次运行的**目标**努力；
- **始终在线（always-on）**，有事发生时醒来，从中断处接着干；
- **随时间进步（get better over time）**，从过去的运行中学习；
- **多人、多界面（multiplayer and multi-surface）**，直接在我们已经在使用、跨人和团队的系统里工作。

构建 agent 最难的部分，一直是让它们按你想要的方式行事。持久化 agent 更自主，你无法在规定精确行为的同时又不剥夺这种自主性。更好的办法是从三个视角审视它们的行为：

- **设计出的行为（Designed behavior）**：怎样在不写死每一步的前提下，塑造 agent 让它取得进展？靠的是管理上下文的 harness 和可靠的运行时基础设施。
- **观察到的行为（Observed behavior）**：大部分工作发生在看不见的地方，你怎么知道它在变好？靠的是 [trace 与 eval（追踪与评估）][1]、以及 agent 辅助的分析。
- **治理出的行为（Governed behavior）**：怎样约束它代表不同人能做什么？这些边界和权限必须被确定性地强制执行。

本篇白皮书讨论行业如何演进到持久化 agent 架构、定义这一新品类的核心特征，以及 [LangSmith][2]（agent 工程平台）如何特别适合帮助团队设计、观察和治理这些 agent 的行为。

## 我们如何走到这里

自四年前 [ChatGPT 发布][3]以来，出现了几次显著的跃迁，拓宽了 LLM 能承担的工作：

![](assets/img-001.png)

『图 1：LLM 能力演进的阶梯：LLMs → Tool calling（工具调用）→ Reasoning models（推理模型）→ Coding agents（编程 agent）→ Persistent agents（持久化 agent），逐级升高、能力覆盖更长的时间跨度，最高一级标注"We are here"，表示持久化 agent 是当前的落点。』

几个关键变化包括：LLM 能生成文本和代码，催生大量应用；工具调用让模型通过函数访问 API 和外部服务，采取真实世界的行动；推理模型让 agent 能处理更长、更复杂的任务；编程 agent 是第一个能可靠完成复杂任务的垂直应用，其他垂直领域的团队随后借鉴了同样的 harness 设计；持久化 agent 把这些能力整合起来，让 agent 在更长时间跨度上主动朝目标推进。

### 持久化 agent 的例子

- **通用个人与职场 agent**：[**OpenClaw**][4] 是这类中第一个广为人知的 agent，这个开源项目普及了"始终在线、主动的个人 agent"这一理念，它跑在本地笔记本上，因配置略偏技术而受开发者欢迎。更近的个人 agent 如 [**Meta's Muse**][5]，能代表用户在真实世界采取行动（购物、预约），并依赖持久化记忆快速学习用户偏好。各大 AI 实验室也推出了面向知识工作、云端托管的常驻 agent，如 [**Claude Duet**][6] 等，与个人 agent 类似，只是以业务目标为导向。
- **我们 LangChain 内部的许多 agent 也是持久化的**：我们的销售 agent [**GTM Agent**][7] 会盯新线索和回复、发每日简报、起草外发邮件，跨 Slack 和一个把 CRM、邮件、电话整合进统一销售工作区的自定义界面无缝使用。我们做 agent 工程的 agent [**LangSmith Engine**][8] 会朝着你设定的目标工作：你描述想要的产出（例如"无需转人工就完成预订"），Engine 帮你从 trace 里挑一个衡量它的指标，持续分析线上 trace、把改进机会按目标归类、写出建议的改动，让团队更快提升 agent 质量。
- **垂直与特定领域的企业 agent**：[**Actively**][9] 为销售团队构建常驻 agent，调研客户、起草外联供销售代表批准，其新一代 agent 叫"motions"，每个只负责一项工作（如外联），跨大量客户持续优化。[**Harmonic**][10] 是面向风险投资人的初创发现平台，其深度研究 agent [**Scouts**][11] 能自我调度，主动向用户呈现研究发现。

本文后面会反复回到这些例子，看它们如何体现持久化 agent 的特征。

## 什么让 Agent 成为持久化的

我们观察到四根支柱共同定义了持久化 agent。其中许多特征在早期的 agent 时代就已扮演重要角色，但持久化 agent 把它们组合起来，赋予更强的自主能力。

### 目标导向

大多数 agent 处理一次性任务，任务完成就停下。持久化 agent 则朝更宏大的目标努力。从任务到目标的[转变][12]归结为两点：

1. 目标指定的是**结果**，而不是动作；
2. 目标是一项**持续的责任**，而不是有边界的任务。

例如，"写这篇文章"是一次性任务；"增长博客读者数"是一个目标——agent 自己决定需要哪些任务，比如选题、撰写文章、回复评论。

要实现结果，agent 需要衡量进展，并在停滞时自我纠正。最佳做法是给目标一个可衡量的指标，让 agent 能对照追踪。对博客来说，目标可能是今年读者增长 50%，用页面浏览量和分享数追踪。

![](assets/img-002.png)

『图 2：任务与目标对比。左侧"任务：写这篇文章"是一条直线走到"完成"，标注 Action（动作）、Bounded（有界）；右侧"目标：增长博客读者数（今年 +50%）"是一个循环，产出选题、撰稿、回复读者三项子任务，标注 Outcome（结果）、Ongoing（持续）。』

> 📖 [Hone 的 Engines][13]（不要与 LangSmith Engine 混淆）展示了目标导向 agent 在实践中的样子。公司给 Engine 一个结果，如"提升客户留存"。Engine 学习公司的系统和人员，弄清楚这个结果需要什么，然后持续干上几天、几周甚至几个月。Engines 的独特之处在于强调指标：每个 Engine 都被分配了与经济价值直接挂钩的 KPI。

> 📖 [LangSmith Engine][14] 是另一个目标导向 agent。团队说出想从 agent 得到的结果，如"无需转人工就完成预订"，Engine 帮忙挑一个指标来追踪它，用这个指标决定调查哪些线上 trace、建议哪些修复，并在团队发布改动后追踪进展。

#### 设计目标

agent 朝目标工作时，需要恰当的上下文来设计和执行目标所需的任务。例如，一个做销售线索的 agent 需要知道如何做外联、如何写出有效的邮件。提炼这些上下文很难，尤其是那些主要存在于人脑里、或散落在文档、Slack 消息和邮件里的领域知识。把这些知识固化给 agent 是迭代式的：agent 写一封邮件，你纠正它，它下次应当记住你的偏好。

> 📖 [Actively][9]（做 GTM agent）重构了 agent 的划分方式，让反馈更容易。起初每个客户一个 agent，目标是推动该客户成交。但最难得的经验，比如如何写好一封外联邮件，靠的是品味和业务策略，适用于所有客户，这意味着销售代表不得不在 agent 之间反复做同样的纠正。Actively 最近围绕 motions 重建了 agent：一个 motion 是一项工作（如外联），跨大量客户完成。销售代表现在把相似的工作放一起审核，一次纠正就能带到每个客户。

![](assets/img-003.png)

『图 3：Actively 的 agent 划分对比。左"之前：每个客户一个 agent"，销售代表下有 Account A/B/C 三个 agent，各自的 Learnings（学习所得）彼此孤立；右"之后：每个 motion 一个 agent"，销售代表下有 Outbounding 和 Early-stage deal progression 两个 agent，Learnings 在 A/B/C 间共享，底部 Context-gathering agents 向它们提供账户上下文。』

> 💡 [目标工程（Goal engineering）][15]是一门新兴学科，对 agent 工程师杠杆很高。正如我们最近一篇文章所说："如果你的 agent 的划分范围，让人很容易对它工作给出大量高质量反馈，那将极大帮助你构建一个能可靠追求长周期目标的 agent。"

#### 对齐

让 agent 放开手脚去追求目标，一个挑战是模型（尤其是前沿模型）容易出现[奖励黑客（reward hacking）][16]：agent 可能以难以预料的方式作弊来达成结果。经典例子是一个被要求"清除代码库里所有 bug"的 agent，直接删掉整个代码库（因为"没有代码就没有 bug"）。

对齐远未解决，但可以从几个角度入手：模型在训练时变得内在更对齐（由模型实验室完成）；可观测性，让你监控 agent 行为、在早期抓住作弊和漏洞；治理，限制 agent 能采取的行动（让删除代码库这类破坏性动作根本不可能）。后面几节会详述可观测性和治理。

### 始终在线

最早的 agent 是聊天机器人，只有用户发消息时才运行。2025 年初我们写过[环境 agent（ambient agents）][17]，它们响应事件或按计划运行，而不是等待提示。持久化 agent 与环境 agent 的区别在于：它能自我编排，自己决定响应哪些事件、接下来做什么，以服务于它的目标。

> 📖 [LangSmith Engine][18] 是一个始终在线 agent 的例子。它按一个为成本和性能调优的动态计划，批量审查线上 trace。每次运行把反复出现的失败归成问题，并为每个问题提出修复建议。

三个特征让 agent 始终在线：

1. **事件驱动（Event-driven）**：现实世界发生某事或计划触发时就开始工作，不等提示；
2. **高可用（Highly available）**：即使它在后台忙别的事，用户仍能触达它、指挥它；
3. **主动（Proactive）**：它自己安排检查点，即使外部什么都没发生，也持续朝目标推进。

#### 事件驱动

始终在线 agent 的第一条标准是事件驱动：它能被真实世界事件、定时任务以及人的提示触发。Anthropic 把这类称为 [always-on agents][19]，因为它们实时响应外部事件。下图展示了三类事件源。

![](assets/img-004.png)

『图 4：始终在线 agent 的触发源。三类事件——Real-world events（真实世界事件：新邮件、PR 被打开）、Developer schedules（开发者设定的计划：夜间记忆更新、每周清理 stale PR）、Agent schedules（agent 自己设的计划：明天跟进、你要求的每日简报）——都汇入中央的 Agent；Agent 还能通过"Schedules its own"回流，自我调度新的触发。』

细看这些[事件源][20]：

1. **真实世界事件**：当 agent 所连接的系统（如 GitHub、邮件或 Slack）里发生某事时触发。

> 📖 我们的 [GTM Agent][7] 响应 Salesforce 事件。新线索进来时，它先检查有没有不该联系的理由，比如最近的工单或本周早些时候同事的邮件，然后调研这条线索，把草稿发到 Slack 给销售代表批准。

2. **开发者计划**：由开发者预设、按固定频率运行。

> 📖 [GTM Agent][7] 有一个开发者设定的每周任务，压缩每位销售代表保存的风格与写作偏好，让它随时间越来越擅长代他们写作。

3. **agent 计划**：由 agent 自己配置，它用一个工具[安排自己的运行][21]以持续朝目标推进，并根据反馈调整（如改变某份报告的频率）。当 agent 主动设下这些计划，它就是"主动的"，我们在下面详述。

> 📖 [Harmonic][22] 是面向风险投资人的初创发现平台，把自我调度做进了它的研究 agent [Scout][11]。投资人用自然语言描述一个周期性任务，如"每周一给我看竞争对手上周成交的交易"，Scout 就[按这个频率自我调度][23]并交付相应报告。

#### 高可用

持久化 agent 同时处理多个任务以追求目标，如果它忙完一件才理你，用起来会很挫败。高可用意味着：即使后台还有工作在跑，用户一发消息它就及时回应。

DeepSeek 把这一特质称为"productive"，用在它称为 [*Super-agents*][24] 的持久化 agent 上。做法是把 agent 一分为二：一个与用户对话的编排器，和在后台执行任务的工作者。编排器从不等待那些工作，所以始终对用户可用，用户可以在任务运行时提新要求或实时调整。可用性还取决于你在*哪里*能触达 agent，我们在下面的多界面一节详述。

> 📖 我们的 [GTM Agent][7] 把客户调研交给并行运行在后台的子 agent。调研进行时，销售代表仍能在 Slack 里实时给 agent 发消息。

#### 主动

主动 agent 自己安排运行，以持续朝目标推进。这建立在上面事件驱动一节讲的 agent 计划之上。持久化 agent 通常通过两种机制做到：

1. **心跳（heartbeat）**：一种按固定间隔运行的特殊计划，带着"继续朝目标推进"的通用指令。

> 📖 [OpenClaw][25] 默认每 30 分钟由一次心跳唤醒。每次心跳它读一份简短清单，判断有没有需要你关注的事；没有就保持安静。心跳期间它还能改写这份清单，从而改变下次检查的内容。

2. **调度器（scheduler）**：让 agent 为具体任务安排自己的运行，不必依赖固定计划。自我调度正是持久化 agent 自我编排的方式，也是它区别于环境 agent 之处。

### 随时间进步

持久化 agent 通过一种叫记忆（memory）的原语来学习和进步。agent 的记忆很像人的记忆：就是随时间学到的信息。就像人从经验中学习、下次遇到类似情况时调用它，agent 也能把一次会话学到的存起来，在下一次使用。

记忆对持久化 agent 非常重要，因为它承载着如何在目标上取得进展的最关键上下文。记忆越好，agent 越快达成目标。

想想一位新同事：你期待他随时间越来越胜任。他从几类信号中学习，agent 也能从同样的信号学习：

- **种子（seed）**：已有的知识，给他一个起点，比如入职第一周读的文档；
- **反馈（feedback）**：对他工作的评价，比如经理对初稿或 PR 的批注；
- **结果（outcomes）**：他所做之事的结果，往往延迟到来，比如他参与的一次发布是否达标；
- **发现（discovery）**：过程中发现的信息，比如弄清哪位同事负责哪些客户。

下图展示这些记忆来源如何融入 agent 的执行。

![](assets/img-005.png)

『图 5：记忆生命周期。Seed 注入 Memory（AGENTS.md、contacts.md、voice.md、projects.md 等文件）→ Agent proposes（agent 提出方案）→ Feedback（反馈）→ Agent acts（agent 行动）→ Outcomes（结果）与 Discovery（发现）；Feedback、Outcomes、Discovery 都汇入 Dreaming（更新记忆的后台任务），Dreaming 再把更新写回 Memory，形成闭环。』

> 📖 我们的 [GTM Agent][7] 为 LangChain 的销售代表调研新线索、起草外联邮件。它从每类信号中学习：  
> • **种子**：领域专家帮忙写下来的组织知识；  
> • **反馈**：代表修改草稿时，GTM Agent 对比两个版本，记下这次修改透露的该代表风格，下次起草前先读这些笔记；  
> • **结果**：邮件的回复（或没有回复）可关联回草稿，让 agent 随时间学会哪些写作策略更有效；  
> • **发现**：调研中发现的一个账户状态变化，会影响下一封草稿的内容。  
> 它学到的一切都塑造着它处理下一条线索的方式，让每次运行时都准备得更充分、更能转化潜在客户。

#### 记忆基础设施

存记忆是容易的部分，数据结构通常简单到就是一个文件。文件很好，因为模型读写文件很在行，格式也便于人审查和审计。难的是让记忆随增长仍保持有用，也就是决定什么值得保留、清理那些过时或互相矛盾的记录。

一种管理方式是 *dreaming*（做梦）：一次按计划的后台运行，读取 agent 最近的 trace，在下次运行前更新它的记忆。GTM Agent 的版本是一个每周任务，压缩每位代表的风格笔记。Dreaming 也符合持久化 agent 的原语：它是一个事件驱动、由开发者设定计划的任务，所以 agent 可以把它当作服务于目标的又一项工作来管理，并在此过程中改进自己。

### 多人、多界面

持久化 agent 有能力像队友一样工作。为此，它需要能在团队环境里工作（多人），并在团队工作的地方工作（跨平台，即多界面）。

#### 多人

多人 agent 指能在同一会话里被许多不同用户调用的 agent。我们在 LangChain 的所有 agent 都是多人的：它们能在 Slack 私信里、也能在启用多人体验的频道里被访问。在工作的地方就能用上 agent 非常有用，而对很多人来说，大量工作就发生在这些团队环境里。

多人权限很难管理，因为会话里每条消息都可能来自不同的人。所以 agent 必须根据上下文和对话参与者，判断该开放哪些工具和凭证。

> 📖 我们的 [GTM Agent][7] 从销售团队起步，扩散到全公司。工程师用它查产品使用情况，客户成功团队在续约电话前拉支持历史。像邮件这种"以某个人身份行动"的工具，只在与 agent 的私信里可用；在共享频道里它们被关闭，这样频道里没人能通过它触达同事的收件箱。

#### 多界面

多界面 agent 能从不止一个地方被触达、并在那里回应，因为不同的工作适合不同的平台。

> 📖 我们的 [GTM Agent][7] 在 Slack 和一个 Web 应用里都能用。在 Slack 里，代表可以批准逐条进来的 Gmail 草稿。但我们发现这种体验对批量审核不可持续，于是[建了一个自定义审核界面][26]来处理批量工作。

管理多界面交互很难，因为不同界面能力不同、用户预期也不同。比如在 Slack 里，用户预期收发消息和文件；在邮件里，预期直接编辑 agent 生成的内容。所以 agent 的状态必须存在于所有这些界面之外，才能让一项活动在一处开始、在另一处继续。这带来了架构挑战（让持久化状态完全独立于客户端），我们在下面的基础设施一节讨论。

### 四根支柱如何交织

实践中，这四根支柱彼此交织：

- **目标导向**的 agent 依赖于事件驱动，因为它必须在对话间隙把自己唤醒、持续推进；
- 与目标的对齐依赖于**随时间进步**，因为用户反馈对推动进展、保持与目标对齐至关重要（如 Actively 的例子）；
- **多界面**有助于让 agent 感觉始终在线，前提是它在人们触达它的每个界面上体验一致。

要构建具备这些品质的持久化 agent，你需要一个平台，帮你设计 agent 应有的行为、观察它实际做了什么、治理它被允许做什么。接下来三节讲 LangSmith 如何分别支持这三点。

## 设计出的行为

设计一个 agent 的行为，要考虑两个独立的部分。第一是核心 agent **harness**，它控制 agent 被启动后如何行事：如何响应用户请求、如何管理上下文等等。第二是 agent 周围的**基础设施**，它决定 agent 如何被启动、如何运行（从系统角度看）。

对简单的聊天 agent，基础设施不复杂：它们从一次聊天启动，通常只跑一次或几次 LLM 调用，所以大部分技术复杂度在 harness 里。持久化 agent 的调用方式多得多，比如被事件触发、跨界面，运行时间跨度也长得多。这让基础设施变得和 harness 一样重要。

理解这种划分的一个办法是**医生与医院**的类比。你的 agent 的 **harness**，连同它运行的模型，是医生：精于本职工作，能综合病人的病史、从过去的结果中学习、为复杂治疗方案与专家协调、在风险操作前停下来征得同意。

再好的医生也无法只靠脑子经营一家诊所。医院的运营处理其余一切：前台办理挂号和预约复诊、分诊板让急症排在日常检查之前、病历在宕机或三天等待审批期间保留每一步、监护设备让任何人都能查看病情。这些运营就是 agent 的 **runtime（运行时）**。

医院还给医生提供工作所需的设备和设施，从听诊器、X 光机到手术室。对 agent 来说，那是它的**环境**：它使用的沙箱、连接和文件系统。运行时与环境合起来构成**基础设施**。医院把这一切置于同一屋檐下，而 [LangSmith Managed Agents][27] 为持久化 agent 扮演这个角色，把 harness 和基础设施打包成一个产品。下面逐层展开，从 harness 开始。

![](assets/img-006.png)

『图 6：医院类比映射。左侧医院三层——Doctor（医生，精于本职工作）、Hospital operations（医院运营：前台、分诊、病历、监护）、Medical equipment（医疗设备：听诊器、X 光、手术室）——分别映射到右侧 LangSmith Managed Agents 的三层：Deep Agents（Harness）、Agent Server（Runtime）、Agent environment（沙箱、连接、文件系统）。』

### Harness

agent 可以定义为模型加上它的 harness。harness 的职责是在恰当的时刻把恰当的上下文交给模型，让它能可靠完成给定任务。

很长一段时间里，"上下文工程"很难，因为模型的上下文窗口相对小。即便 agent 只专注一小组任务，要把正确的上下文塞进这个窗口也不容易。

持久化 agent 的特征给 harness 带来了新的上下文工程挑战。本节探讨我们的开源 harness [Deep Agents][28] 如何专为驱动持久化 agent 而设计。它的核心非常擅长在任务需要时即时组装上下文。

![](assets/img-007.png)

『图 7：Deep Agents harness。中心是"即时上下文组装（Just-in-time context assembly）"，四周按四根支柱分布能力：目标导向（Summarization 摘要、Offloading 卸载、Tool search 工具搜索、Skills 技能、Middleware 中间件）、始终在线（Self-scheduling 自我调度、Async subagents 异步子 agent）、随时间进步（Memory 记忆、Filesystem 文件系统）、多人多界面（Context per user 按用户区分上下文、Context per surface 按界面区分上下文、Streaming 流式输出）。』

#### 目标导向

持久化 agent 朝一个目标工作数小时或数天，其上下文会增长到远超单个窗口能容纳的程度。Deep Agents 用[两种策略][29]管理：线程接近上下文上限时做摘要；把大的工具输入/输出卸载到文件系统，agent 需要时再读回。

目标导向 agent 带着大量自主性运行。要处理跨团队的目标，它们需要通过工具和 API 触达许多不同系统，从以 skills 形式存储的海量知识库和 runbook 中提取。这给了它们一大堆每项任务*可能*需要的工具、技能、知识数据源，若全部预先加载会压垮上下文窗口。有了渐进式披露（progressive disclosure），agent 先看到每个工具和技能的简短描述，只在任务需要时才加载或调用完整资源。

> 💡 渐进式披露，指给 agent 一个资源的简短摘要，只在需要时加载完整内容。[Skills][30] 默认就是这么工作的：agent 启动时读每个技能的名字和描述，只在任务匹配时才读完整工作流。[工具搜索][31]对工具做同样的事，先把工具 schema 收起来，等模型搜索到需要的那个才给出。文件系统把这套做法扩展到极致：技能和卸载的工具结果都以文件形式存在，agent 可以按需列出、搜索、读取。

如上所述，对齐是目标导向 agent 的一个挑战。Deep Agents 暴露了一个叫 [middleware（中间件）][32]的原语，让你能挂到 agent 循环的任何一点，为你的业务添加确定性检查或护栏。这有助于在运行时强制对齐。

#### 始终在线

让持久化 agent"主动"的一个核心特征，是它组织工作（并自我调度运行）的能力。Deep Agent 附带一个可选工具，允许它安排自己的运行。

始终在线还意味着工作进行中要保持可用。Deep Agents 设计时支持[异步子 agent][33]，让编排器把任务交给后台工作者，从而对终端用户保持可用。

![](assets/img-008.png)

『图 8：异步子 agent 时序图。用户 Request → Agent 回"Started, I'll report back（已开始，稍后汇报）"，随即把任务 start_async_task 交给 Subagent 后进入 Free（空闲）；期间用户发 New message，Agent 立即 Reply（保持可用）；Subagent 完成后 Reports back，Agent 再把结果 Reply with the result 发回用户。』

#### 随时间进步

持久化 agent 运行越久应当越好。在 Deep Agents 里，[记忆][34]以文件形式存在一个虚拟文件系统中，agent 工作时读写它。

记忆可以按以下层级划分作用域：

- **用户级记忆**：保存个人的偏好，比如希望报告如何排版，只对该用户隔离；
- **agent 级记忆**：在所有用户间共享，agent 借每次对话积累关于自身工作的知识；
- **组织级记忆**：如公司政策，通常只读，可在多个 agent 间共享。

Deep Agents 把记忆当作一等公民，支持在系统提示词里预先加载记忆，或通过[虚拟文件系统][35]做渐进式披露。

#### 多人、多界面

持久化 agent 为许多人、跨 Slack 和邮件等界面服务。每次运行可能来自不同用户，带着不同权限和数据源，所以 harness 必须即时备好恰当的上下文。在 Deep Agents 里，[中间件][32]能在会话中途重新配置 agent 的提示词、工具和技能，让它只拿到当前用户被允许使用的东西，即便权限在对话中途发生变化。

流式输出让跨界面的体验保持一致。agent 跑一次运行时，harness 发出结构化事件：token、工具调用、状态更新、子 agent 进展。任何客户端都能订阅该线程的流。这意味着有人可以在 Slack 里发起任务，在 agent 仍在运行时，于 Web 应用里实时观看进展。

### 运行时

我们构建了 [LangSmith Agent Server][36] 作为持久化 agent 的运行时。回到医院类比，你的 harness 是医生，而 **LangSmith Agent Server** 运营着医生周围的医院：它的 API 是办理挂号的前台，计划安排复诊；队列像分诊板，把急症排在日常检查前；持久化执行是病历，在宕机和长时间等待中保留每一步；流式输出是任何人都能查看的监护设备。

下面是运行时中对持久化 agent 最重要的部分。

![](assets/img-009.png)

『图 9：LangSmith Agent Server 运行时架构。左侧 Events（webhook、已完成的子 agent）和 Clients（Web app、Slack、API）进入 Agent Server APIs（线程、实时与后台运行）→ Queues and steering（优先级、双重发消息）→ Durable execution（你的 agent harness），后者与 Durable state（检查点、待审批）双向读写，并通向 Models and tools 与 Long-term memory（LangGraph store 或 Context Hub）；Schedules（cron 与 agent 自建）汇入队列；Streaming（每个已连接客户端）把 Live updates 回传给 Clients。底部图例按四根支柱配色：目标导向、始终在线、随时间进步、多人多界面。』

#### Agent Server API

Agent Server 充当 agent 始终在线的前门，像医院的前台。它暴露一个 API 来创建新线程（对话或会话）并在这些线程上提交新运行，因此任何前端、频道或事件都能触达 agent，即便它正空闲。

调用方可以实时调用一次运行做交互式聊天，或启动一个后台运行——它立即返回，服务器异步完成工作。外部事件，如 Slack 消息、GitHub webhook 或完成的子 agent，都调用同一个 API 在正确的线程上启动工作。

#### 计划

持久化 agent 还需要自己醒来，无需任何人调用。Agent Server 内置一个调度（cron）API，可以按重复的[计划][37]自动触发运行，或让 agent 安排自己的后续动作。一次计划运行可以开启新线程，也可以接着已有线程，于是每天的检查能记住前一天发现了什么。

#### 队列与引导（steering）

当一个持久化 agent 跨多个界面服务许多人、同时后台任务按计划触发时，会有大量来自不同界面的工作。你需要一个队列来组织这些工作、决定先做哪个。Agent Server 让你[给运行排优先级][38]，让紧急工作（如交互式聊天）排在后台工作（如计划任务）之前，即便在流量高峰时也是如此。

用户还会在 agent 已经运行到一半时发消息。[双重发消息（double texting）][39]决定接下来发生什么：默认新消息排队等候，你也可以选择中断当前运行。Agent Server 可靠地把工作排队，harness 决定 agent 如何回应它。

![](assets/img-010.png)

『图 10：双重发消息的五种处理策略，均以 Run 1（进行中）与 Run 2（新消息）对照展示：Reject（拒绝，Run 2 被丢弃）、Enqueue default（默认入队，Run 2 排队）、Interrupt（中断，Run 1 停下、Run 2 开始）、Rollback（回滚，Run 1 已执行步骤被撤销、Run 2 从头开始）、Steer（引导，新 Human 消息被实时插入 Run 1 当前步骤继续执行）。』

#### 持久化执行与状态

朝一个目标工作数天的 agent，途中会经历崩溃和重新部署。Agent Server 提供**持久化执行**（与 Temporal 等工作流引擎用于长时后端任务的模式相同），直接内建在 agent 运行时里。它把 agent 的进展和待处理的审批保存在运行进程之外，让工作能在崩溃和重新部署后存活。如果运行 agent 的机器宕机，另一台会从最后保存的步骤接着做，而不是从头开始；并且[重试][40]设有上限，避免一个持续失败的运行无限循环。

等待也是如此。当 agent 暂停等待人工审批时，它停在那里、不占用任何计算资源，只保留持久化状态；等决定在数小时或数天后到来时，从中断处继续。

![](assets/img-011.png)

『图 11：持久化执行。Model call → 检查点 → Tool call，此时 Worker 1 崩溃；Worker 2 从最近检查点恢复，重跑这次 Tool call（并检查它是否已经执行过）→ 检查点 → Waiting for approval（等待审批，期间不占计算资源，可能数小时或数天）→ 检查点 → Model call。每一步都设检查点，保证崩溃后可续跑、等待时不耗算力。』

#### 流式输出

对持久化 agent，流式输出必须与执行解耦。有人可能在笔记本上发起一个任务、关掉运行它的标签页，十分钟后用手机查看，而同事同时在看同一个线程。Agent Server 把运行中的 agent 与任何单一客户端连接分离：客户端可以[断开][41]而不停止运行，之后从任何界面[重新接入][42]，先补齐持久化的线程状态和最近的流事件，再恢复实时更新。

### LangSmith Managed Agents

Deep Agents 和 Agent Server 提供了一个 harness 来管理上下文、一个运行时让 agent 保持可用、持久、可引导，并带着计划、记忆以及进入人们工作场所的通路。

[LangSmith Managed Agents][27] 把 Deep Agents 的 harness 和 Agent Server 的运行时紧密打包成一个产品，还带上持久化 agent 开箱即用所需的高层构件。

在医院类比里，Managed Agents 就是医院本身。除了医生和医院的运营，它还提供设备和设施，像一间手术室：一个安全、隔离的空间，用于测试和高风险操作。对 agent 来说，那是它的环境：它使用的沙箱、连接和文件系统。

一切都放在一个干净的项目文件夹里，Managed Agents 处理接线和样板代码，让你专注于 agent 做什么。指令和技能以纯 Markdown 保存（`instructions.md` 和一个 `skills/` 文件夹），任何熟悉工作流的人都能和工程师一起迭代，与自定义工具、子 agent 和逻辑的 Python 或 TypeScript 代码并列。

![](assets/img-012.png)

『图 12：Managed Agents 全栈图。外层 LangSmith Managed Agents 包裹 LangSmith Agent Server。Users（Slack、GitHub、Linear）经 Channels（Slack、webhook）进入；Web app 直接进入 Agent Server APIs（threads and runs）→ Queues and steering（priority、double texting）→ Durable execution（内含 Deep Agents harnesses），与 Durable state（checkpoints and approvals）双向读写；Schedules（声明式与 agent 自建）和 Managed memory（agent 层与用户层）汇入；Durable execution 通向 Connections（共享或按用户的 OAuth）、Sandboxes（代码、浏览器、文件）与 Models and tools；Streaming（回复与实时更新）把 Updates 回传给 Web app。底部图例按四根支柱配色。』

把 harness 和基础设施打包进一个产品，还解锁了需要两层协同才能实现的能力：

#### 频道（Channels）

持久化 agent 需要存在于团队已经工作的地方。把 agent 接进一个消息应用，通常意味着写大量胶水代码：验证传入的 webhook、把每段对话映射到正确的 agent 线程、识别每条消息是谁发的、把回复路由回正确的地方。

一个[频道（channel）][43]替你处理这一切，无论通过 Slack 这样的预置集成，还是为任何能发 webhook 的服务自建频道。消息自动开启或续上正确的线程，回复回到同一对话；如果同一个人在 agent 仍在工作时发来跟进消息，它会在下一次模型调用时引导当前运行，而来自同事的消息则排队等候。

#### 连接（Connections）

当一个团队共用一个持久化 agent 时，给每个用户同一个 API key 很快就会出问题：要么人人都能看到彼此的私有数据，要么你得搭建一整套 OAuth 后端（回调路由、令牌存储、刷新逻辑、登录界面）才能代表每个人行动。

一个[连接（connection）][44]替你处理这些。它把 agent 连到 GitHub、Notion 或远程 MCP 服务器等外部服务，同时把凭证留在 LangSmith 而非你的代码库里。每个连接可以是：

- **agent 自有**：一个共享 key 或服务账号，用于团队级工具；
- **用户自有**：自动使用触发运行的那个人的凭证，于是 Alice 只看得到 Alice 的文档，Bob 只看得到 Bob 的。

对 OAuth 服务，Managed Agents 自动跑完整个登录往返：如果某位同事还没连接账号，运行就暂停、发给他一个授权链接（Slack 和 LangSmith Studio 内置），他批准后立刻接着跑。

#### 计划与自我调度工具

始终在线 agent 既需要可预测的例行流程，也需要能跟进自己的工作。Managed Agents 建立在 Agent Server 的调度 API 之上，让你能在项目文件夹里直接声明固定的重复[计划][21]（如工作日早间摘要或夜间清理），并在部署时自动配置好。

它还暴露一个运行时调度 API（`runtime.schedules`），你可以把它包进工具，让 agent 在对话中途自己创建一次性或重复计划，用于提醒或进度检查。因为 Managed Agents 把计划与频道、调用者身份关联起来，从一个 Slack 线程创建的计划会自动继承这两者，在该用户的上下文中运行，触发时把跟进消息直接发回同一对话。

#### 托管记忆

因为运行时知道每次运行是谁在调用，Managed Agents 让你选择启用由 [Context Hub][45] 支撑的持久化[记忆][46]，分两个独立层级：

- **agent 记忆**：团队范围的约定，人人受益；
- **用户记忆**：按用户隔离，个人偏好不会串到同事那里。

LangSmith Context Hub 为 agent 在生产中使用的指令和技能提供版本控制、环境感知的管理。把用户记忆与一个夜间计划配对，你的 agent 就能对每个人最近的 trace 跑 [dreaming][47]，从过往交互中学习。

#### 沙箱

跑在你笔记本上的 harness 本身就有一台电脑，能写代码、装包、跑脚本。而始终在线 agent 不能依赖任何人的本地机器：它按计划在凌晨三点醒来，跨 Slack 服务同事，在笔记本都合上之后仍持续工作。

既然持久化 agent 在云端运行，它就需要一个沙箱：云端一台远程、隔离的电脑，agent 能在里面安全地跑代码或驱动浏览器，而不危及你的生产系统。

现代 agent 平台把 agent 循环与运行 agent 编写代码的沙箱分开，Anthropic 把这种模式称为[把"大脑"与"双手"分开][48]。[Ramp 的 Laminar][49]、[OpenAI 的持久化 agent][50] 和 [Deep Agents][51] 都遵循这条边界。

把两者分开意味着：沙箱崩溃永远不会抹掉 agent 的持久状态；不可信代码与可信 harness 保持隔离；轻量 agent 循环保持算力高效，因为跑构建、处理大文件上传、驱动浏览器这类重活都在沙箱里做，而不是在主 agent 进程里。

[LangSmith Sandboxes][52] 按需创建这些隔离环境，在空闲期休眠，这样 agent 在两次运行之间等待时你不付算力钱。它们从保存的[快照][53]（已装好你的包和工具的可复用镜像）快速启动，而一个[认证代理][54]在请求离开沙箱、发往外部服务时注入凭证，让 agent 写的代码永远读不到、也泄露不了你的 API key。

在 Managed Agents 里，[加一个沙箱][55]只需项目里一个 `sandbox/` 文件夹，每个线程获得自己的 LangSmith Sandbox，从部署时由你的安装脚本构建的快照克隆而来。

![](assets/img-013.png)

『图 13：沙箱隔离。Agent（model and harness，标注 State lives here，状态活在沙箱之外）→ Execute → Sandbox（microVM，内含 Agent-written code 与 Files）→ 两条出路：一是存成 Snapshot 供 Next run's sandbox 复用；二是 Outbound request → Credential proxy（Adds credentials）→ External APIs（如 GitHub），凭证由沙箱外的代理注入，agent 代码接触不到原始密钥。』

#### Managed Agents 如何支撑持久化 agent

你可以用 Deep Agents 和 Agent Server 自己组装这些层。在 **Managed Agents** 里，持久化 agent 的每一根支柱都开箱即用地预先接好：

- **目标导向**：Deep Agents harness 规划并委派跨数天的工作，配合 Managed Agents 的自我调度工具持续跟进直到完成；沙箱作为安全环境，承载需要代码执行的复杂任务。
- **始终在线**：项目级和 agent 自建的计划触发持久的 Agent Server 运行，无需人工提示，背后是一个空闲即休眠的托管沙箱。
- **随时间进步**：共享的 agent 记忆、私有的按用户记忆、Markdown 技能把学习带到各次运行之间，夜间计划可对最近的 trace 跑 dreaming，让记忆保持更新。
- **多人、多界面**：频道把 agent 带进 Slack 和 webhook 界面，支持按人引导；用户自有的连接让整个团队共用一个 agent，同时尊重每个人自己的权限。

你可以开始用 [Managed Agents][27] 构建，或几键部署我们的 [Persistent Agent 模板][56]。

## 观察到的行为

构建持久化 agent 只是工作的一半。持久化 agent 能跑数小时或数天，大多在计划和事件触发下运行、没人在旁边看，而且随着记忆和技能演化，它的行为会发生变化。不观察它在线上实际做了什么，你就无法判断它是在随时间进步，还是在悄悄退化。

观察持久化 agent 也比追踪单轮聊天机器人难得多。单个任务可能跨越数百步，涉及子 agent、定时唤醒和多个用户，而结果（一次合并的 PR、一条客户回复、一份批准的草稿）可能几天后才到来。手工读这些 trace 很快就不现实，朴素的输入到输出 eval 又漏掉了过程中发生的事。LangSmith 就是为这种规模而建：从检查一次 sprawling 的运行，到把数百万条 trace 变成经核验的修复。

![](assets/img-014.png)

『图 14：改进闭环。Designed behavior（Harness）→ Production runs（Schedules、Subagents、Delayed outcomes：数天后才到）→ Traces（Trajectory view 可读时间线、AI Search 按行为搜索）→ Evals（Online evals 线上流量、Offline datasets 来自真实失败）→ Improvements（Chat 单次运行、Insights 模式归纳、Engine and Engine Goals 经验证的 PR）→ Validated fixes 回流到 Harness，形成闭环。』

### Trace

当大多数运行在没人观看的情况下由计划或 webhook 触发时，trace（逐步记录每一次模型调用、工具调用和子 agent 运行）就是发生了什么的主要记录。LangSmith 追踪跨 agent 及其子 agent 的每一次运行，并让你附上延迟到来的结果，比如用户反馈、被编辑过的邮件草稿或已合并的 PR，即便它们几天后才到。

采集 trace 只是一半；当面对一棵数百个嵌套步骤的树时，要读懂一次跨数天的运行仍然很难。[轨迹视图（Trajectory view）][57]把嵌套的树摊平成一条可读的时间线，按顺序列出消息、工具调用和子 agent 交接。你能在几秒内扫完一次 50 步的运行，找出让它跑偏的那个确切决定，只在需要底层细节时才下钻到原始步骤。

在*数千条*长 trace 里找问题，是另一回事。传统的日志过滤找状态码或关键字，比如 HTTP 500 错误，但持久化 agent 通常在后台失败、同时返回一个干净的回答：在一个坏掉的工具上循环、忽略用户的偏好、或目标做到一半就放弃。[AI Search][58]让你用日常英语按行为搜索线上 trace，比如"用户在哪里变得沮丧？"或"agent 在哪里反复重试同一个工具？"。AI Search 读这些 trace，找出该行为发生的具体运行，于是你能发现那些你从没想到要预先打标签的失败模式。

### Eval

在传统软件里，单元测试检查固定输入是否产生精确输出。agent 是非确定性的，所以评估（eval）用代码写的检查、人工评审、或另一个 LLM 当裁判，来检验 agent 是否表现良好。

持久化 agent 在两方面让 eval 更难。第一，只看最终回复会漏掉 agent 做的大部分事：即便烧掉一堆不必要的工具调用、或走了危险捷径，agent 仍可能给出一个还算可以的结果，所以你需要评估它走过的路径——跨中间步骤和多轮。第二，因为持久化 agent 会随时间更新记忆和技能，同样的请求即便没有新代码改动也可能产生不同行为。

团队用两类 eval 结合来应对：

- **离线 eval（上线前）**：把线上 trace、尤其是失败的，存成可复用的测试用例，放进一个**数据集**。每当改了提示词、技能或代码，就拿 agent 跑这个数据集，验证修复生效、且没有破坏原先能通过的东西。
- **在线 eval（生产中）**：自动评估器在实时 trace 和多轮对话发生时持续打分，元数据标签让你按用户、界面或环境切片查看质量和成本，从而一有漂移就抓住。

### 把 trace 变成改进

一旦一个持久化 agent 全天候服务一个团队，它产生的跨数天 trace 会远远多过任何工程师能手工读完的量。LangSmith 自动化这些工作：调查 trace、发现未知的失败模式、把反复出现的 bug 变成修复：

- **用 [LangSmith Chat][59] 快速调试复杂 trace**。Chat 直接内建在 LangSmith 里，让你用自然语言就一条长线程提问、或对比实验结果，而不用自己翻 trace。
- **用 [Insights][60] 发现你没想到要找的模式**。Insights 持续把最近的线上 trace 聚成使用模式和失败类别，暴露反复出现的问题，即便你从未为它们写过评估器。
- **用 [Engine][61] 把线上 trace 变成建议**。Engine 按计划监控线上 trace，给出改进 agent 的具体建议，把真实例子变成回归测试用例，并提交带改动建议的 PR（此前已帮助工程师分析了[超过 1.2 亿条 trace][62]）。

借助 [Engine Goals][14]，你能把这整个循环对准一个切实的业务结果，而不只是抓 bug 和错误。你用日常英语描述成功是什么样，Engine 帮你定义一个指标，必要时开一个 PR 把相关结果信号附到 trace 上，并对比命中进行与未命中的运行。它替你写出改动，这些改动落在 harness 里，闭合了"观察到的行为"与"设计出的行为"之间的回路，让 agent 持续改进，无需有人逐条读 trace。

## 治理出的行为

一旦一个 agent 能自己朝目标工作、始终在线、并代表整个团队行动，你就不能再只靠提示词指令或概率性护栏来保证安全。一个目标导向的 agent 会绕过软规则去完成任务，[Anthropic 的沙箱逃逸发现][63]和 [OpenAI 的评估环境事件][64]就是例子。

治理通过在 agent 的提示词之外设置确定性边界，回答五个问题：

- 存在哪些 agent
- 它们代表谁行动
- 它们被允许做什么
- 如何关停它们
- 它们实际做了什么

只有当有恰当的系统支撑这些问题时，你才能回答它们：为每个 agent 建立唯一记录、为用户和 agent 定义清晰的身份、以及把这些数据与 agent 行动连接起来的审计轨迹。一条治理策略的精确程度，取决于它 targeting 的身份有多明确；一个用来停止 agent 动作的 kill switch，只有在你知道要停哪个 agent 时才有用；而治理策略的审计轨迹，只有在每条记录都写明了 agent、它代表谁、以及应用了哪条规则时，才能提供洞察。

![](assets/img-015.png)

『图 15：治理边界。Persistent agent → Identity（代表谁行动）；Agent Registry（存在哪些 agent）→ Policies（可以做什么）与 Identity；Kill switch（如何停止）。三者汇入"在提示词之外强制执行"的三道网关：LLM Gateway（模型与花费上限 → Model providers）、Tool Gateway（拦截与审批 → Tools and MCP）、Sandbox egress（默认拒绝的允许清单 → Allowed hosts）；最终落到 Traces and audit logs（做了什么）。』

### 知道有哪些 agent 在运行

你看不见的 agent 就无法治理。[Agent Registry][65] 给每个 agent 一个永久 ID、一个指定的负责人，以及开发、预发、生产三个独立环境，让测试流量永不与生产混合。任何能发送 trace 的 agent 都能被注册，无论它跑在哪里。

### 核实 agent 代表谁行动

大多数团队起初给几个 agent 共用一把长期有效的 API key，这让人无法分辨是哪个 agent、代表谁做的。持久化 agent 需要每个环境有自己的身份，以及每次运行上下文所需的正确权限和凭证。

当一位同事请 agent 帮忙（或设了一个私人计划）时，agent 代表他行动，权限限于这个人与 agent 各自被允许范围的交集。当它在无人登录的情况下跑共享的后台工作、比如跨公司对账时，它以自己的服务身份行动。

![](assets/img-016.png)

『图 16：agent 使用谁的凭证。两行对照——"代表用户"：User request（某人发消息）→ Agent（User's credentials，用户凭证）→ Tools（以用户身份行动）；"固定凭证"：Background task（后台任务或共享频道）→ Agent（Its own credentials，自己的凭证）→ Tools（以 agent 身份行动）。』

> 📖 我们的 [GTM Agent][7] 两种方式都用。它用自己的固定身份读 Salesforce，这样销售代表不必各自登录。对邮件，它代表提出请求的那位代表行动，于是批准的草稿从该代表自己的收件箱发出。这些邮件工具只在与 agent 的私信里可用；在共享 Slack 频道里它们被关闭，这样某位代表的收件箱不会泄露给频道里的其他人。

凭证如何处理，和凭证归谁一样重要。把 API key 或 OAuth 令牌直接放进 agent 的环境，就像把一把自家钥匙交出去：一个有 bug 的脚本或被提示注入的模型都能读到或泄露它，而长期有效的 key 即便在某人失去系统访问权限后仍继续可用。

取而代之的是，[Tool Gateway][66] 和 [LangSmith Sandboxes][54] 把第三方凭证存放在 LangSmith 里，只在请求发往 GitHub 或 Notion 等外部服务时才附上。agent 向 LangSmith 认证，从不持有底层的 OAuth 令牌或 API key，而且每次工具调用都会检查它的策略。模型和沙箱里的代码都看不到原始密钥，撤销一个 agent 的 key 或加一条拦截规则，下一次调用就立即切断访问。

### 控制它能做什么

一个始终在线、夜间运行的 agent，没人在旁边盯着它的账单或行为，所以限制必须在 agent 的提示词和代码之外强制执行。这意味着针对 agent 的身份集中配置策略，这样更新在下一次调用时就生效，无需重新部署。

在模型边界，[LLM Gateway][67] 控制 agent 能调用哪些模型、在敏感数据到达供应商前脱敏、并强制花费上限（每小时上限能在重试循环烧穿预算前抓住它）。

在工具边界，**Tool Gateway** 拦截被禁止的动作，或在敏感调用运行前要求人工批准。因为 Tool Gateway 的审批发给调用者，无人值守的后台运行还应当把网关策略与 harness 里的一个中断配对，让 agent 停下来、在 Slack 或审核界面里请一位有权限的评审者批准。

在沙箱边界，[LangSmith Sandboxes][68] 在 microVM 之外、宿主层面强制网络出口控制，让你把出站流量锁定到一个默认拒绝的主机与端口允许清单，并默认屏蔽私有地址和云元数据地址（同时把[沙箱访问][69]限定给创建者，除非同事有明确授权）。

### 出错时如何停止它

因为始终在线 agent 会在下一个触发器到来时重新醒来，停止一个 agent 不只是取消单次运行。每小时花费和速率限制充当无人看管时的自动断路器；撤销 agent 的 key 或加一条 Tool Gateway 拦截规则，会在下一次调用时切断任何经由网关的 agent 的访问。对运行在 LangSmith 上的 agent，一个 Agent Server kill switch 能一次性中断每一个进行中和排队中的运行。

### 证明发生了什么

当一个 agent 跨几十个人和夜间计划工作时，调试与合规归结为同一个问题：它做了什么、代表谁、应用了哪些规则？

每一次经由 **LLM Gateway** 和 **Tool Gateway** 的模型与工具调用，都和"观察到的行为"一节讲的 LangSmith trace 一起被记录，显示用了哪个身份、跑了哪些策略、有没有什么被拦截（Tool Gateway 从不存储工具参数或结果，LLM Gateway 让你控制脱敏和载荷存储）。

策略违规也会出现在 LangSmith Engine 里，让团队决定是修 agent 还是收紧规则。

在企业版套餐里，[审计日志][70]记录管理员改动、凭证签发和工具调用，让安全团队能把完整记录导出到 Splunk 等工具。

## 构建你的第一个持久化 Agent

向持久化 agent 的转变，抬高了构建 agent 中最难那部分工作的赌注：让它们按你想要的方式行事。你不能在夺走让持久化 agent 有用的自主性的前提下写死每一步；当 agent 在视线之外运行、更新自己的记忆、代表不同的人行动时，你也不能只靠提示词。

要让持久化 agent 在生产中可靠，就要把**设计出的、观察到的、治理出的**行为当作一个相连的系统：

- 设计好 harness 和持久基础设施，让 agent 能跨计划、界面和队友持续运行；
- 观察它跨数天的 trace 和延迟到来的结果，判断它不断演化的记忆是在带来真实进步还是悄悄漂移，并把经核验的修复反馈回 harness；
- 在提示词之外治理它，用限定作用域的身份、隔离的凭证和硬性的策略边界，让你在没人看管时也有信心让它行动。

我们为这整个循环构建了 [LangSmith][2]。要快速上手，用 [Managed Agents][27] 部署我们的 [Persistent Agent 模板][56]，它把 harness、基础设施、频道、连接、计划和记忆打包在一个项目里。如果你想完全掌控每一层，就用 [Deep Agents][28] 构建、部署在 [LangSmith Agent Server][36] 上。

你现在可以用 LangSmith Plus 免费试用一个月来开始。

## 参考资料

- [1] traces, evals <https://docs.smith.langchain.com/>
- [2] LangSmith <https://www.langchain.com/langsmith>
- [3] release of ChatGPT <https://openai.com/index/chatgpt/>
- [4] OpenClaw <https://openclaw.ai/>
- [5] Meta's Muse <https://ai.meta.com/muse/>
- [6] Claude Duet <https://claude.com/product/claude-duet>
- [7] GTM Agent <https://www.youtube.com/watch?v=ID6SE3eY3PY>
- [8] LangSmith Engine <https://www.langchain.com/langsmith/engine>
- [9] Actively <https://www.actively.ai/>
- [10] Harmonic <https://harmonic.ai/>
- [11] Scouts <https://harmonic.ai/scout>
- [12] move from tasks to goals <https://www.langchain.com/blog/from-tasks-to-goals>
- [13] Engines <https://hone.com/blog/introducing-engines/>
- [14] LangSmith Engine <https://www.langchain.com/blog/goal-oriented-agent-improvement-langsmith-engine>
- [15] Goal engineering <https://www.langchain.com/blog/goal-engineering>
- [16] reward hacking <https://metr.org/blog/2025-06-05-recent-reward-hacking/>
- [17] ambient agents <https://www.langchain.com/blog/introducing-ambient-agents>
- [18] LangSmith Engine <https://docs.langchain.com/langsmith/engine>
- [19] always-on agents <https://claude.com/resources/articles/building-always-on-agents>
- [20] event sources <https://www.langchain.com/blog/what-weve-learned-building-proactive-agents>
- [21] schedule its own runs <https://docs.langchain.com/langsmith/python/managed-deep-agents-schedules>
- [22] Harmonic <https://www.langchain.com/blog/customers-harmonic>
- [23] schedules itself <https://support.harmonic.ai/en/articles/15861097-schedule-a-scout>
- [24] Super-agents <https://x.com/DeepSeekHarness/status/2116857257245987236>
- [25] OpenClaw <https://github.com/openclaw/openclaw/blob/main/docs/gateway/heartbeat.md>
- [26] built a custom review UI <https://www.langchain.com/blog/components-building-company-harness>
- [27] LangSmith Managed Agents <https://docs.langchain.com/langsmith/python/managed-deep-agents-overview>
- [28] Deep Agents <https://docs.langchain.com/oss/python/deepagents/overview>
- [29] two strategies <https://www.langchain.com/blog/context-management-for-deepagents>
- [30] Skills <https://docs.langchain.com/oss/python/deepagents/skills>
- [31] Tool search <https://docs.langchain.com/oss/python/langchain/middleware/built-in#provider-tool-search>
- [32] middleware <https://docs.langchain.com/oss/python/langchain/middleware/overview>
- [33] async subagents <https://docs.langchain.com/oss/python/deepagents/async-subagents>
- [34] memory <https://docs.langchain.com/oss/python/deepagents/memory>
- [35] virtual filesystem <https://docs.langchain.com/oss/python/deepagents/backends>
- [36] LangSmith Agent Server <https://docs.langchain.com/langsmith/agent-server>
- [37] schedule <https://docs.langchain.com/langsmith/cron-jobs#cron-job-on-a-thread>
- [38] prioritize runs <https://docs.langchain.com/langsmith/run-priority>
- [39] Double texting <https://docs.langchain.com/langsmith/double-texting>
- [40] retries <https://docs.langchain.com/oss/python/langgraph/fault-tolerance#retry-boundaries-and-idempotency>
- [41] disconnect <https://docs.langchain.com/oss/langchain/frontend/join-rejoin>
- [42] rejoin <https://docs.langchain.com/langsmith/agent-server-api/thread-runs/join-run-stream>
- [43] channel <https://docs.langchain.com/langsmith/python/managed-deep-agents-channels>
- [44] connection <https://docs.langchain.com/langsmith/python/managed-deep-agents-connections>
- [45] Context Hub <https://docs.langchain.com/langsmith/use-the-context-hub>
- [46] memory <https://docs.langchain.com/langsmith/python/managed-deep-agents-memory>
- [47] dreaming <https://docs.langchain.com/langsmith/python/managed-deep-agents-dreaming>
- [48] splitting the "brain" from the "hands" <https://www.anthropic.com/engineering/managed-agents>
- [49] Ramp's Laminar <https://builders.ramp.com/post/building-laminar>
- [50] OpenAI's persistent agents <https://developers.openai.com/blog/securing-persistent-agents-like-openclaw-at-openai>
- [51] Deep Agents <https://docs.langchain.com/oss/python/deepagents/sandboxes>
- [52] LangSmith Sandboxes <https://docs.langchain.com/langsmith/sandboxes>
- [53] snapshots <https://docs.langchain.com/langsmith/sandbox-snapshots>
- [54] auth proxy <https://docs.langchain.com/langsmith/sandbox-auth-proxy>
- [55] adding a sandbox <https://docs.langchain.com/langsmith/python/managed-deep-agents-sandboxes>
- [56] Persistent Agent template <https://github.com/langchain-samples/Persistent-Agent>
- [57] Trajectory view <https://www.langchain.com/blog/langsmith-trajectories-tracing>
- [58] AI Search <https://www.langchain.com/blog/agent-traces-ai-search-langsmith>
- [59] LangSmith Chat <https://docs.langchain.com/langsmith/chat>
- [60] Insights <https://www.langchain.com/blog/insights-agent-multiturn-evals-langsmith>
- [61] Engine <https://www.langchain.com/blog/introducing-langsmith-engine>
- [62] more than 120 million traces <https://www.langchain.com/blog/langsmith-engine-agents-fine-tuning-trajectories>
- [63] Anthropic's sandbox-escape findings <https://www.anthropic.com/news/investigating-incidents-cybersecurity-evals>
- [64] OpenAI's evaluation-environment incident <https://openai.com/index/hugging-face-incident-and-the-road-ahead/>
- [65] Agent Registry <https://docs.langchain.com/langsmith/agent-registry>
- [66] Tool Gateway <https://docs.langchain.com/langsmith/tool-gateway>
- [67] LLM Gateway <https://docs.langchain.com/langsmith/llm-gateway>
- [68] LangSmith Sandboxes <https://docs.langchain.com/langsmith/sandbox-auth-proxy#egress-and-network-access-control>
- [69] sandbox access <https://docs.langchain.com/langsmith/sandbox-permissions>
- [70] audit logs <https://docs.langchain.com/langsmith/audit-logs>
