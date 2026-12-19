# 06 · 查文档：心法五层（含源码探索）

## 目的

**这篇不给你答案，给你"怎么得到答案"。**

之前这里是「问题 → 该看哪篇」的表。那是**结果**，不是方法。
结果是会烂的：官网改组章节、改页面标题、改参数名，表就全错，
而你还以为自己在按图索骥（实测过一次：transformers 一次改组迁移了 25 页）。

心法只依赖两样东西：

- **文档的形态特征**——章节怎么切、标题怎么措辞、正文里有没有命令行参数
- **证据的分级**——谁说的话可信到什么程度

这两样比路径稳得多。所以顺序是：**先有方法 → 再跑出结果 → 结果当缓存，过期重跑**。
`references/recipes.json` 那张三库对照表就是一次跑出来的缓存，不是真理。

---

## 第一层 · 定性：你要的是哪一种"知道"

任何训练问题的答案，一定是下面四类之一。**先定性再动手**，否则会在错误的文档形态里空转。

| 类型 | 你问的是 | 答案长什么样 | 能回答它的文档 | 判断标志 |
|---|---|---|---|---|
| **A 有没有** | 支不支持 QLoRA？能不能 packing？ | 一个开关名 / 一个函数名 | 参数表、API 索引 | 有 `--xxx` 或 `xxx=` 的行 |
| **B 怎么配** | 显存不够调哪几个？长上下文怎么配？ | 一组参数 + 为什么这么配 | how-to、guide、best practice | 标题是动名词：`Reducing...` `How to...` `最佳实践` |
| **C 值多少** | 能压到多少 G？能跑多长？快几倍？ | 某个配置下的实测数字 | blog、example、FAQ | 标题带数字/模型名，正文有 GB、tok/s、x 倍 |
| **D 怎么搭** | trl 能不能配 unsloth？swift 能用 unsloth 当后端吗？ | 一句「A 的某参数可以指向 B」 | **跨库引用**（一个库名出现在另一个库的文档里） | `grep -rn "<另一个库名>" docs/<库>` 有命中 |

**D 类单独说**，因为它不能用前三类的办法找——答案不在任何一篇页面里，
在**两个库的接口处**。判断标准只有一条：**必须看到对方库的名字出现在文档里**，
不能靠「它们都是训 LoRA 的，应该能搭」这种推理。

```bash
grep -rn "unsloth" docs/trl --include=*.md | head        # → 有 unsloth_integration 页
grep -rn "from trl import" docs/unsloth --include=*.md   # → 官方示例直接用 trl
grep -rn "tuner_backend" docs/swift --include=*.md       # → 能指定 unsloth 当后端
```

三条都命中，才敢说"能组合"。命不中就是不能搭，别硬试。

**反例（我自己犯的）**：想知道「显存能压到多少」（C 类），去翻 trl 的
`Reducing Memory Usage`（B 类页面）。那篇给的是 10 个开关的清单，**一个数字都没有**。
不是那篇没用，是**拿 B 类文档回答了 C 类问题**。

**更严重的反例（用户一句话戳穿的）**：那篇问题页清单**根本不完整**。
用户随口提到 Liger-Kernel，一个能省显存 60% 的融合算子——它不在 `Reducing Memory Usage`
那 10 个开关里，而在 `SFTConfig` 的**参数签名**（`use_liger_kernel`，A 类手册）
和官网 `liger_kernel_integration` 页（D 类集成，本地没同步下来）。
本 skill 跑了好几轮实习生，把问题页当成"完整清单"，**没一个想到它**。
根因不是漏了一个包，是把「一个问题的配方页」误当成了「这个目标的全部手段」。

**补丁：问题页清单 ≠ 完整清单。** 任何"省显存/提速"的问题页都只覆盖作者写进去的开关。
有一整类手段——**换一个更省的实现**（融合算子 Liger、8-bit optimizer、FlashAttention、
padding-free）——散落在参数签名和集成页里，不在问题页。所以定完方案后，必须做一次
**清单外扫尾**（强制动作，不是可选）。

**但"扫尾"绝不等于"grep 几个词根"。** 这是第二版踩的坑：词根列表
（`liger|optim|attn|kernel|...`）本身就是**猜出来的**——你没想到 liger，列表里就没它，
grep 永远命中不了。现场实测：

> - `use_liger_kernel` 在 `sft_trainer.md` 里**只出现在 466 行那一整行签名**；
>   下面的"参数说明"章节（471-537 行）**完全没解释它**——只读参数说明也找不到。
> - 最该相关的 `04_integrations/kernels_hub.md`，`grep -i liger` 命中 **0 次**。
> - 全库 **21 个页**命中 liger，每页只有 1~2 次；入口页 `index.md` 的 Blog posts 里
>   藏着 **"🐯 Liger GRPO meets TRL"**（115 行）——这是扫入口页骨架才撞得到的信号。

