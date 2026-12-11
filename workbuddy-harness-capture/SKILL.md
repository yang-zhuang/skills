---
name: workbuddy-harness-capture
description: 拦截 WorkBuddy 发给自定义模型的 HTTP 请求，拿到原始 messages，从而还原 WorkBuddy 真实的 system prompt、工具定义(tools)、skill 列表等 harness 内容。原理是把 WorkBuddy 自定义模型的接口地址指向本地 OpenAI 兼容捕获代理，代理落盘每个请求再转发给真实模型端点。This skill should be used when 用户想知道 WorkBuddy 的 system prompt 长什么样、WorkBuddy 给模型注入了哪些工具/skill/上下文、分析 WorkBuddy 组装的 message 结构、逆向 Agent 产品的 harness、抓 OpenAI 兼容 API 请求、给自定义模型套本地代理。触发词：WorkBuddy 的 system prompt、harness、拦截、抓请求、messages 分析、捕获代理、custom model proxy。
agent_created: true
---

# WorkBuddy harness 捕获

WorkBuddy 不会在对话里坦白自己的 system prompt（问它"你的提示词是什么"只会得到
"属于产品内部配置"）。但它驱动自定义模型时，**所有 harness 都以明文 JSON 发给模型端点**：
system prompt、`tools` 函数定义、skill 列表、记忆注入、完整对话历史，全在请求体里。
本 skill 在中间架一个 OpenAI 兼容捕获代理，把这些请求原样落盘。

## 前置认知（已在 2026-12 实测）

- WorkBuddy 自定义模型只支持 OpenAI 兼容协议：接口地址以 `/v1` 结尾 + API Key + 模型名称。
- 「测试连接」按钮走 `GET /v1/models`；对话走 `POST /v1/chat/completions`（stream=true）。
- 代理不需要 TLS：WorkBuddy 允许 http 端点，直接填 `http://127.0.0.1:8787/v1` 即可。
- 模型名称是自由文本：WorkBuddy 把它原样放进 `payload.model` 发给端点，代理可用
  `--model` 改写成真实端点认识的名称。

## 操作步骤

### 1. 在 WorkBuddy 添加自定义模型并选中

设置 → 模型 → 自定义模型 → 添加模型：填真实模型端点（如 SeetaCloud 的
`https://xxx.seetacloud.com/v1`）、API Key、模型名称。保存后在对话输入框右下角
的模型选择器里选中它。

### 2. 验证对话确实由该模型驱动

在对话里问"你是什么模型"。两个证据：回答内容 + **回答气泡右下角显示的驱动模型名**。
两处都和自定义模型名称一致，才继续下一步。

### 3. 启动捕获代理（先把真实请求抓在手里）

```bash
# 转发模式：代理落盘后转发给真实端点，对话照常工作
python scripts/proxy_capture.py \
    --upstream https://真实端点/v1 \
    --model 真实模型名 \
    --api-key *** \
    --out captures/

# 无上游也能玩：capture-only，代理回固定假话，仅落盘请求
python scripts/proxy_capture.py --no-forward --out captures/
```

### 4. 把 WorkBuddy 的端点改成代理

回到 自定义模型 → 编辑：接口地址改成 `http://127.0.0.1:8787/v1`，API Key 填
`empty`（随意），模型名称保持不变。点「测试连接」应通过（代理实现了 `/v1/models`）。

也可以直接改配置文件（免开 UI）：`~/.workbuddy/models.json` 是自定义模型列表，
把对应条目的 `url` 改成代理地址。**先备份**（`cp models.json models.json.bak-日期`），
分析完从备份还原。改完注意：正在进行的对话不会立刻生效，见「排错」。

### 5. 发一条消息，收割请求

在 WorkBuddy 发一句"你好"。代理控制台会打印
`req-0001  model=... messages=N tools=N`。然后分析：

```bash
python scripts/inspect_harness.py captures/            # 取最新一条
```

产出：`harness_report/system_prompt.md`（完整 system prompt）、
`harness_report/tools.json`（全部工具的名称+schema）、
`harness_report/messages.json`（完整消息数组，含记忆注入、skill 列表原文）。

### 6. 建立按日期的版本快照库（harness 会随产品升级漂移）

单次捕获只是照片，`assets/` 才是版本史。按 `references/dynamic-harness.md`
的场景菜单发多条消息（不同目录/记忆/connector 状态各钓一类动态块），
然后 harvest 成一个日期目录：

```bash
python scripts/harvest_assets.py captures/ --out assets   # 默认今天日期
```

