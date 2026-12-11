# workbuddy-harness-capture

一句话：把 WorkBuddy 自定义模型的端点套一层本地捕获代理，拦截它发给模型的
原始请求，从中还原 WorkBuddy 真实的 system prompt、工具定义和 skill 列表。

## 快速开始

```bash
# 终端里启动代理（把真实端点换成你自己的）
python scripts/proxy_capture.py --upstream https://真实端点/v1 --model 真实模型名

# WorkBuddy：设置 → 模型 → 自定义模型 → 编辑，接口地址改为
#   http://127.0.0.1:8787/v1      （API Key 填 empty，模型名保持不变）

# WorkBuddy 里发一条"你好"，回到终端 Ctrl+C 停代理，然后：
python scripts/inspect_harness.py captures/
```

产出在 `harness_report/`：`system_prompt.md`（完整系统提示词）、
`tools.json`（工具名称+参数 schema）、`messages.json`（完整消息数组）。

真实端点不可用时用 `--no-forward`，只捕获不转发。详细步骤见 `SKILL.md`，
原理与实测记录见 `references/how-it-works.md`。