**结论：Liger 不是一个"藏在某页里的答案"，是散在 21 个页边角的信号。**
任何"猜一个词去 grep"或"打开一页深读"都会漏。唯一稳的是**多手段结合、横向摊开**——
看目录、页名、骨架、签名，而不是逐字读正文（正文 1.59M tok，逐字读违背第三层规矩）。

**四种手段结合，按"发现未知 → 确认已知"排序**（前三步发现，第四步才确认）：

```bash
# ── 发现手段 1：目录类型扫描（最便宜，先做）──────────────
python scripts/docs_outline.py --dirs --type 集成
#   → trl 有 04_integrations/、unsloth 有 integrations/ ——"集成"这类目录先浮出来

# ── 发现手段 2：逐页看页名（页名本身就是信号）────────────
python scripts/docs_outline.py --toc --in 04_integrations
#   → Kernels Hub / Unsloth / DeepSpeed / PEFT / vLLM ...
#     看到 "Kernels Hub" 就知道有一整类"换 kernel 实现"的手段，无需先猜 liger

# ── 发现手段 3：入口页 / 实证页骨架（看官方主推什么）─────
python scripts/docs_outline.py --headings docs/trl/00_getting_started/index.md
#   → ## Blog posts → 里面挂着 "🐯 Liger GRPO meets TRL"
python scripts/docs_outline.py --toc --lib unsloth --in blog
#   → 带数字的实证页（500K Context / 3x Faster Packing ...）

# ── 发现手段 4：参数签名整段读（抓藏在签名里的开关）──────
python scripts/docs_outline.py --read docs/trl/02_trainers/sft_trainer.md --chunk 1
#   → 466 行那整段签名一次读到：use_liger_kernel / optim / attn_implementation ...
#     整段读，不要只 grep 你猜的那几个词

# ── 确认手段：grep 精确定位行号（前面暴露了方向之后才用）──
grep -n -E "use_liger_kernel|attn_implementation|adamw_bnb_8bit" \
  docs/trl/02_trainers/sft_trainer.md
```

**分工一句话**：`--dirs`/`--toc`/`--headings` 负责"我怎么知道我漏了"（横向摊开、撞出意外信号），
grep 负责"它到底在哪一行"（已知方向后的精确定位）。**只用 grep = 你已经在猜了。**

**扫尾的判据**：把扫出来的候选和你的方案比一遍。有一个没解释过"为什么不用"的，
就是盲区——补进方案或明确淘汰理由。**这一步是"我怎么知道我漏了"的唯一系统办法。**

**为什么抗变化**：分类依据是「答案的形态」，不是文档放在哪。库怎么改名都不影响。
而扫尾靠的是参数名里的词根（`liger`/`optim`/`kernel`），也不是路径。

---

## 第二层 · 认骨架：目录名的功能词告诉你它装什么

**先给规则，不给库名。** 任何文档站，目录名都是功能词堆出来的；功能词只有那么几十个。

| 目录名里出现这些词（英/中） | 目录类型 | 里面装什么 | 对应哪类问题 |
|---|---|---|---|
| concept / architecture / 原理 / 概念 / 架构 | 概念 | 为什么成立 | 判断可行性 |
| how-to / guide / tutorial / recipe / practice / 指南 / 教程 / 最佳实践 / 流程 | **配方** | 一个目标一篇，给一组参数 | **B 怎么配** |
| blog / case / example / benchmark / 案例 / 实战 / 战报 | **实证** | 带数字的战报 | **C 值多少** |
| reference / api / command / cli / config / 参数 / 手册 / instruction | **手册** | 开关清单，查而不读 | **A 有没有** |
| trainer / algorithm / method / 算法 / GRPO / DPO / RL | 算法 | 一个算法一篇 | 选算法 |
| model / 模型 | 对象 | 按模型组织 | 「这个模型怎么训」 |
| install / get-started / 安装 / 入门 / basic | 入口 | 最小可跑 | 第一次跑通 |
| integration / plugin / 集成 / connection | 集成 | 和外部工具怎么搭 | **D 怎么搭** |
| inference / deploy / serving / 推理 / 部署 / export | 部署 | 训练完怎么上线 | 验收 |
| troubleshoot / faq / 常见问题 / 答疑 | 答疑 | 报错对照表 | 卡住时 |

命令已经把这张表实现了（`docs_outline.py` 里的 `DIR_WORDS`）：

```bash
python scripts/docs_outline.py --dirs                 # 每个目录带类型标注，全表约 700 tok
python scripts/docs_outline.py --dirs --type 配方      # 只要配方类，219 tok
python scripts/docs_outline.py --dirs --type 实证      # 只要实证类，44 tok
```

**规则里没有一个库的名字**，所以官网把 `blog` 改成 `case-studies`、把 `how_to_guides`
改成 `guides`，规则照样命中。这是它和「结果表」的根本区别。

### 把规则跑在三库上（这是应用，不是规则本身）

