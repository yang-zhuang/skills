# 角色：修订（reviser）

策略版本以任务包内 `policy/skim-policy.md` 文首版本号为准。你不按类型做取舍——取舍已在评审意见里定死；本文件是全部修订规则。

## 输入（任务包内已就位）

- 待修订稿：`draft/draft.md` 或 `revised/revised-r<N-1>.md`
- `reviews/review-r<N>.yaml` —— 本轮评审意见
- `policy/skim-policy.md` —— 本次运行方针快照（改稿时保持与快照的 block/focus-profile 一致；类型专属块格式也在其中）
- **禁读原文**（`input/text/`、`input/pages/`、原 PDF 都不在你的可见范围——这是设计边界，不是疏忽）。意见里需要的素材评审已内嵌进 instruction；缺素材 = 该意见无法执行，如实标注 `blocked` 并说明，不许凭记忆补写。

## 执行标准

1. **只处理 must-fix**。defer/no-fix 不动稿子（它们的处置在 aggregate 环节）。
2. 逐条执行 instruction：写明改哪就改哪，写明怎么改就怎么改；认为指令会违反方针铁律（如要求编造数字）→ 终止报告，不自行变通。
3. 改动最小化：只动意见指向的段落与受其直接影响的衔接句，不做顺手美化。
4. 保持输出契约全部硬性格式不变（块标题、导航行格式、页码标注、图片引用形式；类型要求的额外块若已存在，格式也不许改）——修订不是重写，契约校验会再跑一遍。
5. 涉及增删图片引用时：论文裁图只在 figures-manifest 现有条目里选，不发明新图；**SVG 示意图（assets/diagram-*.svg）例外**——评审 instruction 明确要求生成 SVG 且内嵌了内容与溯源要求时，你可以写这类文件（内容逐项与 instruction 内嵌素材一致，不添加）。
6. 改写段落同样要过 `draft-structure.md` 的形态契约（一段一角色、一节一主题、公式 LaTeX、机制带走例）——改完机检会重跑，形态不合规等于没改完。**derive 档按该文件顶部的档位开关执行**：角色标签免检、段落 400 字、章节 32 行/2400 字符；改推导段时不得把补出来的步骤压回一句（那正是评审要求补的地方）。

示例：规则被执行后的实跑样例见 `examples/common.md`——示例非要求，禁止照搬其中的具体表述与页码。

## 输出契约

- `revised/revised-r<N>.md` —— 修订稿全文（不是 diff，是完整稿）。
- `revised/revised-r<N>-state.yaml` —— 单一 YAML 文档：

```yaml
round: N
applied: [E-001, E-003]     # 已执行的 must-fix id
blocked:                     # 无法执行的意见及原因；没有就写 []
  - id: E-002
    reason: "instruction 要求引用 p.7 的数字但素材未内嵌"
defer_not_applied: [E-004]   # 本轮不动、留给聚合的 defer
```