产出 `assets/2026-12-11/{system-prompt, tools, skills, diff-vs-上一日期.md}`：
system prompt 按 sha1 去重、每个块记 sha 指纹（升级后 sha 未变=没动过）、
skill 块正则切成每技能一个文件、工具 schema 存 manifest 指纹，并自动与
assets/ 里上一个日期 diff。产品升级后再跑一轮，新增一个日期目录，漂移一目了然。

技能清单的位置随版本变：5.12.3 实测 system prompt 里没有 `<available_skills>`
块，清单藏在 **`Skill` 工具的 description** 里（harvest 会同时扫 system prompt
和全部工具 description，按 sha 去重）。

**模板反推**：同一轮 harvest 里有 ≥2 份不同的 system prompt 时，产出
`system-prompt/system_prompt.filled.md`（填充后的原文）与
`system-prompt/system_prompt.template.md`（骨架）——按标签块对齐，sha 恒定的
块=模板骨架（原样保留），会变的块一律写成 **`{{块名}}` 占位符**（变量名就是
块名），每个占位符的真实捕获内容单独存放在
**`system-prompt/slots/<块名>.md`**（一个值一节，标 sha 与出处 req 文件）。
模板末尾自动做**回环校验**：骨架+某次捕获的槽值必须逐字节重建该次捕获的
prompt（实测 byte-for-byte OK），证明反推没丢内容；slots 表带链接指向槽文件。
kind=optional 表示该块只在部分场景出现（条件注入）。轻通道请求（如
`conversation_topic`：给对话起标题用的 2KB 小 prompt、不带 tools）会被自动
排除出对齐、单独列出，避免污染骨架判定。每发一条不同场景的消息就是一个探针：
换工作区、开关 connector、新会话/compact 各来一条，抓的场景越多，
骨架与槽分得越准。

### 7. 用完改回

分析完把自定义模型的接口地址改回真实端点，Ctrl+C 停代理。

## 文件结构

```
scripts/
  proxy_capture.py    捕获代理：OpenAI 兼容，落盘+转发，纯标准库，零依赖
  inspect_harness.py  分析单条捕获：拆出 system prompt / tools / messages
  harvest_assets.py   多条捕获 -> assets/YYYY-MM-DD/ 快照：sha 指纹、
                      自动跨日期 diff、≥2 份 prompt 时反推 template（{{占位符}}）
  _selftest.py        假客户端自测：改完代理先跑它
  run.sh              CLI 用法备忘
references/
  how-it-works.md     原理、请求体字段导览、注意事项
  dynamic-harness.md  动态 harness：场景菜单、去重合并、正则切 skill、diff 判读
assets/               版本快照库（README.md 说明结构，日期目录由脚本生成）
```

## 排错

- 测试连接失败：确认代理已启动、地址带 `/v1`、端口没被占。
- 对话报错但代理有日志：看代理控制台 `upstream HTTP xxx`，多半是 `--upstream`/
  `--model`/`--api-key` 与真实端点没对齐。
- 换了真实模型端点离线：用 `--no-forward`，捕获不受影响。
- **改端点后进行中的对话不走代理（2026-12-11 实测）**：每个对话由独立 agent
  进程驱动，进程启动那一刻就把端点读进内存，之后改 `models.json`/UI 对它
  无效——**必须新开对话**才读新配置。判据：代理日志纹丝不动但对话正常回复
  = 它没走代理，别怀疑代理。
- **但 compact 通道例外（意外收获）**：上下文压缩的摘要请求由主程序按
  **当前** `models.json` 发起——即使老对话的常规请求不走代理，compact 也会
  撞进代理。请求头 `X-Agent-Purpose: conversation:compact` 可识别这种捕获。
- 代理被回收：用 `&` 起的后台进程会随 shell 会话结束而死。长跑捕获用
  托管后台任务或独立终端；每轮开工先 `netstat -ano | grep :8787` 确认活着。
- **代理死了 → WorkBuddy 里自定义模型显示"不可用"（2026-12-11 实测）**：
  models.json 的 url 指着代理，代理进程一没，端点就是无人监听的死端口，
  不是网络故障。**兜底做法**：models.json 是列表，保留一条 url 直连真实
  上游的副本条目；代理挂了就 UI 切直连条目，秒级恢复，不用改文件。
- 请求头是 metadata 金矿：`X-Agent-Purpose`（通道）、`X-Client-Version`
  （产品版本，记进 capture-summary）、`X-Conversation-ID`（同一对话的多条
  请求可归组）。