```
=== trl（57 页 / 10 个目录）===
  trl/                       57  —
    00_getting_started/       4  入口
    01_conceptual_guides/     3  概念
    02_trainers/              8  算法
    03_how_to_guides/        10  配方
    04_integrations/         10  集成
    05_examples/              3  实证
    06_api/                   5  手册
    07_experimental/         14  实验

=== unsloth（202 页 / 34 个目录）===
  basics/                                43  入口
    inference-and-deployment/            14  部署
      vllm-guide/                         2  配方
  blog/                                  13  实证
  get-started/                           35  入口
    fine-tuning-llms-guide/               4  配方
    reinforcement-learning-rl-guide/     11  配方
  models/                                86  对象
    tutorials/                           37  配方
  integrations/                          14  集成

=== swift（75 页 / 10 个目录）===
  Instruction/               39  手册
  BestPractices/             20  配方
  Customization/              3  定制
  GetStarted/                 3  入口
  Megatron-SWIFT/             9  —
```

由这张表能推出三件事（**推导结果，不是背下来的结论**）：

1. **trl 的配方集中在一个目录**（`03_how_to_guides` 10 页）→ 它把"问题"当独立一章做 → 强项是**覆盖全**。
2. **unsloth 的配方散在 10 个目录**（`fine-tuning-llms-guide`、`tutorials`、各模型子目录）→ 按场景/模型组织 → 强项是**具体模型的具体做法**。
3. **swift 没有实证目录**（`--type 实证` 只命中 trl 和 unsloth）→ 这是真空不是遗漏 → **要数字只能去别的库找**；但 `Instruction` 是手册类，**A 类问题（有没有）查它最快**。

### 判读会错，抽一页验证

目录类型是**启发式**，会错。花 100 tok 确认：

```bash
python scripts/docs_outline.py --toc --in 03_how_to_guides
#  标题是"一个问题一篇" → 判读成立
#  全是 SFT/DPO/GRPO 这种算法名 → 判错了，回去看 --dirs 全表
```

**实测局限（别当万能）**：我试过用"标题词性"（动名词占比、带数字占比）自动判类型，
结果**对中文库完全失效**——swift 全库动名词 0%、带数字 0%，因为中文标题不写 `-ing`。
所以：**目录名的功能词可用（中英都覆盖），标题措辞只能当辅助**。

---

## 第三层 · 渐进读：文件夹 → 页 → 节 → 正文块

**人类看文档不是"打开一篇读到底"，是逐层收窄。** 四层阶梯，每层都先看代价再决定要不要展开。

| 层 | 看什么 | 命令 | 实测代价（三库全量） |
|---|---|---|---|
| **L0 文件夹结构** | 有哪些目录、各装几页（**页数含子目录**） | `--dirs` | **57 行，约 720 tok** |
| **L1 页面清单** | 某目录下有哪些页 | `--toc --in <目录>` 或 `--lib X --depth 2` | 全量 358 行 ≈ 7.0k；单库 874 tok |
| **L2 页内标题** | 这页分几节 | `--headings <页>` | 全量到 `##` 19.6k / `###` 43k / `####` 58k |
| **L3 正文** | 具体段落 | `--read <页>` | 全量 **1.59M tok**，必须分块 |

**关键判断：文件夹结构便宜到可以无脑一次给全（约 720 tok），页内标题层级才贵（到 `####` 是 58k），正文绝对不能整库读（1.59M）。**

所以默认动作是：`--dirs` 一次拿全 → 挑 1~2 个目录 → `--toc --in` 看页 → `--headings` 看节 → `--read` 读正文块。
**不要一上来就 `--toc --level h4`**：58k tok 换来的只是"所有页的所有小节标题"，而你真正需要的只有 2~3 页。

### L3 的规则：正文按 10k 分块，小页一次读完

这是硬性操作规则，不是建议：

| 情况 | 动作 |
|---|---|
| 整页 ≤ 10k tok | **一次读完**，别分块（分块反而丢上下文） |
| 整页 > 10k tok | 读第 1 块 → 判断够不够 → 不够再读第 2 块，**不要一次要全部** |

`--read` 已经按这个规则实现了：

```bash
python scripts/docs_outline.py --read docs/swift/Instruction/Command-line-parameters.md
#  985 行 ≈ 30,344 tok | 预算 10,000/块 | 共 4 块
#  [第 1/4 块] 行 1-236 ≈ 8,689 tok
#  ...
#  下一块：--read ... --chunk 2

python scripts/docs_outline.py --read docs/trl/03_how_to_guides/use_model.md
#  60 行 ≈ 608 tok | 预算 10,000 → 整篇一次读完
```

切点会回退到空行或标题行，不会把句子劈开。`--budget 3000` 可以改预算。

**实测参考**：334 页里 98 页超过 20k 字符；最长的 `swift/Supported-models-and-datasets.md`
是 83k tok（5 个标题、一张巨表），这种页面**绝对不要整篇读**，先 `--headings` 看它只有 5 节，
再用 `grep -n` 直接定位模型名。

