# 现在就启动的七个安全项目

本系列上一篇讲的是防御者可以立即采取的六个步骤，[1] 多数几天到几周内就能完成。这一篇分享需要更多投入的工作：它们要时间和预算，也需要安全团队之外的支持。

这些项目没有一个是新想法。变的是出事时防御者有多少时间。9 月的威胁情报报告描述过一次入侵：从一个被盗的开发者令牌，到完全控制云环境，大约三小时。[2]

多数安全团队已经在忙于修补漏洞，一份跨季度的项目清单可能让人望而生畏。但按我们的经验，AI 现在能承担过去让这类项目停滞的大部分工作，下文会指出在哪些环节。每个项目都有一个现在就能做的第一步。项目落地后，日常工作也会更轻松。

七个项目相互关联：最后一项（后量子密码迁移）要用到的资产清单、自动证书与密钥轮换、快速上线通道，正是前面几个项目建出来的。

## 1. 建立 agent 能用的可观测性

*第一步：列出事故发生第一小时需要回答的 10 个问题，并测出每个问题今天要花多长时间。*

上一篇我们建议：集中收集日志；保留远超 90 天；给 agent（能自主执行任务的 AI 程序）只读访问。更长期的工作，是让这些数据完整、可访问——也就是建立可观测性（日志、指标、追踪等能看清系统内部状态的资料）。

Mandiant 报告，攻击者有意针对 VPN、路由器这类边缘和核心网络设备。这些设备通常没有 EDR（端点检测与响应，装在终端上记录攻击迹象的软件）遥测。[3] 把这些设备的日志，连同虚拟机管理程序、SaaS（软件即服务，即云端软件）应用、构建系统，以及你们自己的 AI agent，接入同一条管道。

让数据易于理解和分析。做法：归一化到 OCSF（一种统一的安全事件日志格式）[4] 这样的通用 schema；同步时钟，事件按 UTC（协调世界时，全球统一时间标准）记录；对用户、主机、工作负载使用一致的标识符；记录每个字段的含义。

为什么要这么做：agent 和新分析师一样，可能从未记录的字段得出错误结论。

日志说明发生了什么，但不说明是否重要。所以还要给 agent 读取分析师脑子里的上下文：源代码、资产清单、服务归属、网络拓扑、变更记录、既往事故报告。但这种组合访问对攻击者也有价值。因此给每个 agent 独立身份，把它限制在所需来源内，并把它在日志里读到的内容当作不可信输入。

在 Anthropic，人类分析师可以用自然语言查询所有安全关键日志；每次调查都能审计 Claude 究竟查看了什么。[5]

日志本身也可能被攻陷或篡改。所以保护可观测性基础设施，至少要像保护最关键系统那样用力；还要为它失陷或不可信时准备后备方案。

## 2. 维护一份常新的资产地图

*第一步：从上周告警里挑 10 台主机、服务或云账户，在资产清单里逐个查找，数出有多少条已登记、有当前负责人、描述了资产功能、显示了连接关系。*

很多资产清单不完整、过时，或 agent 不易访问。攻击发生时，响应者得先弄清被攻陷系统是什么、能触达什么，才能行动；已经有答案的响应者快得多。

要有这些答案，就得建一份完整、当前的资产地图（记录你有哪些系统、谁负责、彼此如何连接的清单）。纳入攻击者可能针对、用来进入、或用来横向移动（进入后向其他系统扩散）的一切。范围要包括网络和运营技术（OT）设备，以及服务器和工作站。

每一项记录五件事：

- 它是什么；
- 谁拥有；
- 做什么；
- 持有什么数据；
- 如何与其他一切连接。

OT 可从 CISA 及伙伴的资产清单指南入手。[6]

让 agent 维护地图，才能保持常新——环境变化时地图仍准确。它们能核对云账户、身份提供者、EDR、网络扫描和代码仓库的数据，并用调查中学到的东西更新地图。

不必构建或购买复杂系统。agent 可以创建地图，存放在你已有的基础设施上，如云对象存储、git 仓库或数据库。如果你已有清单系统，要确认它覆盖每种资产类型、足够详细、且 agent 可访问。在核心基础设施之外保留带版本的备份副本。

还要保护地图、限制谁和什么能读取它——它会显示攻击者的下一步目标。

## 3. 为韧性和灵活性设计基础设施

*第一步：选一个关键服务，弄清从零重建要多久，不使用生产身份提供者或入侵者可能持有的任何凭据。*

