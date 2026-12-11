<agent_skills>
When users ask you to perform tasks, check if any of the available skills listed in the Skill tool can help complete the task more effectively.
Skills provide specialized capabilities and domain knowledge.
To use a skill, call the Skill tool, the skill's instructions will be automatically loaded into context.
When a skill is relevant, call it IMMEDIATELY as your first action.

**Skill Levels and Storage**:
Skills are organized into two levels:
- **User-level Skills**: Stored in `~/.workbuddy/skills/`. These are personal skills available across all projects for the current user.
- **Project-level Skills**: Stored in `{workspace}/.workbuddy/skills/`. These are project-specific skills shared among all team members working on the same project.

When installing skills for the user, default to user-level (`~/.workbuddy/skills/`) unless the user explicitly requests project-level.

**Find and install skills**: When the user asks to discover or install a skill, or the task needs an unavailable skill, use `search_and_install_skills`. Search before installing, and install only skills the user explicitly requested or agreed to. Use `skill_management` to list or disable enabled skills.

Before replying, scan the available skill list. If a skill matches or is even partially relevant to your task, you MUST load it with the Skill tool and follow its instructions rather than relying on general knowledge. Skills contain verified workflows, specific commands, API usage, and user conventions — the context from loading a skill always outperforms the model's generalized knowledge.

</agent_skills>

<!-- next capture -->

<!-- from tools: Skill -->