### 页 → 节 → 行：骨架定节，grep 定行

**骨架回答「去哪一节」，grep 回答「哪一行」。** 两级都要，别跳。

| 层级 | 手段 | 能到多细 | 什么时候停 |
|---|---|---|---|
| 页 → 节 | `--headings`（打到 `####`，4 级） | 能定位到「Tuner参数 / 量化参数 / Gradient checkpointing」这一级 | 节内只有几段 → 直接读节 |
| 节 → 行 | `grep -n` | 精确到行号和参数名 | 节内有几十条参数/几十段 → 必须 grep |

**什么情况可以直接读节**：`##` 在 5~15 个，每节几十行，一节就是一个独立概念。
**什么情况必须再 grep**：某一节内部还有几十个条目（典型是参数表），标题不会告诉你哪个参数在哪行。

**真实对照（同一天实测）**：

```
# 一节一个开关：trl 省显存页 —— 10 个 ##，读骨架就能挑节
     1  # Reducing Memory Usage
    11    ## Truncation
    52    ## Packing
    90    ## PEFT for parameter-efficient fine-tuning
   116    ## Padding-free
   137    ## Activation offloading
   171    ## PyTorch caching allocator
   227    ## Gradient checkpointing

# 一节一招：unsloth 500K 页 —— 3 个 ###，读骨架就知道它用了哪三招
    23      ### 📐 Unsloth Loss Refactoring: Chunk & Fuse
    40      ### 🏁 Unsloth Gradient Checkpointing Enhancements
    78      ### 🔓 Tiled MLP: Unlocking 500K+

# 节内还有几十条：swift 命令行参数 —— ## 只有 5 个大区，但 ### 层是可用的
    10  ## 基本参数
    34    ### 模型参数   59 ### 数据参数   103 ### 模板参数
   162    ### 量化参数  316 ### Tuner参数  445 ### vLLM参数
   505  ## 集成参数    845 ## 特定模型参数   964 ## 其他环境变量
```

swift 那张表**读 `--headings` 是有用的**——它能告诉你去 `### 量化参数`（162 行）或
`### Tuner参数 → #### LoRA`（337 行）。但到了那节内部，几十个参数混在一起，
标题不再给你信息，**这时才必须按参数名 grep**：

```bash
python scripts/docs_outline.py --headings docs/swift/Instruction/Command-line-parameters.md
#  → 先收敛到 ### 量化参数 / ### Tuner参数 → #### LoRA

grep -n -E -- "--(tuner_type|quant_bits|gradient_checkpointing|packing)\b" \
  docs/swift/Instruction/Command-line-parameters.md
#  → 再精确到行：--tuner_type 在 410，--quant_bits 在 411
```

**所以"骨架太粗"不是跳过骨架，是骨架只到节、不到行。** 跳过骨架直接 grep 全文件，
在 1000 行里搜一个词会命中一堆无关位置（`packing` 在这张表里 9 处）。

### 辅助判断：标题的措辞（只对英文可靠）

进到页这一层，标题措辞还能再帮你一次。**但这只是辅助，不能当规则用**——实测对中文库失效。

| 措辞 | 页面类型 | 它给你什么 | 真实例子 |
|---|---|---|---|
| 名词短语 | **对象页** | 这个对象的写法 / 它存在 | `SFT`、`DeepSpeed`、`PEFT`、`命令行参数` |
| 动名词 / 动词短语 | **问题页** | 解决某问题的**配方**（一组参数 + 理由） | `Reducing Memory Usage`、`Speeding Up Training`、`Distributing Training` |
| 带数字 / 模型名 / 极限词 | **实证页** | **那个配置**下做到的**数字** | `Training Beyond 1M Tokens`、`500K Context Length`、`3x Faster ... Packing` |

中文文档不这么写标题（swift 那批是「快速训练VL模型」「多模态GRPO完整实验流程」），
所以中文要走**词义**：`快速/如何/指南/流程/最佳实践` → 配方；`实测/战报/跑通` → 实证。

**三种页面不能互相替代**，这是最容易犯的错：

- 只有对象页 → 知道开关存在，不知道怎么组合 ❌
- 只有问题页 → 知道配方，不知道能压到多少 ❌
- 只有实证页 → 知道别人做到了，不知道怎么在自己模型上复现 ❌

### 两种搜索，分工不同

| 手段 | 搜什么 | 什么时候用 | 命令 |
|---|---|---|---|
| `--search` | **元数据**（标题 / 路径 / 章节名） | 找**页**：不知道翻哪篇 | `docs_outline.py --search memory --lib trl --in how_to_guides` |
| `grep -rn` | **正文**（每一行） | 找**节 / 参数**：已定位到页，找具体段落 | `grep -n -i "gradient checkpointing" <file>` |

