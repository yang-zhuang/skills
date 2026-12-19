# 15 · 探测清单外的手段（第 3 步的强制动作）

> **这篇管什么**：定方案前，怎么发现 `12_tradeoff.md` 静态表里**没有**的省显存/提速手段。
> **前提**：读过 `06_docs_nav.md` 的心法五层（尤其第一层的"清单外扫尾"和第五层的"源码探索"）。
> **读完你能做到**：不靠背清单，也能把当前文档里藏着的手段一个个找出来，并判断哪个是真手段。

## 一、为什么需要"探测"这个功能

**因为静态清单永远不全。** 这不是猜测，是本 skill 反复踩出来的：

| 轮次 | 以为 | 实际 |
|---|---|---|
| 第一版 | `reducing_memory_usage.md` 那 10 个开关 = 省显存全集 | 用户随口提到 Liger，一个都没找到 |
| 第二版 | 加个 grep 词根扫尾就够 | 词根列表靠猜，没列进去的词永远漏 |
| 第三版 | 按机制分类 + 多手段扫结构 | 作者自己扫一遍，又扫出 4 个清单里没有的 |

第三版扫出的 4 个，已经写回 `12_tradeoff.md §2.1`：

- `expandable_segments`（减少显存碎片）——**整个分类框架原本缺这一维**
- `vLLM sleep mode`（在线 RL 专用）
- `activation offloading`（激活卸载，和权重卸载不同）
- `ds3_gather_for_generation=False`（多卡 ZeRO-3 防 OOM）

**关键教训：连清单作者扫一遍都能扫出漏的。** 所以定方案前不能只照着旧表用，
必须做一次探测。**而且这个动作不能"写死"**——见下一节。

## 二、探测的核心原则：不写死"要找什么"

**反面做法**（试过，错）：写一个脚本/词表，列出"Liger|FlashAttention|QLoRA|..."去 grep。
问题有三：①没列进去的新手段照样漏；②文档一改就过期；③抽出来一堆参数名噪音
（`gradient_accumulation_steps`、`local_rank`…），判断不了哪个是真手段。
**词根表只是换了个形式的静态清单。**

**正面做法**：不预设答案，从**文档结构**入手，靠判断力而不是靠匹配。
新手段不管叫什么名字、用没用过，只要它藏在文档结构里，就能被这套动作找到。

> 这跟整个 skill 的哲学一致：给规则不给答案，教"怎么找"而不是"找哪些"。
> `06_docs_nav.md` 心法五层是通用版，这篇是"省显存/提速"这个目标的专项版。

## 三、探测四步（按发现成本从低到高）

四步全是**横向扫结构**，不是打开一页深读、也不是 grep 猜词。命令都实测可跑。

### 第 1 步：目录类型扫描——先看到"有哪类地方会藏手段"

```bash
python scripts/docs_outline.py --dirs --type 集成
python scripts/docs_outline.py --dirs --type 配方
```

- "集成"类目录（integration）藏着外部工具手段：Kernels Hub、DeepSpeed、PEFT、unsloth、flash-attn。
- "配方"类目录（how-to）藏着官方整理的手段清单页。
- **为什么先看目录**：它便宜（几十 tok），且能撞出你没想到要找的方向——不用先知道 liger 这个名字，
  看到 "Kernels Hub" 这个**页名**就知道有一整类"换 kernel 实现"的手段。

### 第 2 步：页名 + 骨架扫描——让手段自己跳出来

```bash
python scripts/docs_outline.py --toc --in 04_integrations
python scripts/docs_outline.py --toc --lib unsloth --in blog
python scripts/docs_outline.py --headings docs/trl/00_getting_started/index.md
python scripts/docs_outline.py --headings docs/trl/03_how_to_guides/reducing_memory_usage.md
```

- 看**页名**：`Kernels Hub`、`500K Context Length` 这种名字本身就是信号。
- 看**骨架**（`##` 标题）：`reducing_memory_usage.md` 的 10 个小节里，
  `## Activation offloading`、`## PyTorch caching allocator`、`## vLLM sleep mode`
  就是被静态清单漏掉的手段——**读一遍小节名就看到了**，不用猜词。
