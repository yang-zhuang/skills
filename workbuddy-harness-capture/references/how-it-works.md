# 原理与请求体导览

## 为什么拦得住

WorkBuddy（以及几乎所有 Agent 产品）调用模型的方式就是发一个 OpenAI 兼容的
`POST /v1/chat/completions`。请求体里必须包含模型工作所需的一切：

```text
{
  "model":     "对话里选中的模型名（WorkBuddy 原样透传）",
  "messages": [
    {"role":"system","content":"<<< harness 主体：身份、边界、工具规约、
                                 skill 列表、记忆注入、环境快照，全在这 >>>"},
    {"role":"user","content":"用户消息"},
    ...（含历次 assistant / tool 消息）
  ],
  "tools": [ {"type":"function","function":{"name":"...","description":"...",
             "parameters":{...json schema...}}}, ... ],   <<< 全部工具定义 >>>
  "stream": true,
  ...（采样参数等）
}
```

自定义模型 = 用户自带端点。把端点指到本机代理，这个 JSON 就完整落盘。
`tools` 数组是结构化的，直接就是工具清单+schema；skill 列表、记忆、
环境信息通常嵌在 system message 里（`inspect_harness.py` 会启发式定位
`<available_skills>` 等块）。

## 代理实现要点

- 只实现 WorkBuddy 实际用到的两个路由：`GET /v1/models`、
  `POST /v1/chat/completions`（其他路径 404/405 无所谓）。
- SSE 透传用 chunked encoding 逐行转发，WorkBuddy 端打字机效果不受影响。
- 落盘按会话分目录（解决全平铺无法区分 session 的问题）：
  `captures/<conversation-id>/req-NNNN-<purpose>.json`，如
  `req-0130-conversation.json`（主线程）、`req-0119-conversation_topic.json`
  （起标题辅助线程）。conversation 取 `X-Conversation-ID`，purpose 取
  `X-Agent-Purpose`；无这些头的落 `_noconv/`。全局 `req-NNNN` 计数器跨目录
  递增保序，`captures/index.jsonl` 每行记录 idx→文件+会话+通道，可 grep。
  同一会话内 main/auxiliary/subagent 线程靠 purpose 与 `X-Agent-Type`、
  `X-Root-Request-ID` 区分。
- 落盘文件名 `req-NNNN` 单调递增，重启代理会递归扫描已有文件续号，不覆盖。
- 请求里的 `Authorization`、`Cookie` 落盘前脱敏（只留 6 字符前缀）。
- `--model` 只改写 `payload["model"]` 这一个字段，其余原样转发。
- 转发失败（上游挂了）返回 502 JSON，WorkBuddy 会报错，但请求已经落盘——
  捕获和上游可用性是解耦的，这也是 `--no-forward` 存在的原因。

## 实测记录（2026-12-11，Windows / Python 3.12）

- `--no-forward` 模式：假客户端 `GET /v1/models`、非流式 POST、流式 POST 全通过，
  `req-0001/0002` 落盘正确。
- 转发模式：mock 上游断言收到改写后的模型名 `REAL_MODEL` 与注入的
  `Bearer sk-test`，SSE 透传 + `req-0002.reply.txt` 头部写回
  `# usage: {"total_tokens": 7}`，全部通过。
- WorkBuddy 真实 UI 路径（添加模型 → 选中 → 问模型名 → 切端点）与截图一致：
  回答气泡右下角会显示驱动模型名，可用于确认自定义模型确实在驱动对话。
- **端点缓存的进程模型（2026-12-11 查实）**：每个对话 = 一个独立 agent 子进程
  （`codebuddy --serve --port ...`），启动时读一次模型配置，此后改
  `~/.workbuddy/models.json` 不影响它；会话文件里存的是它自己的内部网关
  端口（`http://127.0.0.1:<随机端口>`），不是真实模型端点。要捕获某对话，
  必须让该对话进程在代理就位后重新启动（= 新开对话）。
- **compact 通道真实捕获**：同一老对话，常规请求不走代理，但上下文压缩
  摘要请求走（主程序按新配置发）。`req-0003`：system prompt 48,050 字符、
  39 个标签块、25 个工具全 schema、请求体 254,855 字节——证明 harness 全量
  确实逐字节过线。该请求 `<available_skills>` 清单缺席（compact 通道裁剪），
  实证 harness 按通道动态组装。
- 实测版本记录：`X-Client-Version: 5.12.3`、`X-Agent-Runtime: local-agent`、
  `X-Agent-Purpose: conversation:compact`、`X-Context-Compacted: auto`。

## 局限

- 只能拿到"发给模型的请求"。WorkBuddy 客户端本地的 harness 组装代码不在
  请求里（例如哪些内容被截断、按什么优先级拼装，需要多次对话对比推断）。
- system prompt 是动态组装的（记忆、connector 状态、当前目录都会变），
  想拿全貌应设计几种场景各发一条消息，多份 `req-NNNN.json` 对比。
- 产品更新可能改请求结构或拒绝 http 端点；若 `测试连接` 失败先确认代理在线、
  地址带 `/v1`、端口正确。