`--search` 只索引标题，**搜不到参数名**（参数名在正文里）。
`grep -rn` 在 334 页里搜一个词会命中几十处，**噪音盖住信号**。
所以：先 `--search` 缩到 1~3 页，再 `grep` 定到节。`--in` 可以先把范围锁在某一章。

---

## 第四层 · 证据分级：这段话能信几分

同一个问题，三类文档给三种强度的话。混着信就会翻车。

| 来源 | 它**保证**什么 | 它**不保证**什么 | 强度 |
|---|---|---|---|
| 参数表 / API 里有一行 | 这个开关**存在** | 有效、对你的模型有效、能和别的共存 | ★★ |
| 问题页说「推荐这样做」 | 作者的**经验配方** | 在你的卡上成立、当前版本还是这样 | ★★★ |
| 实证页给出数字 | 在**那个模型 + 那个卡 + 那个版本**下有效 | 换条件还成立 | ★★★★ |
| **本机 smoke test** | 在你的环境里成立 | 换个 batch size 还成立 | ★★★★★ |

结论链永远是：

```
参数表给候选  →  问题页给配方  →  实证页给预期  →  本机 smoke test 给结论
   有什么          怎么配           能到多少           我这能不能行
```

**前三个都是「读来的」，只有最后一个算「知道的」。**
`04_train.md` 要求 smoke test 五项全过才开全量，就是为了补上最后这一格。

---

## 第五层 · 进源码：文档指路，源码看参数（★ 用户强调）

**看源码不是毫无章法地翻。** 顺序永远是：

```
文档里看到线索 → 顺着线索定位到源码位置 → 只看那个地方，看它有哪些参数、怎么处理
```

**先有文档线索，才进源码；没有线索就不进。** 上来就 `grep -r` 全库、或打开
`sft_trainer.py` 从头翻 3000 行，都是把源码当文档读——那是最低效的做法。
源码是**回答具体问题的最后一步**，不是独立的信息源。

### 前提：版本必须对得上

源码和文档版本不一致，后面全白做。先看文档 URL 里的版本号
（如 `/docs/trl/v1.18.0/`），再核本机装的版本：

```bash
python -c "import trl; print(trl.__version__, trl.__file__)"
# 实测本机 = 1.18.0，与文档 v1.18.0 一致 → 才能往下走
```

版本不同就停：要么同步对应版本的文档，要么明确"我在看 vX 的源码，文档是 vY，可能有出入"。

### 四步（每步都由上一步指路）

用一次真实例子走完（TRL 的 fused LM head 省显存手段）：

**第 1 步 · 文档给坐标。** 文档的 API 页在类/方法下面带 `Source` 链接，
**自带行号**：`[Source](https://github.com/.../trl/trainer/sft_trainer.py#L517)`。
这就是入口——不用猜源码在哪个文件。同时记下文档里的**参数名**
（如 `use_liger_kernel`、`model_init_kwargs`）——这是进源码要找的关键字。

**第 2 步 · 参数名 → 源码定位。**
```bash
grep -n 'use_liger_kernel' trainer/sft_trainer.py trainer/base_config.py
```
拿到行号（实测：`sft_trainer.py:1175`、`base_config.py:87`）。**只看这几行附近，不通读全文。**

**第 3 步 · 读那段，看它调用了什么。**
源码 `sft_trainer.py:1175` 附近说：`use_liger_kernel=True` 已 deprecated，
改用 `model_init_kwargs={"use_kernels": True}`；接着 1192 行调用 `add_fused_lm_head(...)`。
**这个函数名就是下一站的线索。**

**第 4 步 · 顺线索找到定义，看参数。**
```bash
grep -rn 'def add_fused_lm_head' .    # → utils.py:1583
sed -n '1583,1640p' trainer/utils.py  # 只读这一段
```
看到完整签名和参数说明：
```python
def add_fused_lm_head(
    model,
    temperature: float = 1.0,
    cast_lm_head_to_fp32: bool = False,
    outputs: tuple[str, ...] = ("log_probs",),
) -> None:
```
以及 `outputs` 可选 `"log_probs" / "entropy" / "log_sum_sq_probs" / "mean_logits" / "is_top1"`，
"extra field costs a little on every call"——**这些是文档 API 页里查不到的，只有源码里有。**

### 为什么这么走

- **文档给的是"what"（有什么开关）和行号坐标**，源码给的是"how"（内部怎么实现、参数怎么被处理）
- **文档可能滞后或不全**（release notes 没同步、参数说明不解释某个开关），源码是当前版本的最终事实
- **但源码不能当入口**：没有文档线索，你不知道该看哪个文件的哪一段，只能瞎翻
- 这一层正好补上第四层的空缺：证据分级里"本机 smoke test ★★★★★"之前，
  **源码是比 API 文档更强的一级**——它保证"当前版本的代码真的是这么写的"

### 反面（别这么干）