有些攻击会得手。所以目标有两个：限制入侵者能走多远；以及你恢复有多快——这就是韧性（被攻陷后快速恢复的能力）。

攻击者明白这一点。Mandiant 发现勒索软件团伙主动针对备份基础设施、身份服务和虚拟化管理平面。[7] 应对办法：

- 不可变备份（无法被篡改的备份）放在独立管理域；
- 备份凭据不依赖生产目录；
- 按计划测试完整恢复。

限制爆炸半径（一次入侵能波及的范围）：把服务间的每个请求都当作来自互联网来认证和授权。[8] 按工作负载身份隔离服务，网络分段作为后盾，默认拒绝出站，让被攻陷主机无处发送数据。部署的 agent 也按同样标准对待：独立身份、窄权限、沙箱（隔离的运行环境）。

灵活性和加固同样重要：

- 基础设施以代码定义、从已知良好的镜像构建：留取调查证据后，就能替换可疑主机，而不是清洗它。
- 凭据短生命周期、自动轮换：需要时就能快速轮换。
- 签名密钥、CA 根（证书颁发机构的根证书）、第三方持有的秘密：单独规划。
- 紧急开关：平时就构建并测试好——切断供应商访问、禁用某功能、让服务以降级模式运行。

无法重建的遗留系统：隔离、严密监控、定下替换日期。过去难以证明值得的迁移，现在值得重新考虑。[9] 因为模型在读旧代码、写文档、补缺失测试、确保迁移通过测试方面越来越高效。

## 4. 缩短漏洞和补丁周期

*第一步：取最近 20 个严重漏洞，标出从披露到生产环境验证修复的时间花在哪，把实际工时与等待负责人、审批、测试环境或维护窗口的天数分开。*

Verizon 最新的数据泄露调查报告显示：2025 年环境中发现的 CISA 已知漏洞（官方确认已被利用的漏洞清单），只有 26% 被完全修复，低于前一年的 38%；完全解决的中位时间从 32 天升到 43 天。[10] 我们在 Project Glasswing 中观察到同样的压力：进度受限于漏洞能多快被验证、披露和修补。[11]

![漏洞发现到修复的漏斗](assets/img-001.png)

图 1：漏洞从发现到修复的漏斗，统计截至 2026 年 12 月 5 日。

图中以一条主线串起四个阶段：

- **DISCOVERED（发现）**：60,727 个候选漏洞；其中 6,265 个由外部安全公司复核、5,894 个确认为有效（占 6,265 的 94.1%）、1,964 个已上报维护者。另有一条并行分支：3,315 个由 Anthropic 直接上报维护者的漏洞（可能含误报）。
- **REPORTED（上报）**：两条分支汇入，总计 5,279 个；其后 3,352 个获维护者确认。
- **REMEDIATED（修复）**：1,424 个在上游打补丁。
- **公告**：最终 910 条公告分配了 CVE（公开漏洞编号）和 GHSA（GitHub 漏洞编号）。

图片来源见 [12]。

我们的建议：面向互联网的严重缺陷，在补丁发布 24 小时内修补；其他被利用或可达的漏洞，几天内修补。补丁不是唯一途径：配置或安全姿态变更有时就能单独缓解漏洞。[1]

很少组织能靠要求人们加快速度做到。流程必须改变：

- 给每个资产和仓库指定负责人，让发现自动路由。
- 按环境中的可利用性和可达性排序，用 EPSS（利用概率预测）[13] 和 SSVC（按利益相关方分级的漏洞分类）[14] 等输入，而不是只看 CVSS（通用漏洞评分系统）分数。[15]
- 约定预先批准的变更类别，如 OS 更新、依赖安全修复、基础镜像重建，让它们不经变更委员会等慢流程。
- 常规依赖更新：锁定版本，等待合理时间再采用新版本，避免自动发布被攻陷的包；升级前用 SCA（软件成分分析）工具扫描依赖的已知风险。
- 投资自动化测试、金丝雀部署（先向小范围发布）和快速回滚。团队不愿打补丁是因为怕停机，办法是让坏补丁容易被发现和撤销。前面的韧性工作在这里至关重要：能快速回滚或重建，就能放心让 agent 提交更多补丁。
- 在运行系统上验证修复。关闭工单不等于漏洞消失。

AI 在每个阶段都能帮忙：去重和验证发现、补缺失测试、提出修复建议。从低风险系统开始，衡量修复保持有效的频率，随证据支持扩大范围。

