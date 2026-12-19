# 16 · 用参数前先验一下它还活着（版本核验，第 5 步必做）

> **这篇管什么**：写训练脚本时，怎么发现"这个参数已经 deprecated / 改名 / 被内置取代"——
> 不靠记答案，靠一个每次都能跑的动作。
> **前提**：读过 `06_docs_nav.md` 第五层（文档指路 → 源码看参数）。
> **读完你能做到**：换个版本，不用别人告诉你，自己就查出"老写法过时了、该用新写法"。

## 一、为什么需要这个动作（这次的真实教训）

skill 的 `04_train.md` 曾写"开 `use_liger_kernel=True` 一行省显存"。
本机 trl 1.18.0 源码里它**已经 deprecated**：

```python
# sft_trainer.py:1175-1188 实测
if args.use_liger_kernel:
    warnings.warn("`use_liger_kernel=True` is deprecated and will be removed in v2.0.0. "
                  "Use ... `model_init_kwargs={'use_kernels': True}`.", FutureWarning)
    if liger_kernel_config.get("fused_linear_cross_entropy"):
        raise ValueError(...)   # 显式开会直接报错
```

**关键问题不是"答案写错了"，是"skill 没有能力自己发现答案过期"。**
如果我只是把文档里的 `use_liger_kernel` 手改成 `use_kernels`，那是从背一个答案换成背另一个答案——
下个版本再改名，又得手改一次。**这违背了整个 skill 的原则：给方法，不给答案。**

所以正确的修法是补一个**动作**：任何参数，用之前先验一下它在这个版本还有效。

## 二、这类变化，现有的检查抓不到

`10_measure.md` 的"文档变了怎么发现"表覆盖两类：运行时报错（参数改名）、实测数字失效。
但 deprecated 是**第三类**，两头都不沾：

| 变化类型 | 表里有吗 | 会不会报错 | 这次的例子 |
|---|---|---|---|
| 页面增删改名（索引层） | ✅ | 会（MISS） | 目录重组 |
| 参数改名（口径层） | ✅ | 会（unrecognized arguments） | `--train_type`→`--tuner_type` |
| 实测数字失效（结论层） | ✅ | 不报错，但改结果 | QLoRA 70%→29.5% |
| **参数 deprecated 但还能跑** | ❌ **缺这类** | **不报错、不改结果，只是悄悄过期** | `use_liger_kernel` |

它不报错（带了还能用）、不改当下结果（vs 不用它，loss 一样），所以 smoke test 和启动都发现不了。
**只有主动去源码看警告才知道。** 这就是要补这个动作的原因。

## 三、核验动作（写参数前，四步）

用 `06_docs_nav.md` 第五层的源码探索法，目标是**判断这个参数当前还有效吗**：

**第 1 步 · 确认版本对齐**。文档 URL 的版本号 vs `python -c "import 库; print(库.__version__)"`。
不对就停，别拿 vX 源码判断 vY 文档。

**第 2 步 · 参数名 → 源码定位**（文档给的关键字）：
```bash
grep -rn "use_liger_kernel" <site-packages>/trl/trainer/ --include=*.py
```

**第 3 步 · 看它的定义处和处理处，找废弃信号**。四处都要看：
- **定义处**的 docstring / `metadata={"help": ...}` 里有没有 `deprecated` / `will be removed in`
- **处理处**有没有 `warnings.warn(..., FutureWarning)` —— 这是最硬的证据
- 有没有 `raise ValueError` 的约束（某些组合已不允许）
- 如果写着 deprecated，**紧跟的那句就是替代方案**（这次是 `model_init_kwargs={"use_kernels": True}`）

**第 4 步 · 判断三种结论**：
| 源码里看到 | 结论 | 怎么做 |
|---|---|---|
| 定义干净，无警告 | 有效 | 正常用 |
| `deprecated` / `FutureWarning`，但有替代 | 过期但能跑 | **用替代写法**；原写法留作兼容，不写进新脚本 |
| `raise` / 已删除 | 失效 | 必须换；照替代方案改 |
| **能力已被内置**（如 fused head 默认开） | 连替代都不用 | 直接用原生，把这个参数整个去掉 |

最后一行最容易漏：**有时正确答案不是"换个参数"，而是"这个参数根本不需要了"**——
`use_liger_kernel` 的省显存收益已被默认集成的 fused head 取代，新脚本里就不该出现它。

## 四、什么时候必须做这个核验

不是每个参数都查（太慢），只查**高风险**的：

| 参数类型 | 例子 | 要不要查 |
|---|---|---|
| 版本敏感的能力开关 | `use_liger_kernel`、`attn_implementation`、`packing` | ✅ 每次查 |
| 第三方插件/集成相关的参数 | liger、flash-attn、deepspeed 相关 | ✅ 每次查 |
| 稳定的核心参数 | `learning_rate`、`num_train_epochs`、`lora_r` | ❌ 不用，语义多年不变 |
| 你从旧脚本/旧笔记抄来的参数 | 任何"我记得这么写"的 | ✅ 查，这类最容易过期 |

**判断口诀**：**越"新"越"借"的参数越要查**——新能力变化快，借自别库的集成最容易被上游内置掉。
老牌核心参数不用查。

## 五、查到了之后：不写死答案，写进产出物

查到 `use_liger_kernel` deprecated 后，**不要**只是把 `04_train.md` 的参数名改掉（那是背新答案）。
正确做法两步：

1. **当前这次**：按替代方案写脚本（`use_kernels` 或干脆去掉），并在 `02_training_plan.md`
   记一句依据："`use_liger_kernel` 在本机 trl 1.18.0 已 deprecated（源码 sft_trainer.py:1175），
   改用内置 fused head"。
2. **让下次也能发现**：把"这个参数要查"记进 `15_probe.md` 的高风险清单（如果适用），
   而不是把答案抄进正文——**正文一抄就又会过期**。

## 六、只带走一句话

> **参数不是背下来的，是用之前验一下的。**
> 版本对齐 → 源码定位 → 找 deprecated 警告 → 判断"换参数 / 去掉参数 / 有效"。
> 这样文档怎么改、参数怎么弃用，你都能当场发现，不用等谁把答案更新给你。