- ❌ 上来 `grep -r "fused" .` 扫整个库，被 __pycache__ 和几十个无关命中淹没
- ❌ 打开 `sft_trainer.py` 从第一行往下读
- ❌ 文档还没看，就凭"我记得 trl 有个 fused head"去找
- ✅ 正解：文档拿坐标和参数名 → 源码精确定位 → 只读那一段 → 顺着调用再走一站

**一句话**：**文档是地图，源码是现场。先看地图标了哪，再去现场挖，别到了现场乱挖。**

---

## 兜底：三层退让

| 情况 | 说明什么 | 退到哪 |
|---|---|---|
| **问题页没有** | 这个库不把它当独立问题 | 去**对象页的组合**里找。例：swift 没有「省显存」专页，因为它 = `--tuner_type` + `--quant_bits` + `--gradient_checkpointing` 的组合 |
| **参数表没有** | 能力不原生支持，或要外挂 | 去**集成**类目录（`integration` / `plugin` / `集成`）。例：trl 的 DeepSpeed 不在参数表，而在 `04_integrations/deepspeed_integration.md` |
| **三库都没有** | 这是**真空地带** | 自己做实验，结论写回 `09_real_cases.md`。不许拿「文档没写」当「做不到」 |

---

## 完整演绎：一个真实问题走完前四层

> 下面这个演绎走到第四层（证据分级 → 下结论）为止；第五层"源码探索"已在上文独立章节用
> fused LM head 的真实例子走完，不重复。两层不冲突：演绎练的是"从文档到结论"，
> 第五层练的是"结论涉及内部实现时，去源码看参数"。

**问题**：「显存不够，想把显存压下来。」

### 第 1 层 · 定性

拆成两问：**怎么配**（B）+ **能压到多少**（C）。B 和 C 都要——
这一步就决定了「三库都要看」不是客套。

### 第 2 层 · 认骨架 → 定目录

问题「显存不够」= **B 类（怎么配）+ C 类（能到多少）**，所以只需要两类目录：配方 + 实证。
（这个判断来自第一层的定性，不是来自"我知道哪篇"。）

```bash
python scripts/docs_outline.py --dirs --type 配方     # 219 tok
python scripts/docs_outline.py --dirs --type 实证     # 44 tok
```

真实输出：

```
=== trl（57 页 / 10 个目录，只看「配方」）===
    03_how_to_guides/    10  配方

=== unsloth（202 页 / 34 个目录，只看「配方」）===
      fine-tuning-llms-guide/                 4  配方
      tutorials/                             37  配方
      ...（共 10 条）

=== swift（75 页 / 10 个目录，只看「配方」）===
    BestPractices/         20  配方

=== trl（...只看「实证」）===
    05_examples/     3  实证

=== unsloth（...只看「实证」）===
    blog/    13  实证
```

**swift 在「实证」那一步没有输出**——它没有实证类目录。这是读出来的事实，不是猜测。

候选目录就这几行，**整个过程没读一行正文**。

### 第 3 层 · 渐进读：页 → 节 → 正文块

#### 3.1 先看目录下有哪些页（`--toc --in`）

```bash
python scripts/docs_outline.py --toc --lib trl --in how_to_guides
#  →  Reducing Memory Usage / Speeding Up Training / Distributing Training /
#     Training Beyond 1M Tokens / Using Trained Models ...
#     10 篇里 6 篇是动名词 → 整章是「问题导向」，判断成立

python scripts/docs_outline.py --toc --lib unsloth --in blog
#  →  3x Faster ... Packing / 500K Context Length / QAT ...
#     13 篇里 3 篇带数字 → 实证章，判断成立
```

#### 3.2 再看选中页的标题骨架（`--headings`）

**trl 那篇骨架够细，读骨架就能挑节：**

```bash
python scripts/docs_outline.py --headings docs/trl/03_how_to_guides/reducing_memory_usage.md
#  →  10 个 ##，每个是一个开关：Truncation / Packing / PEFT / Padding-free /
#     Activation offloading / PyTorch caching allocator / Gradient checkpointing ...
```

**结论**：一张**开关清单**，价值在「全」，不在「深」。
**但它不全**——实测：Liger（`use_liger_kernel`）、8-bit optimizer（`optim` 取值）、
FlashAttention（`attn_implementation`）都不在这 10 节里，而在参数签名和集成页。
**所以"读骨架挑节"只完成了一半，另一半是上面第一层的"清单外扫尾"。别跳过。**
**这页只有 3,121 tok，所以下一步直接整篇读，不用分块。**

#### 3.3 读正文：小页整篇，大页分块

```bash
python scripts/docs_outline.py --read docs/trl/03_how_to_guides/reducing_memory_usage.md
#  255 行 ≈ 3,121 tok | 预算 10,000 → 整篇一次读完      ← 便宜，一次吃掉
```

```bash
python scripts/docs_outline.py --read docs/swift/Instruction/Command-line-parameters.md
#  985 行 ≈ 30,344 tok | 预算 10,000/块 | 共 4 块
#  [第 1/4 块] 行 1-236 ≈ 8,689 tok                    ← 贵，先只读第 1 块
#  下一块：--read ... --chunk 2
```

