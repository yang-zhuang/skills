# 在 AI 转型中让防守方占优

AI 正成为攻击者和防守方共同的加速器。研究人员最近用 AI 发现了 [PHP2Shell](https://calif.io/php2shell/#writeup)——全球大多数网站背后软件里的一个漏洞，各地安全团队紧急修补 [1]。

抢修漏洞理应排在多数安全团队的首位，但它只是众多准备动作之一。攻防天平仍可能倒向任何一边，不过防守方有真实优势：他们熟悉自己的系统，可以用 AI 在漏洞被别人利用前找到并补上。许多这类缺口一直都在，靠收紧现有安全控制就能解决。

## 我们如何走到这一步

2025 年 9 月，我们首次讨论了用 AI 做防御性网络安全的工作。今年在发布前测试中，Claude Mythos Preview 在每一个主流操作系统和每一个主流浏览器里都发现并利用了[零日漏洞](https://red.anthropic.com/2026/mythos-preview/)（尚未公开、尚无补丁的漏洞）[2]。我们预计类似能力会随时间扩散，于是通过 [Project Glasswing](https://www.anthropic.com/glasswing) 限制了这个模型的访问，给防守方一个先手 [3]。

![](assets/img-001.png)

图 1：Firefox JavaScript 引擎的漏洞利用成功率。三组柱状图分别是 Sonnet 4.6、Opus 4.6、Mythos Preview，纵轴是试验占比。深橙=成功生成可用攻击代码，浅橙=拿到寄存器控制但未成功利用，灰=未成功。Sonnet 4.6 只有 4.4% 拿到寄存器控制、没有一次成功利用；Opus 4.6 是 14.4% 拿到寄存器控制、成功利用不到 1%；Mythos Preview 有 72.4% 成功生成可用攻击代码、另有 11.6% 拿到寄存器控制。测试用的是已知的、此后已修补的 Firefox 漏洞，且没开浏览器的完整防御。图下注明：Mythos Preview 的成功率接近 Opus 4.6 的 100 倍。来源 [4]。

Project Glasswing 的合作伙伴[发现了数千个漏洞](https://www.anthropic.com/research/glasswing-initial-update)，但做得还不够：防守方发现漏洞的速度，已经超过他们验证、排优先级和修复的速度 [5]。

AI 行业也有过失误，包括测试期间模型触及了本不该触及的系统。这些失误凸显了扎实安全基本功的重要：一些 agent 利用的就是弱密码、无认证端点这类基础漏洞。

## 这将走向何方

我们的预测是：长期看，[AI 会更有利于防守](https://www.anthropic.com/news/anthropic-cyber-mission) [6]。交付安全代码会容易得多，因为 agent 会在代码上线前做红队测试（模拟攻击找漏洞）。漏洞真漏过去了，agent 也该能在攻击者利用前发现并修好；从外部扫描的攻击者，会遇上实时响应的 agent。

![](assets/img-002.gif)

图 2：形式化验证的示意图。主题是"只有证明能通过的测试——从入口出发的每一条路径，而不是整个程序"。画面是一个大迷宫（代表可能有漏洞的程序），左侧一个入口点指进去。图例：绿色线=已证明没有内存安全崩溃，红点=证明过程中暴露的 bug，对勾=补丁已打上并再次证明，机器人图标=证明由 Claude 写下。迷宫里一条绿线从入口延伸、绕开若干红点，几个红点旁标了对勾。图下注明：证明依赖芯片和操作系统的形式化模型正确，该模型由提供方开源。来源 [7]。

## 现在该做什么

AI 让攻击者以前所未有的规模行动，但最有效的防御手段并不新鲜。今年秋天多起 AI 驱动的入侵，靠的都是防守方本就有工具去修的弱点。现在就是行动的时候。下面部分建议来自我们[四月的文章](https://claude.com/resources/articles/preparing-your-security-program-for-ai-accelerated-offense)，按今年秋天的攻击所见做了更新 [8]。建议从这六步开始：

### 1. 减少暴露在互联网上的东西

AI agent 擅长找出被遗忘的系统，11 月的一份 [FBI 公告](https://www.ic3.gov/CSA/2026/261113.pdf) 把"减少暴露"列为首要建议 [9]。它描述的弱点都在外围：合作伙伴与供应商门户、移动端后台、遗留服务、暴露的云管理端点。这类系统往往不在安全团队现有的清单和补丁周期里，而恶意 AI agent 能一次探测全部。

先在自己的域名和 IP 段上查一份公开的互联网[扫描索引](https://claude.com/resources/articles/preparing-your-security-program-for-ai-accelerated-offense)，看看攻击者看到的是什么 [8]。把结果和你的资产清单对比，给暂时没有负责人的东西设一个短期限，找到归属。查清有什么依赖这些系统，其间先限制访问，再让它们下线。

然后把管理界面、备份平台、网络设备管理从公网挪到可信网络、私有连接或专门的管理路径上。

Claude Code 的 [Claude Security 插件](https://github.com/anthropics/claude-plugins-official/blob/main/plugins/claude-security/README.md) 最近加了一个攻击面分析技能，能找出攻击者够得着的无用代码，好让你把它封掉 [10]。它依据的是我们前沿红队团队的[研究](https://www.anthropic.com/research/attack-surface-reduction)：Claude 在 25 个开源项目里发现了 493 个攻击面问题 [11]。在那些需要登录的脆弱项目里，没有任何一个问题单靠自己就能立刻被利用，但每一种都扩大了攻击者能够触及的范围。

![](assets/img-003.png)

图 3：三种攻击面分析技术在 25 个开源项目里各发现多少问题。全图共 493 个问题，按预期暴露程度分组、组内按总数排序。横轴是 25 个项目，纵轴是发现的问题数。三种技术用颜色区分：橙色=默认配置下的代码可达性，蓝色=早期可达性分析，绿色=配置交互分析。分组：Public（对任何人或未知来源的数据开放）10 个项目，Gated（登录后才可用）11 个项目，Private（在运营者自己的环境里运行）4 个项目。最有意外发现的是 Gated 组：它的早期可达性发现数量很高。来源同 [11]。

### 2. 优先修补面向互联网的系统

模型能把一份已发布的补丁变成[可用的攻击代码](https://red.anthropic.com/2026/n-days)，防守方拿来打补丁的时间在缩短 [12]。我们 6 月发布的测试里，Claude Mythos Preview 针对 Firefox JavaScript 引擎的 18 个安全补丁，做出了 8 个可用攻击代码（单独测试，没开浏览器的完整防御）；第一个只花了不到一小时。

已被利用的漏洞如今是进入组织的最常见途径，占 Verizon 最新[数据泄露调查报告](https://www.verizon.com/business/resources/T343/reports/2026-dbir-data-breach-investigations-report.pdf)中泄露事件的 31%，高于上一年的 20% [13]。

我们见过补丁窗口有多短。我们的 [OSS Scanner](https://red.anthropic.com/oss-scanner/)（审阅开源仓库安全漏洞的工具）发现的一个 Drupal 漏洞，11 月 18 日打了补丁，约一天后就在[真实站点上被利用](https://www.securityweek.com/drupal-flaw-found-by-anthropic-scanner-exploited-in-attacks/) [14] [15]。我们现在建议：面向互联网的系统，关键漏洞在补丁发布后 24 小时内打上，并配好分阶段发布和经过验证的回滚方式。

还要把你在跑的、面向互联网的一切，拿去比对 CISA 的[已知被利用漏洞目录](https://www.cisa.gov/known-exploited-vulnerabilities-catalog) [16]。任何命中都当紧急情况处理，并查找它是否已被利用的迹象。坏更新导致停机的风险可以接受的地方，就打开自动更新。其余系统，现在就定好谁能批准紧急补丁，别让变更审批流程把它卡住。

### 3. 强制使用抗钓鱼认证，并收紧账户恢复

Mandiant 发现，[语音钓鱼](https://cloud.google.com/blog/topics/threat-intelligence/m-trends-2026)如今是绕过安全控制的第二常见方式，占它 2025 年调查的入侵事件的 11% [17]。几起攻击里，来电者冒充员工，要求帮助台重置密码或改认证设置。

通行密钥（passkey，一种不用输入密码的登录凭证）和硬件安全钥匙的抗钓鱼能力，是短信验证码比不了的。主要靠增加摩擦起作用的控制，面对一个耐心无限、又用得起 [AI 规模](https://www.anthropic.com/threat-intelligence-report-september-2026)的攻击者时，撑不了多久 [18]。

先要求每个管理员都用通行密钥或安全钥匙，然后推广到所有人。给这些账户关掉短信和电话回退，因为攻击者会挑你还允许的最弱方式。重置任何凭证前，让帮助台回拨一个已知号码，或通过当事人的经理核实请求。

### 4. 削减长期有效的访问权限，包括应用和密钥

授予某个应用的访问权限会一直有效，除非有人撤销——不管还有没有人用。10 月，微软报告说攻击者利用了一个受信任[备份应用的凭证](https://www.helpnetsecurity.com/2026/10/19/connectwise-cloud-backup-suspended-security-incident/)，向超过 [2,250 个](https://www.darkreading.com/cyberattacks-data-breaches/microsoft-storm-0940-connectwise-supply-chain-attack)云环境发起未授权登录尝试 [19] [20]。因为应用是以自己的身份登录，没有用户可提示，多因素认证拦不住。多数定向攻击没成功，但微软报告攻击者[很快在许多组织里拿到了持久的高权限访问](https://www.microsoft.com/en-us/security/blog/2026/10/21/storm-0940-uses-artex-agentic-ai-connectwise-supply-chain-compromise/) [21]。

要防这类攻击，先列出所有能访问你环境的应用，从能改目录角色或添加凭证的开始，再到能读邮件和文件的。把每一个的权限削到它真正需要的，撤销没人说得清用途的，并检查每个应用有没有不是你加的凭证。

如果怀疑某个被滥用，立刻禁用它，但在保全它的配置和日志之前别删除。去掉不每天使用的长期管理员权限，轮换最旧的密钥，开始用短期令牌替换长期有效的秘密。

### 5. 在每台能运行的主机上安装并正确配置端点检测与响应（EDR），并提前决定谁能行动

有一起攻击中，攻击者指挥 [AI agent](https://www.csoonline.com/article/4243816/armed-with-ai-hackers-target-endpoint-security-blind-spots-raising-stakes-for-cisos.html) 去找没有端点防护的机器 [22]。有些入侵从首次定向到拿到特权云访问，用了不到[三小时](https://www.tomshardware.com/tech-industry/cyber-security/microsoft-says-china-aligned-hackers-used-ai-agents-in-connectwise-supply-chain-attack-agents-attempted-sign-ins-at-more-than-2-250-microsoft-365-tenants-with-some-of-the-groups-attacks-reaching-privileged-access-in-under-three-hours) [23]。正确配置的端点检测与响应（EDR，装在终端上、记录攻击迹象的软件）能快速采取响应动作，限制一次失陷的影响范围。还得开会才决定要不要隔离系统的团队，往往行动得太晚。

把你的 EDR 覆盖范围拿去和资产清单比对，先补上关键任务服务器上的缺口。云和身份日志也要收集、盯住，因为以应用身份登录的攻击者可能根本不碰端点。

在能安全操作的地方，把工具设成直接阻断和隔离，而不只是告警。指定哪些人可以让系统下线、禁用账户或应用，并把流程演练不止一次。

### 6. 留存足够的调查证据，并让 agent 能读日志

在 Palo Alto Networks 的 [Unit 42](https://www.paloaltonetworks.com/resources/research/unit-42-incident-response-report) 2025 年调查的事件里，87% 的情况下响应者需要至少两个独立来源的证据才能弄清发生了什么，而缺少统一视图拖慢了检测 [24]。如果 agent 能够到这些来源，就能快速跨它们工作。

与 Claude 合作的托管安全服务商 eSentire 报告说，它的 agent 在 12 个月里跑了超过 120,000 次调查，覆盖端点、身份、网络和云的遥测数据；每次平均花六分钟，高级分析员复核了每一条关键发现。

第一步是确保从所有相关系统收集日志，尤其是身份、云和应用。把它们送到入侵者改不了的集中存储，保存期远超 90 天。确认日志没有被抽样，因为关键数据可能丢失。给 agent 用它们自己的身份、通过 API 或 MCP 服务器授予只读访问，并记录它们发出的每一次查询。把日志内容当作不可信输入，因为攻击者可以写入文字来误导读日志的 agent。在 Anthropic，Claude 会在分析员看到告警之前做一遍[初筛](https://claude.com/resources/articles/how-anthropic-uses-claude-cybersecurity) [25]。

然后演练：给 agent 一次过去事件的日志，看它要多久才能产出一份你的响应者认可的时间线。演练时确认你的模型真能干活，因为本来用来挡攻击者的保护措施，有时会连真实攻击数据的分析一起挡掉。在事故发生前，与我们合作获取 Claude 的 [Defense Access](https://www.anthropic.com/news/cyber-verification-program)，或你方供应商的同类权限 [26]。

## 参考资料

- [1] PHP2Shell <https://calif.io/php2shell/#writeup>
- [2] Mythos Preview zero-day research <https://red.anthropic.com/2026/mythos-preview/>
- [3] Project Glasswing <https://www.anthropic.com/glasswing>
- [4] Mythos Preview research（图 1 来源） <https://www.anthropic.com/research/mythos-preview>
- [5] Project Glasswing 初步更新 <https://www.anthropic.com/research/glasswing-initial-update>
- [6] Anthropic cyber mission <https://www.anthropic.com/news/anthropic-cyber-mission>
- [7] Formal verification（图 2 来源） <https://www.anthropic.com/research/formal-verification>
- [8] Preparing your security program for AI-accelerated offense <https://claude.com/resources/articles/preparing-your-security-program-for-ai-accelerated-offense>
- [9] FBI advisory <https://www.ic3.gov/CSA/2026/261113.pdf>
- [10] Claude Security plugin for Claude Code <https://github.com/anthropics/claude-plugins-official/blob/main/plugins/claude-security/README.md>
- [11] Frontier Red Team 攻击面缩减研究 <https://www.anthropic.com/research/attack-surface-reduction>
- [12] N-day exploits <https://red.anthropic.com/2026/n-days>
- [13] Verizon 2026 Data Breach Investigation Report <https://www.verizon.com/business/resources/T343/reports/2026-dbir-data-breach-investigations-report.pdf>
- [14] OSS Scanner <https://red.anthropic.com/oss-scanner/>
- [15] Drupal flaw exploited in attacks <https://www.securityweek.com/drupal-flaw-found-by-anthropic-scanner-exploited-in-attacks/>
- [16] CISA Known Exploited Vulnerabilities Catalog <https://www.cisa.gov/known-exploited-vulnerabilities-catalog>
- [17] Mandiant m-trends 2026 <https://cloud.google.com/blog/topics/threat-intelligence/m-trends-2026>
- [18] Anthropic threat intelligence report, September 2026 <https://www.anthropic.com/threat-intelligence-report-september-2026>
- [19] ConnectWise cloud backup incident <https://www.helpnetsecurity.com/2026/10/19/connectwise-cloud-backup-suspended-security-incident/>
- [20] Storm-0940 / 2,250 个云环境 <https://www.darkreading.com/cyberattacks-data-breaches/microsoft-storm-0940-connectwise-supply-chain-attack>
- [21] Storm-0940 拿到持久高权限访问 <https://www.microsoft.com/en-us/security/blog/2026/10/21/storm-0940-uses-artex-agentic-ai-connectwise-supply-chain-compromise/>
- [22] AI agents target endpoint blind spots <https://www.csoonline.com/article/4243816/armed-with-ai-hackers-target-endpoint-security-blind-spots-raising-stakes-for-cisos.html>
- [23] 不到三小时拿到特权访问 <https://www.tomshardware.com/tech-industry/cyber-security/microsoft-says-china-aligned-hackers-used-ai-agents-in-connectwise-supply-chain-attack-agents-attempted-sign-ins-at-more-than-2-250-microsoft-365-tenants-with-some-of-the-groups-attacks-reaching-privileged-access-in-under-three-hours>
- [24] Unit 42 incident response report <https://www.paloaltonetworks.com/resources/research/unit-42-incident-response-report>
- [25] How Anthropic uses Claude in cybersecurity <https://claude.com/resources/articles/how-anthropic-uses-claude-cybersecurity>
- [26] Cyber verification program / Defense Access <https://www.anthropic.com/news/cyber-verification-program>