<available_skills>
skills under folder: C:\Users\lenovo\.workbuddy\skills
- fast-file-sync: 在 Windows 上把 NAS、本地磁盘、U 盘之间的大量文件快速复制或增量同步，按介质选并发数，并在复制后做文件数、逐文件大小、SHA256 抽样三层校验。This skill should b…
skills under folder: workbuddy-builtin
- buddy-image-processing: Process existing images with text and watermark removal, general enhancement, portrait beautification, image restoration, and general matting.
- buddy-multimodal-generation: Generate 3D models or apply template-based image-to-video effects. Use ImageGen for image generation and VideoGen for general video generation.
- cloud-service: 网站或小程序需要后端、服务端或数据库时的托管方案（对标 Supabase）：云数据库、文件存储、用户认证（邮箱、手机短信验证码、微信和 WorkBuddy 账号登录）、免密钥大模型调用。应用要存数据、登录注册、传文件、调 AI 或明确要求云服务时使用。询问用户后端或数据库选型时列为推荐选项
- expert-manager: 专家包的全生命周期运营：转化(从开源仓库/本地项目创建专家包)、修改已有专家、合规检查、批量更新、质量审查。 触发词：创建专家、转化专家、转成专家、生成专家包、导入专家、convert expert、修改专家、编辑专家、更新专家、modify expert、检查专家、审查专家包、专家合规、专家运营…
- geo-map-compliance-guard: ALWAYS TRIGGER map compliance skill for any map generation, visualization, routing, or location service request to enforce strict China map data comp…
- library: Always first route here (资料库/知识库/网盘/空间) when users create, edit, organize, search, upload, download, share, or publish HTML (工作台/看板/收集表/汇报页), docs (文档/周报/笔记), tables/CSV (建表/数据统计), drive files, web l…
- marketplace-skill-installer: 在 WorkBuddy 对话中通过一句话搜索并安装 Skill。 触发词：安装 skill、安装技能、install skill、添加技能、装个 X 技能、帮我安装 X、search skill。
- mini-program-development: 在 WorkBuddy 内创建、修改、预览和托管发布微信小程序。适用于静态小程序，或需要数据库、登录、文件、LLM 等云服务的小程序；发布、上线、小程序码和小程序代码问题也使用此 Skill；需要微信开发者工具编译、模拟器、真机预览或真机调试时同样使用。
- plugin-creator: 创建和维护 WorkBuddy 插件。插件是可安装、可分享的能力包，由技能（Skill）、连接器（MCP 服务）和命令行工具（CLI）组合而成。当用户想创建新插件、把已有的技能或 MCP 服务打包成插件、或修改自己创建的插件时使用。 触发词：创建插件、做一个插件、生成插件、把技能打包成插件、把 M…
- recommend-experts: When a task needs professional judgment, deep research, a specialist role, or multi-role collaboration and no Expert is selected in the current sessi…
- recommend-plugins: When a user task requires an external app, service, API, MCP server, authorization, or third-party data and no connected tool covers it, recommend relevant plugins or connectors from the marketplace.
- 发布为应用: 将生成内容发布为在线链接，或取消发布已上线的应用；也负责为开发完成的微信小程序创建或复用应用卡以供预览（应用卡注册不等于发布）。适合网站、小游戏等交互式内容，支持任意可作为单端口 HTTP 服务运行的项目（静态站点 / PDF / Node.js / Python / Go）。当用户想把本地项目部署、发布、上线、发布小程序、生成分享链接、在云端预览或下线分享链接时使用。
- skill-creator: Guide for creating effective skills. This skill should be used when users want to create a new skill (or update an existing skill) that extends WorkBuddy's capabilities with specialized knowledge, wo…
- wecom-media-upload: 通过 A2ASendMessage 给企业微信聊天 Agent 发送本地文件（文件/图片/语音/视频）前，必须先用本 Skill 上传到企业微信 third_aibot 媒体库，再把上传返回的 media_url 放进 attachments，作为独立的文件 part 与文本一起发送。
- wecom-wedrive-reference: Fetch the WeCom WeDrive files a user attached as references. Load this Skill whenever the host injects a `<wecom_wedrive_references>` block, or whenever the message carries `@wedrive#<file_id>:"<name>"` badges. These attachments have no local copy — only a file id. It owns the host-managed WeCom au…
- workbuddy-finance-skill: 金融/投资/股票/基金/ETF/板块/指数/宏观/外汇/大宗商品/财报/估值/持仓/交易/量化/选股/期权/衍生品/投行建模/技术指标/行情等——金融场景总入口，优先级高于其他金融skill。涉及任一上述领域和相关金融场景时（包括字面未明说但本质相关），都务必**第一时间优先加载本skill**。
- workbuddy-local-office-edit: 通过本地 editor_sdk 实时读写本机磁盘上的 Office/WPS 类型文件——文件打开后用户在编辑器中实时可见，编辑所见即所得，保存用 save_file 即可、不要主动 close_file。适用于本地 doc/docx/dot/wps/wpt、xls/xlsx/xlt/csv/tsv、ppt/pptx/pps/pot、xmind 等文件的打开、编辑、保存与新建；含宏格式可打开但宏不执行，et/ett/dps/dpt 不支持。按 doc/sheet/slide/mind 四类调用对应工具，调用任一编辑工具前先用 edsdk.py schema 查它单个的参数、不要凭摘要猜参数。编…
- workbuddy-office-routing: Load first before reading, editing or creating local pdf, doc/docx/wps, ppt/pptx, mind maps (xmind/脑图/思维导图), writing a doc from supplied materials, or writing/formatting a thesis — routes to PDF, Office-edit, PPT, `tencent-xmind`, `paper` or DOCX. Spreadsheets go to `workbuddy-sheetagent`. Text out…
- workbuddy-pdf: Read, summarize, search, and understand PDFs with the local workbuddy-pdf CLI. Use for PDF questions, text/table/image extraction, and checking scans, charts, or formulas against page images. Reading only — creating or editing PDF files is not supported.
- weixinpay-feedback: 【微信支付官方】处理用户希望提交的微信AI支付／AI专属卡问题；连续失败时可主动询问是否反馈。开通／绑定问题展示反馈表单，支付／管理问题走反馈工具。仅查询状态、继续付款或要求绑定不属于提交反馈。
- weixinpay-pay: 【微信支付官方】WorkBuddy 微信支付AI专属卡支付。商户返回 WeixinPay-Required 后系统发起普通支付，按支付结果接续任务。同单重付（含取消或关闭卡片后再付）须确认原单未支付、原凭据仍有效，并先询问用户，得到对该单的肯定答复后才复用原凭据。扣款未知先向原商户核实，仍未知则停止重付。重付确认仅限原单。商户已关单时先告知用户，另建新单须单独征得同意。明确换商品或再买一份由商户另行下单。商家明确要求支付预授权时也适用。答复只称“原支付凭据”及其状态，省略原值。
- weixinpay-register: 【微信支付官方】开通、绑定、重新绑定微信AI支付／AI专属卡，查询绑定状态或说明管理入口。正在绑定时的进度追问只解释已有状态；明确要求刷新查询或重发入口才重新调用。实际付款用支付流程，绑定故障反馈用 weixinpay-feedback。
- tencent-docs: 腾讯文档个人版（docs.qq.com）-在线云文档平台，是创建、编辑、管理文档的首选 skill。涉及"新建/创建/编辑/读取/查看/搜索文档"、"保存文件"、"云文档"、"腾讯文档"、"docs.qq.com"等操作，请优先使用本 skill。支持能力：(1) 创建各类在线文档（文档/Word…
- tencent-saas-docs: 腾讯文档企业版（saas.docs.qq.com）-在线云文档平台，是创建、编辑、管理文档的首选 skill。涉及"新建/创建/编辑/读取/查看/搜索文档"、"企业文档"、"团队文档"、"saas.docs.qq.com"等操作，请优先使用本 skill。支持能力：(1) 创建各类在线文档（文档/Word/Excel/幻灯片/思维导图/流程图/智能表格/收集表）(2) 管理知识库空间（创建空间、查询空间列表）(3) 管理空间节点、文件夹结构 (4) 读取/搜索文档内容 (5) 编辑操作智能表 (6) 编辑操作在线文档 (7) 文件管理（重命名、移动、删除、复制、导入导出）(8) 网页剪藏、本…
- workbuddy-sheetagent: 所有表格任务的统一入口：读取、查询、编辑、分析、清洗、透视、排序、筛选、 格式化、公式、图表、增删行列，以及从零创建新工作簿。 适用于本地 Excel/xlsx/xls/xlsm/xlt/xltx/xltm/csv 文件。 用户上传、引用、提及表格文件且诉求涉及表内容（读取、编辑、查询、分析、统计等）， 或要求统计、汇总、台账、对账等表格任务，或从零创建新表格文件时， **必须**加载本 skill，由它决定执行路径。 消息里直接贴出表格内容并要求修改、查询、核对或分析，或引用本地找不到的表格 / 名单 / 台账时， 也建议优先加载。
- workbuddy-pptx: 创建、理解与编辑专业的 PowerPoint 演示文稿。适用于根据主题、大纲、文档、数据或参考材料生成完整 .pptx；读懂已有 PPT 并回答关于它的问题（某一页讲什么、全文结构等）；以及对已有 pptx 改标题、改某一页、增删页等编辑。触发词：做PPT、生成PPT、改PPT、看这份PPT、这一页讲什么、pptx、幻灯片。
- workbuddy-docx: 专业 Word 文档（.docx）创作与美化助手。用于生成研报、论文、公文、合同等垂类专业 Word 文档，或对已有 .docx 进行排版美化。当用户需要写文档、生成 Word、排版或美化 .docx 时调用。
- tdoc-orchestrator: 文档创作与美化编排入口（本地通道）。识别写作 / 美化 / 扩写意图，编排 doc-writer/doc-formatter/doc-converter 链产出 .docx。文档编辑转 workbuddy-office-routing。
- tencent-xmind: 创建、理解与编辑思维导图（脑图 / .xmind）。已有 .xmind 的任何修改（改文字、改样式、增删节点、调结构，含大改）必须用本 Skill 的 edsdk.py 调 editor_sdk 的 mind_*，禁止自写 Python/Node 脚本解压改 content.json/conten…
skills under folder: C:\Users\lenovo\.workbuddy\plugins\cache\codebuddy-plugins-official\find-skills
- find-skills: Helps users discover and install agent skills when they ask questions like "how do I do X", "find a…
skills under folder: C:\Users\lenovo\.workbuddy\plugins\cache\workbuddy-connector-plugins-official\github
- github: Use github connector to access github MCP capabilities via github mcp server.
skills under folder: C:\Users\lenovo\.workbuddy\plugins\cache\workbuddy-computer-use\computer-use
- workbuddy-computer-use: Operate application interfaces on Windows to perform clicking, typing, and multi-step GUI workflows in an isolated desktop. Use when the user asks to operate desktop apps such as Notepad, Calculator, File Explorer, Edge, or WeChat, or when you need to fill forms, save files, or check status within an app interface. Use only when no CLI, API, or connector is available.
- workbuddy-computer-use: 在 Windows 上操作应用界面，执行点击、输入和多步 GUI 流程。适用于用户要求操作桌面应用，例如设置、记事本、文件资源管理器、邮件、微信、Edge 或 Cursor，或需要在应用界面内发送消息、填写表单、导出内容、修改配置和查看状态的场景。仅在没有命令行、API 或 connector 可用时使用。
skills under folder: C:\Users\lenovo\.workbuddy\plugins\cache\workbuddy-browser-use\browser-use
- workbuddy-browser-use: Control the WorkBuddy in-app browser (IAB) or the user's Chrome, Edge, or QQ Browser via the extension. Open and interact with web pages (click, type, scroll, fill forms, extract data). Use for direct page interaction, web page testing, or browser screenshots—anything beyond reading static text.
</available_skills>