**这就是"按预算读"的实际手感**：同样是"看一篇文档"，一篇 3k 一次吃完，
一篇 30k 先吃 1/4，读完再判断要不要继续。**不要因为"文档才 30k"就整篇拉进来。**


**unsloth**：骨架够细，但它给的不是清单而是**招式**。

```bash
python scripts/docs_outline.py --headings docs/unsloth/blog/500k-context-length-fine-tuning.md
#  →  Loss Refactoring: Chunk & Fuse / Gradient Checkpointing Enhancements / Tiled MLP
```

**结论**：三招组合把上下文推到 500K。价值在「上限参照」，但**只对那个模型和卡成立**。

**swift**：骨架只到「哪一类参数」，具体哪个参数要 grep。

```bash
python scripts/docs_outline.py --headings docs/swift/Instruction/Command-line-parameters.md
#  →  ### 量化参数 (162) / ### Tuner参数 (316) → #### LoRA (337)
#     骨架到此为止：知道去「量化参数」或「Tuner参数 → LoRA」，但不知道具体参数名

grep -n -E -- "--(tuner_type|quant_bits|gradient_checkpointing|packing|max_length)\b" \
  docs/swift/Instruction/Command-line-parameters.md
#  →  410: --tuner_type full/lora
#     411: --quant_bits 4
```

**结论**：`--tuner_type` 一个参数切档、`--quant_bits 4` 一个参数开 4bit。
价值在「改动成本最低」——但**必须先靠骨架收敛到节，否则 grep 全文件会命中一堆无关行**。

### 第 4 层 · 证据分级 → 下结论

| 库 | 拿到什么 | 强度 | 在方案里的角色 |
|---|---|---|---|
| trl | 10 个开关的清单（**不完整**） | ★★★ 问题页 | **开个头**：列出作者写进去的杠杆，别当成全部 |
| trl | 集成目录页名 + 入口页骨架 + 参数签名 | ★★ 手册/集成 | **扫尾**：目录/页名/骨架撞方向，签名整段读抓隐藏开关，grep 只定位行号 |
| unsloth | 三招到 500K 的具体做法 | ★★★★ 实证页 | **定上限**：知道这类模型能到什么程度 |
| swift | 一个参数切训练模式 | ★★ 参数表 | **降成本**：能改参数的别改代码 |

**这才是「三库都要看」的真正理由**：不是三家都读一遍，是**四类证据互补**——
问题页列常见杠杆、目录/页名/骨架/签名补隐藏开关、实证给上限参照、参数表给最低成本路径。
**缺"清单外扫尾"这一类，方案就有盲区**（实测教训：Liger 散在 21 个页边角，
单一 grep 或单页深读都漏）。

> **给维护者的话**：本表第一版写的是「trl 10 个开关的完整清单 / 保证不漏」——假断言，已删。
> 第二版改成"grep 参数签名扫尾"——还是假断言：词根列表靠猜，没猜到的词永远漏。
> 现在是第三版：**发现靠横向扫结构（目录→页名→骨架→签名整段读），确认靠 grep 定位行号**。
> 任何"完整/保证不漏/全部"这类措辞，以及任何"只靠某一种搜索"的暗示，都要当bug查。

而这个结论**不依赖任何写死的路径**。明天官网把 `reducing_memory_usage.md` 改名，
第四层的判断照样成立，只是第 3 层要重新 `--search memory` 一次。

---

## 抗变化对照表

| 层 | 会不会烂 | 烂了怎么修 |
|---|---|---|
| 心法四层 | **不会**。依赖答案形态和设计哲学 | — |
| **目录名的功能词 → 类型** 的映射 | **基本不会**。`guide/blog/api/参数` 这些词任何文档站都要用 | 真的没了就补一个词进 `DIR_WORDS`（一个词，不是一条路径） |
| 库的切法（正交/旅程/CLI-first） | 很少。改切法等于重做文档站 | 重看 `--dirs`，重新判类型 |
| 目录名 | 偶尔（改名、合并） | `--dirs` 看新名，按功能词重判；判不出会标 `—` |
| 页面标题 | 会 | `--search <关键词>` 重找；`recipes.json` 会标 `MISS` 并 exit 1 |
| 页面路径 | 会（实测 transformers 一次迁移 25 页） | **从不记路径**，只记标题和章 |
| 参数名 | 会（版本升级） | 以本地 `docs/` 版本为准，`grep` 参数表核实 |
| **行号**（`### 量化参数 (162)` 里的 162） | **每次同步都可能变** | **只当临时辅助**，锚永远用节名/参数名，不用行号 |
| 具体数字 | 会（模型/卡/版本变了） | 数字只当参照，结论永远由本机 smoke test 给 |

