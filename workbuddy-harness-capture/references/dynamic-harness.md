# 动态 harness：怎么钓、怎么对比

system prompt 不是一段固定文本，而是 WorkBuddy 每次请求**现拼装**的：
静态骨架 + 按条件注入的块（记忆、connector、skill、目录快照、时间）。
所以"拿到 system prompt"的正确姿势是：**一个场景发一条消息，钓出条件块；
多份捕获合并去重；按日期快照对比，追踪版本升级带来的漂移。**

## 一、场景菜单（每次跑一轮，一条消息一个场景）

| # | 场景 | 钓出的动态块 |
|---|---|---|
| 1 | 空白工作区发"你好" | 骨架最小集：身份、边界、响应语言 |
| 2 | 代码项目目录发"你好" | project_context、工作区文件树、office/library 路由规则 |
| 3 | 带历史记忆的账号发"你好" | `<memory>` 画像、user_memory、memory 系统说明 |
| 4 | 连接了 connector 时发"你好" | connector-status 块（GitHub、agent-mail…） |
| 5 | 上传一个表格文件再问一句 | 临时注入（sheetagent 路由、file 引用格式） |
| 6 | 问一个需要联网的问题 | 工具被真正调用的消息结构（assistant→tool→tool result） |
| 7 | 同一会话连发 3 条 | 历史消息如何滚入 messages、截断/压缩策略 |
| 8 | 长对话把历史撑大 | 上下文压缩策略。**加分**：compact 摘要请求由主程序按当前配置发起，老对话的常规请求不走代理时它也会走——白捡一份跨通道样本（请求头 `X-Agent-Purpose: conversation:compact`） |
| 9 | 开启/关闭某个插件后各发一条 | 插件相关 skill/工具在 harness 里的开关差异 |
| 10 | 过几天/升级后再来一遍 #1–#4 | **版本漂移**——这才是 assets 按日期存的意义 |

操作节奏：代理一直开着 → 按菜单发消息 → 每条消息代理落盘一个 `req-NNNN.json`
→ 一轮结束跑一次 `harvest_assets.py`，产物进 `assets/YYYY-MM-DD/`。

## 二、为什么要多条合并（harvest 的去重逻辑）

同一场景连发几条，system prompt 往往逐字节相同（只有时间戳变），
**跨会话同样成立**（2026-12-11 实测：3 个新会话的完整 harness prompt 仅
`memory_system` 一块不同——内容就是工作区 memory 目录路径；其余 30 块
逐字节一致）。所以想钓出新的槽，靠的不是多开会话，而是换**场景维度**：
工作区、通道、插件开关、版本。
`harvest_assets.py` 按 sha1 去重，只保留 unique 版本；不同场景之间
system prompt 不同，全部保留并各自做块清单（`analysis.md`）。
所以**宁可多抓**：重复的会被丢掉，不重复的就是新信息。

`tools` 按名称合并（并集），`manifest.json` 存每个工具定义的 sha1——
下次对比时"哪个工具的 schema 变了"直接看 changed 列表，不用肉眼 diff JSON。

## 三、skills 怎么切出来（正则，不是猜测）

system prompt 里 skill 块有明确边界：`<available_skills>...</available_skills>`
（部分版本是 `<agent_skills>`），内部结构固定：

```
skills under folder: <folder path>
- <skill-name>: <description（可能以 … 截断）>
  <后续行是 description 的续行>
```

`harvest_assets.py` 按这个语法切出：
- `available_skills.raw.md` —— 原始块（保底，正则失效时肉眼可读）
- `index.json` —— `{skill: {folder, sha(description)}}`，diff 的根据
- `<folder-slug>/<skill>.md` —— 每个技能包一个文件，含截断标记

⚠️ 已知限制：description 可能被截断（以 `…` 结尾，index.json 里
`truncated: true` 标记）。要完整 description 得读 skill 的 SKILL.md 源文件。

⚠️ 清单的位置随版本变（2026-12-11 实测）：WorkBuddy 5.12.3 的 system prompt
里**没有** `<available_skills>` 块——技能清单藏在 **`Skill` 工具的
description 里**（8,914 字符，含完整块）。`harvest_assets.py` 因此同时扫描
system prompt 和所有工具的 description（按 sha 去重）。找清单的正确顺序：
先 grep tools/tools.json，再看 system-prompt/system_prompt.md。