![防御者循环：一次性搭建加重复循环](assets/img-002.png)

图 2：防御者循环——一次性投入换来可重复的发现与修补循环。

图中把工作分成两段：

- **Setup: invest once（一次性投入）**：1 Threat model（决定什么算数）、2 Sandbox（搭建隔离、可运行的目标）。
- **Cycle: repeat until clean（重复直到干净）**：3 Discovery（列出候选）、4 Verification（确认什么可被利用）、5 Triage（排序该修什么）、6 Patching（修复并闭环）。最后一条箭头从 Patching 回到 Discovery，标注定期重新扫描、或每次新功能/提交时重扫。

下方虚线「Setup feeds every step」说明：威胁模型界定扫描范围并校准严重度，沙箱是每次概念验证的触发地。图片来源见 [16]。

也有没有补丁的时候。VulnCheck 发现：2025 年首次已知被利用的漏洞中，近 29% 在 CVE（公开漏洞编号）发布当天或之前就已被攻击。[17] 提前决定哪些缓解措施能在几小时内实施——禁用功能、限制访问或让系统下线。问供应商多快能发布修复，并把答案写进合同。

## 5. 每次变更都要求 AI 安全审查和威胁建模

*第一步：取自己代码里最近 10 个漏洞，用 agent 的审查去跑引入它们的 pull request。它抓到的数量说明强制审查本可以预防多少。*

4 月我们建议把 AI 代码审查加入 CI（持续集成，代码合并前自动检查）并阻断高置信度安全发现的合并。[8] 让 agent 的安全审查成为每个 pull request（合并请求）的必需项，包括其他 agent 写的，并涵盖基础设施即代码和流水线配置。先在几个仓库以咨询模式运行并调优，直到开发者信任其发现，再设为必需检查，并留下有记录的例外路径。

每个仓库维护一份威胁模型（系统地找出可能被攻击的入口和信任边界），并在影响它的变更所在的同一个 pull request 中更新。很多团队只在设计时做一次威胁建模，文档随代码变化而失效。若还没有，Claude Security 插件（beta）能读代码并起草一份供你审阅。[18]

agent 可以把每个变更与模型对比，标出模型未覆盖的新入口、数据流、依赖或信任边界，并起草更新供作者批准。一份当前的威胁模型也让审查 agent 有上下文判断哪些发现重要。

## 6. 为更快、重叠的事故做准备

*第一步：列出事故响应计划中需要人行动的步骤。逐个问：能否提前决定、委托给值班者、或由 agent 准备好让人只需批准或拒绝。*

许多计划假设一次只有一起事故、有一两天准备时间。但真实案例快得多：

- Palo Alto Networks Unit 42 调查的最快四分之一案例中，攻击者从初始访问到数据外泄用了 72 分钟。[19]
- CrowdStrike 发现 2025 年犯罪入侵者从首个被攻陷系统转移到另一个平均 29 分钟，最快 27 秒。[20]

一条低危告警可能在有人打开工单前就变成严重事故。

决定并记录三类动作：哪些遏制动作可自动运行；哪些值班响应者可单独采取；哪些需要升级。撤销会话或隔离笔记本容易逆转，适合自动化。关停营收系统是业务决策，应由业务在事故前做出并记录阈值。

提前做好准备，让高管容易拍板，而不是还要再讨论。agent 适合收集证据、构建时间线、起草更新。重大遏制决定、披露和对客户说什么，仍应由人负责。

为响应工具失效做准备：带外通信（不依赖被攻击网络的联系方式）、break-glass 账户（平时封存、紧急时启用的高权限账户）、运行手册和联系人列表的离线副本。与事故响应公司和外部律师签订保留协议，知道通知时限。如果 AI 参与响应，确认它已被批准用于事故数据，并立即申请 Anthropic Cyber Verification Program 的 Defense Access。[21]

和关键人员做一次演练。早前指南建议同一周做五起事故的桌面推演，[8] 我们仍认为这是对的练习。让法务、沟通和高管参与，他们要做艰难决定；再加一个关键供应商或身份提供者被攻陷的场景。可从 CISA 桌面推演包 [22] 和 NIST SP 800-61 Rev. 3 [23] 入手。

## 7. 加快向后量子密码迁移

*第一步：指定后量子密码（PQC，能抵抗量子计算机攻击的加密算法）迁移负责人，开始清点，覆盖密钥交换和签名。*