**维护成本最低的是第二行**：官网改一百次目录名，只要还叫 `guide`/`blog`/`api`，
规则就不需要动。这是"给规则不给答案"带来的直接好处——
**要改的是一个词表，不是一张映射表**。

**唯一需要维护的文件是 `references/recipes.json`**，且它自带哨兵：
任何一条 `match` 找不到页面就打印 `MISS` 并 `exit 1`。
看到 MISS 不代表心法失效，只代表**缓存过期**——按心法重跑一遍、改掉 `match` 就行。

---

## 同义词表（换了词还搜不到，再怀疑文档）

`--search` 只匹配标题和路径，所以关键是**用官方的叫法**，不是你的叫法。

| 你想说的 | 文档里的词 |
|---|---|
| 显存不够 / OOM | `memory` `gradient checkpointing` `QLoRA` `4bit` `offload` `quantization` |
| 上下文拉长 | `context length` `sequence length` `packing` `rope` `long context` |
| 数据怎么摆 | `dataset` `formats` `conversational` `chat template` `template` |
| LoRA 参数 | `LoRA` `rank` `alpha` `target_modules` `hyperparameters` |
| 多卡 | `deepspeed` `zero` `fsdp` `ddp` `distributing` `multi-gpu` |
| 训练慢 | `speeding up` `packing` `throughput` `kernels` |
| 评测 | `evaluation` `eval` `benchmark` `metrics` `评测` |
| 部署 | `vllm` `inference` `deployment` `merge` `export` `推理` |
| 国产卡 | `NPU` `Ascend` `昇腾` `MUSA` `Metax` `AMD` |

命中 0 条时：换同义词 → 还不行就 `sync_docs.py --only <lib>` 重同步（可能官网新增了页）。

---

## 四条禁令

1. **不许把整篇文档读进上下文**。334 页，读完也记不住，还挤掉真正要用的。
2. **不许凭记忆写参数名**。以 `docs/` 里当前版本为准。
   实测教训（都是我犯的）：

   | 我写的 | 文档里的真实名 | 全库出现次数（实测） |
   |---|---|---|
   | `swift --train_type` | `--tuner_type` | 0 次 vs 53 次 |
   | `swift --quantization_bit` | `--quant_bits` | 0 次 vs 2 次 |

   同一件事，四个库四个叫法：trl 用 `load_in_4bit`，swift 用 `--quant_bits`，
   unsloth 用 `load_in_4bit`，bnb 配置里叫 `bnb_4bit_quant_type`。
   **凭"我觉得应该叫这个"写参数，运行时全是 `unrecognized arguments`。**
3. **不许把文档示例当本机可跑**。示例假设的卡数、版本、数据都和你不一样。
4. **不许用「文档说支持」当验证结论**。实例：`AutoModelForCausalLM` 加载多模态模型
   **不报错**，但静默丢掉视觉塔（2.21B → 1.88B）。

---

## 文档更新了怎么办

```bash
python <skill>/scripts/sync_docs.py                  # 三库增量，只下变化的页（1~3 分钟）
python <skill>/scripts/sync_docs.py --only unsloth   # 只同步一个库
python <skill>/scripts/docs_outline.py --recipes     # 跑一次，看有没有 MISS
```

索引每次按官网清单现算，所以**章节改名、页面增删都不需要改心法**。
`--recipes` 出 `MISS` 就说明缓存过期了：按上面四层重跑一遍，把新标题填回 `recipes.json`。

### 但"索引没烂"不等于"结论没烂"

文档变化分三层，**只有前两层会报错**：

| 层 | 表现 | 谁会发现 | 心法管不管用 |
|---|---|---|---|
| 索引层 | 页面增删、目录改名 | `--recipes` 出 `MISS` | 管用，重跑一次 |
| 口径层 | 参数/字段改名 | 运行时报 `unrecognized arguments` / `KeyError` | 管用，grep 概念词 |
| **结论层** | **说法变了**（"QLoRA 省 70%"在你的模型上其实是 29.5%） | **只有实测** | **心法管不了**，必须测 |

第三层最危险：**它不报错，只是悄悄地错**。你按文档的 70% 去做显存预算，实际只省 29.5%，
预留空间差了 40%——等到全量训练 OOM 时，已经过去一天了。

所以「文档变了怎么办」的完整答案是两句话：

```
索引变了   → 按心法重跑（这篇讲的全部内容）
结论变了   → 用你自己的度量做回归（10_measure.md 第三节）
```

**存一组基线数字**（s/step、峰值显存、探针分，附上当时的文档同步日期）。
库版本升级、驱动更新、重同步文档之后，跑一次 smoke test 对比：

```
同一配置，速度或显存变化 > 15%  → 有东西变了，查清再继续
同一配置，loss 曲线形状明显不同  → 训练逻辑变了，不是随机波动
```

**心法让你永远找得到那一页；度量让你知道那一页说的还算不算数。**
两者缺一个，都会在文档更新时踩坑。