- 看**入口页博客**：`index.md` 的 Blog posts 里挂着 `🐯 Liger GRPO meets TRL`——
  这是官方主推新手段的地方，grep 参数签名永远够不着。

### 第 3 步：参数签名整段读——抓藏在签名里的开关

```bash
python scripts/docs_outline.py --read docs/trl/02_trainers/sft_trainer.md
```

`use_liger_kernel` 只出现在 `SFTConfig` 签名那**一整行里**，下面的参数说明章节完全不解释它。
所以要把签名**整段读一遍**，逐个参数看名字——不要只 grep 你猜的那几个词。
新参数（`liger_kernel_config`、`torch_empty_cache_steps`…）会自然进入视野。

### 第 4 步：确认——把候选变成"真手段"

扫到候选后，**不许望文生义就写进清单**。逐条确认：

1. **看上下文**：回到那一页，读这一节的正文，确认它确实省显存/提速、不是同名异物。
2. **看证据强度**（沿用 `06_docs_nav.md` 第四层）：参数表 ★★ < 问题页 ★★★ < 实证页 ★★★★ < 本机 smoke test ★★★★★。
   参数名存在 ≠ 对你的模型有效。
3. **看代价**：每条手段写清"省什么 / 付什么"（`12_tradeoff.md` 的规矩）。
   没有免费午餐——activation offloading 要传 CPU 慢、Liger 要装包且架构匹配。
4. **看适用范围**：是通用手段，还是只在线 RL / 多卡 / 特定模型？
   `vLLM sleep mode` 只在线方法可用，`ds3_gather` 只 ZeRO-3 多卡——
   适用条件不对，写进清单就是误导。

## 四、探测结果怎么用

确认是真手段后，**写回 `12_tradeoff.md §2.1` 对应机制类别**，注明来源页。
这样静态清单随着一次次探测**自己长全**，而不是靠谁一次性写对。

**判据**（和 `06_docs_nav.md` 一致）：把扫出的候选和现有方案比一遍，
有一个没解释过"为什么不用"的，就是盲区——补进方案或明确淘汰理由。

## 五、正反例（都是这次实测的）

**正例（真发现，已写回清单）**：
- `expandable_segments` —— 在 `reducing_memory_usage.md` 的 `## PyTorch caching allocator` 节里，
  靠**读小节名**发现，机制是"减少碎片"，不是清单里任何一类。
- `activation offloading` —— 在同页 `## Activation offloading` 节，靠读骨架发现，
  和清单里的"offload"是同机制但不同对象（激活 vs 权重），单列。

**反例（脚本式关键词抽取的噪音，别当手段）**：
- `gradient_accumulation_steps`、`local_rank`、`dataloader_pin_memory`、
  `restore_callback_states_from_checkpoint` —— 这些是配置参数名，
  不是"省显存手段"。字符串匹配会把它们全捞出来，但**没有一个是真发现**。
- 教训：**抽取不需要判断力，探测需要。** 这正是用文档（教判断）而不是脚本（做匹配）的原因。

## 六、和自测的关系

`selftest.py --task discover` 是这篇的**练习**：不给实习生清单，让它按这套动作去 `docs/` 扫，
每条说清"藏在哪 + 怎么找到 + 证据强度"。它扫出清单外的东西，就证明方法传到了。
实测 Qwen3.8-27B 能扫出 Liger 并主动否定"猜词 grep"——见 `09_real_cases.md` 案例 19 补记。

**探测 → 发现盲区 → 写回清单 → 再探测**，这就是 skill 自我生长的闭环。

## 七、只带走一句话

> **静态清单是快照，探测才是能力。**
> 不预设要找什么，从文档结构横向扫，靠判断力确认——
> 这样文档怎么改、新手段怎么冒出来，你都能找到它。