本月早些时候，美国政府敦促组织尽快迁移到 NIST 后量子标准，我们与其他业界一道强烈支持该指导。[24] 与 OpenAI 的联合声明 [25] 有更多背景，包括我们把自身迁移提前到 2027 年上半年、关键系统更早完成的计划。

NSA 的指南 [26] 面向国家安全系统，但对任何安全团队都是好的起点。先清点应用、基础设施和供应商中密码学的使用位置，然后评估风险、排优先级、做变更。agent 能承担大量搜索工作：扫描代码和配置中的密码库、算法和证书，并随系统变化保持清单最新。

NIST 关于密码敏捷性（能替换算法而无需大改的能力）的论文 [27] 讲了如何转向能替换算法而无需大改的系统，这是个好主意。很多密码学在你购买的产品里，也要向供应商索要时间表。

## 现在就启动

所有这些项目都要时间，所以现在就开始。每个都要指定负责人、预算科目和跟踪指标：

1. **可观测性**：回答 10 个事故问题要多久。
2. **资产地图**：有已验证负责人和近期更新的资产占比。
3. **韧性**：从零重建关键服务要多久。
4. **补丁**：从披露到生产验证修复的中位时间。
5. **安全审查**：有强制 agent 审查和当前威胁模型的仓库占比。
6. **事故响应**：最近一次真实事故或演练中从首次告警到遏制的时间。
7. **PQC**：被密码学清单覆盖的系统占比。

衡量今天的起点，即使数字难看，并把结果分享给领导层和董事会。你自己的基线通常是预算申请最有用的证据。

## 参考资料

- [1] first post <https://claude.com/resources/articles/giving-defenders-the-advantage-in-the-ai-transition>
- [2] threat intelligence report <https://www.anthropic.com/threat-intelligence-report-september-2026>
- [3] deliberately target <https://cloud.google.com/blog/topics/threat-intelligence/m-trends-2026>
- [4] OCSF <https://ocsf.io/>
- [5] all security-critical logs <https://claude.com/resources/articles/how-anthropic-uses-claude-cybersecurity>
- [6] asset inventory guidance <https://www.ic3.gov/CSA/2025/250813.pdf>
- [7] actively targeting <https://services.google.com/fh/files/misc/m-trends-2026-executive-edition-en.pdf>
- [8] recommend <https://claude.com/blog/preparing-your-security-program-for-ai-accelerated-offense>
- [9] worth considering again <https://claude.com/resources/articles/how-to-prepare-for-ai-driven-code-modernization-projects>
- [10] Data Breach Investigations Report <https://www.verizon.com/business/resources/T343/reports/2026-dbir-data-breach-investigations-report.pdf>
- [11] Project Glasswing <https://www.anthropic.com/research/glasswing-initial-update>
- [12] Source <https://red.anthropic.com/2026/cvd/>
- [13] EPSS <https://www.first.org/epss/>
- [14] SSVC <https://www.cisa.gov/resources-tools/resources/stakeholder-specific-vulnerability-categorization-ssvc>
- [15] CVSS <https://www.first.org/cvss/>
- [16] Source <https://claude.com/resources/articles/using-llms-to-secure-source-code>
- [17] nearly 29% <https://www.vulncheck.com/blog/state-of-exploitation-2026>
- [18] Claude Security plugin <https://claude.com/marketplace/plugins/claude-security>
- [19] fastest quarter of cases <https://www.paloaltonetworks.com/resources/research/unit-42-incident-response-report>
- [20] 29 minutes on average <https://www.crowdstrike.com/en-us/press-releases/2026-crowdstrike-global-threat-report/>
- [21] Defense Access <https://www.anthropic.com/news/cyber-verification-program>
- [22] CISA's tabletop packages <https://www.cisa.gov/resources-tools/services/cisa-tabletop-exercise-packages>
- [23] NIST SP 800-61 Rev. 3 <https://csrc.nist.gov/pubs/sp/800/61/r3/final>
- [24] strongly supporting <https://www.anthropic.com/news/joint-statement-post-quantum-cryptography>
- [25] joint statement with OpenAI <https://www.anthropic.com/news/joint-statement-cryptography>
- [26] NSA's guidance <https://www.nsa.gov/Press-Room/Press-Releases-Statements/Press-Release-View/Article/4662430/nsa-advises-immediate-transition-to-post-quantum-cryptography-to-protect-nation/>
- [27] crypto agility <https://csrc.nist.gov/pubs/cswp/39/upd1/considerations-for-achieving-crypto-agility/final>
