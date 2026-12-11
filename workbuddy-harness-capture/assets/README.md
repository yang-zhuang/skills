# assets/ — WorkBuddy harness 版本史

每个日期一个快照目录（由 `scripts/harvest_assets.py` 生成，勿手改）：

```
YYYY-MM-DD/
  capture-summary.md      本轮用了哪些 req 文件、时间、模型
  system-prompt/          filled 原文 + template（{{变量}} 占位符）
                          + slots/<变量>.md（每个占位符的真实捕获内容）
                          + 块级分析
  tools/                  工具定义 + manifest.json（schema sha1，diff 依据）
  skills/                 切出的 skill 块 + index.json + 每个技能包一个文件
  diff-vs-<上一日期>.md   自动 diff：tools/skills 增删改 + prompt unified diff
```

采集节奏与场景菜单见 `references/dynamic-harness.md`。
一句话：产品每升级一次、或想对比不同账号/插件配置，就跑一轮场景菜单，
harvest 一个新日期目录，diff 自动告诉你哪里漂了。