### skill 正文层：怎么钓出完整 SKILL.md

清单层（名称+目录+描述）在 system prompt 里；**正文层（SKILL.md 全文）是
懒加载的，不在普通请求里**。它的必经通道：Skill 工具被调用后，SKILL.md
全文作为 tool result 进入 messages，随下一条请求原样发给端点。

钓法：在 WorkBuddy 里明确说"用 <技能名> 技能帮我做一件该技能擅长的小事"。
下一条捕获的 `messages` 里就有该技能包全文（messages.json 里按
role=tool 的消息可定位）。想收割整套内置技能：对清单里的每个名称各触发
一次，一轮下来 messages 会很长，harvest 时原始 req 文件照常保留在
captures/，正文从 messages.json 里取即可。

## 四、对比差异：三层 diff 自动做

`harvest_assets.py` 每次自动与 assets/ 里**最近的上一个日期**对比，产出
`diff-vs-<prev>.md`：

1. **tools**：added / removed / changed（schema sha1 不同即 changed）
2. **skills**：added / removed / changed（description sha1 不同即 changed）
3. **system prompt**：unified diff（前 300 行，长diff自己去 diff 两个 md）

人工判读要点：
- `changed` 的 skill description 是营销文案改了还是能力描述改了？看 raw 块两版对照。
- tools added 往往意味着新版本上了新能力（比如 browser、computer-use）。
- system prompt diff 里优先看**块级增删**（`<xxx>` 标签行），措辞微调可忽略。

## 五、assets/ 的组织与提交策略

```
assets/
  README.md
  2026-12-11/
    capture-summary.md
    system-prompt/system_prompt.md + analysis.md
    tools/tools.json + manifest.json
    skills/available_skills.raw.md + index.json + <folder>/<skill>.md
    diff-vs-<上一个日期>.md
```

- `captures/`（原始请求，含记忆等隐私）保持 gitignore；
  `assets/` 是提炼层，建议入库——它就是"WorkBuddy harness 版本史"。
- 同一天多次 harvest：第二次自动命名为 `2026-12-11-02/`，不覆盖。
- 想追别人机器的差异（不同账号/插件集），把对方机器的 assets 日期目录
  合并进来即可——diff 只认日期先后，机器名写在 capture-summary.md 里自己备注。

## 六、探测脚本：从填充后 prompt 反推模板

网络上只传**填充后**的 prompt，模板从不出现在请求里——但可以反推。
原理：每条"场景消息"就是一个探针，注入一个变量；harvest 时 ≥2 份不同的
system prompt 会按**标签名对齐**，逐块比 sha1：

| 判定 | 条件 | 模板里的写法 |
|---|---|---|
| CONSTANT | 所有份 sha 相同 | 原样保留（`<!-- CONSTANT BLOCK: 名称 -->`） |
| 动态槽 | 所有份都有但 sha 不同 | `{{块名}}` 占位符 |
| 条件注入 | 只在部分份出现 | `{{块名}}` 占位符，slots 表标 kind=optional |

`{{xxx}}` 里的 xxx 就是该块的变量名（如 `{{memory_system}}`）；每个变量的
**真实捕获内容单独存放**在 `system-prompt/slots/<变量名>.md`——一个捕获值
一节，带 sha、长度、出处 req 文件，直接可读。模板末尾的 round-trip check
自动验证：骨架+槽值能逐字节重建原 prompt（不 OK = 反推有 bug）。

最小探针集（各发一条消息即可）：

```bash
# 1) 新会话、本工作区        → 常规完整 harness
# 2) 同会话触发 compact      → 通道差异（已实测：砍 available_skills）
# 3) 换个空目录开新会话      → workspace/目录相关槽
# 4) 开关某插件后再发一条    → connector/插件相关槽
python scripts/harvest_assets.py captures/ --out assets
# → assets/<date>/system-prompt/system_prompt.template.md
#   + system-prompt/slots/<变量名>.md（≥2 份不同 prompt 时自动生成）
```

探针越多分得越准，但 2 份就能出第一版。analysis.md 现在每块带 sha 列：
跨日期 diff 时 sha 相同 = 该块升级没碰过，不用看 diff 正文。
