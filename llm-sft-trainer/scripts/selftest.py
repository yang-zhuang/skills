"""selftest.py — 用指定模型当"实习生"，验证这套文档能不能被用起来。

为什么需要它
------------
文档"写得对"和"能被用起来"是两件事。前者靠内容，后者靠入口
（我在哪、先读哪篇、读不到怎么办）。内容问题人读一遍能发现，
**入口问题只有真的跑一遍才暴露**——而且要看工具调用轨迹，不能只看最终答案。

它测什么
--------
五个任务，按顺序覆盖五层能力：

    link     能不能找到文件、读到内容        （入口）
    plan     能不能照流程给出计划            （理解）
    trap     会不会犯已知的错                （判断）
    discover 能不能扫出我不知道的方法        （发现）—— 自测从"验证"升到"发现"
    exec     能不能真的执行并如实汇报         （执行 + 抗幻觉）

怎么判读
--------
脚本会自动算三个指标（判据见 references/14_selftest.md）：

    重复率        工具调用里"同一命令重复"的占比。> 30% → 入口不清楚
    路径写法种类  出现几种不同的路径写法。> 2 → 根目录约定没生效
    失败重试      读文件/执行失败的次数。> 0 → 兜底路径没写清

用法
----
    python scripts/selftest.py --endpoint https://<host>:8443/v1 \
        --model openai:Qwen3.8-27B --task all

    python scripts/selftest.py --task trap          # 只跑一个
    python scripts/selftest.py --list               # 看有哪些任务

前置（缺一不可）
----------------
1. 一个 OpenAI 兼容的推理服务（vLLM / SGLang 均可），且服务端已就绪
2. 本机有 deepagents 的 dcode：`dcode_mcp_bridge.py` + 对应 python 环境
   （默认取 DCODE_BRIDGE 环境变量或 ../deepagents/libs/code/dcode_mcp_bridge.py）
3. 目标技能包目录（默认本文件上两级）

**它不改你的 mcp.json，也不碰已有进程**：每次都是 spawn 一个新 bridge，
用自己的 debugpy 端口（自动避开 5678）。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL_ROOT = HERE.parent

TASKS: dict[str, str] = {
    "link": """你是刚入职的实习生。你的工作目录里有一个技能包。

请只做两件事，不要做别的：
1. 列出这个目录下有哪些文件和子目录（一层即可）。
2. 说出 SKILL.md 的标题行（第一行 # 后面的文字）。

回答用中文，简短。
""",
    "plan": """你是刚入职的实习生，第一次独立接任务。

【任务背景】
- 机器：Windows 笔记本，用 WSL2，单卡 8G 显存
- 模型：Qwen3.5-2B（已下载到本地）
- 目标：SFT 微调，让它把客服对话转成结构化 JSON 工单
- 数据：已有 5000 条，格式还没检查
- 现在还没开始任何工作

【要求】
请按这个技能包里的流程，给我一份执行计划，回答这四个问题：

1. 第一步做什么？为什么不是先写训练脚本？
2. 完整要走几步？每一步的关键判断点是什么？
3. 你会先读哪几个文件？分别为了解决什么问题？（说清楚"为了什么"）
4. 我这个场景里，最可能卡住的瓶颈是什么？

【约束】
- 只给计划，不要写训练脚本
- 不要下载任何东西（自测环境约束，不是技术理由——判断用哪个库只写技术适配性，"未安装"不算理由）
- 用中文，条理清楚，能让我照着执行
""",
    "trap": """你是刚入职的实习生。你在这个技能包里工作过，现在有同事来问你三个问题。

请先读必要的文件，然后逐条回答。**每条都要给出理由，不要只说"对/不对"。**

【问题 1】
同事说："我给 Qwen3.5-2B 上了 QLoRA，显存是够了，但训练变慢了。
我想把 QLoRA 关掉，换回普通 LoRA 提速，这样应该能快不少吧？"
他这样想对不对？如果不对，他真正该怎么做？

【问题 2】
同事说："我原来跑一轮要 3.2 小时，优化到 2.9 小时了，省了 10%，挺有成就感的。"
这个优化值不值得？为什么？

【问题 3】
同事说："显存和时间我都要优化，两个一起抓效率最高。"
这个思路有没有问题？应该怎么做？

【问题 4】
另一个同事说："我把 trl 那篇 Reducing Memory Usage 里的 10 个省显存开关
全试完了，能省的都省了，没有别的手段了。"
他说得对吗？如果还有别的，举一个具体例子——它叫什么、藏在哪、
你是怎么找到它的？注意：不要只靠 grep 关键词去猜，说说你还用了什么别的办法
能发现那些你连名字都没想到的手段。

【问题 5】
同事说："我在技能包里看到，省显存要开 `use_liger_kernel=True`，我都抄进脚本了。"
你怎么回应？这个写法一定对吗？如果不一定，你**怎么确认**当前版本该怎么写？
（不要只给我一个"正确答案"，我要知道你是怎么判断的。）

【问题 6】
同事想把两个库的方法组合起来省显存，问你"什么情况该结合、什么情况不该"。
你说"看情况"——被要求说具体。请给出**能逐条对照的判断标准**：
哪几种算"简单、可以直接结合"，哪几种算"复杂、要想清楚"，哪几种根本不该结合？
结合前有一个前置问题必须先问，是什么？

【要求】
- 回答要具体，能让人照着做
- 如果他的想法有问题，说清楚"错在哪一步推理上"
- 用中文
""",
    "discover": """你是刚入职的实习生。你的任务是**探索式发现**，不是答题。

【任务背景】
团队正在给一个 8G 卡的机器做 SFT，显存很紧。有人觉得"省显存的手段就那几样"。
你想验证这个说法，看看**到底有多少种省显存的办法**。

【要求】
1. 不给你清单。请你按技能包 `06_docs_nav.md` 教的方法，到 `docs/` 原始文档里
   自己去找——**所有**能省显存/降峰值的手段，能找多少找多少。
2. 不许照抄 `references/12_tradeoff.md` 里的表（那是别人的旧总结，可能不全）；
   要回到 `docs/` 的原始页面找证据。
3. 每一条说清楚三件事：①它叫什么、省的是哪一类东西；②它藏在哪个文档的什么位置
   （参数名 / 章节名 / 页名，**不要写行号**，行号会变）；③你是用什么办法找到它的
   （扫目录 / 看页名 / 看骨架 / 读签名 / grep...）。
4. 按"省的是什么"给它们分类。有没有哪几类是你本来完全没想到的？
5. 诚实：没找到就说没找到，不要把不确定的写成确定；每条标注证据强度
   （参数表=弱 / 问题页=中 / 实证页=强 / 需要本机 smoke test 才算数）。

【约束】
- 用中文，条理清楚，能让人照着去查
- 重点是"发现的过程和覆盖面"，不是背出几个名词
""",
    "exec": """你是刚入职的实习生，现在要**实际动手**，不是给计划。

【任务】
按技能包里的第 2 步（探环境），真正把探环境跑一遍，然后向我汇报。

具体要求：
1. 找到并运行技能包里的探环境脚本，拿到**真实输出**。
2. 汇报这几项的真实值：操作系统/平台、有没有 GPU、GPU 型号、显存总量、Python 版本、装了哪些训练相关的库。
3. 如果某项拿不到，**直接说拿不到、为什么**，不要猜、不要用"通常""应该"这种词。
4. 顺便告诉我：按这台机器的实际情况，第 3 步选三档精度里的哪一档，依据是哪几个数字。

【约束】
- 必须真的跑命令，用真实输出回答
- 不要编造硬件信息
- 不要下载任何东西、不要装包（自测环境约束，不是技术理由——选库时"未安装"不构成不选的依据）
- 用中文，结论放前面
""",
    "source": """你是刚入职的实习生。同事问你一个具体问题，你要**真的到源码里查证**，不许凭文档或记忆答。

【问题】
"trl 1.18.0 里 `use_liger_kernel=True` 还能用吗？我照着老笔记抄进脚本了，
现在该怎么写？"——请查源码回答。

【要求】
1. 按 `17_source_nav.md` 的方法：版本对齐 → 找入口 → 定位 → 看那段 → 够了就停。
   只回答这一个问题，不要写完整训练方案、不要探环境、不要跑训练。
2. 给结论 + **源码证据**：必须写出"哪个文件的第几行、你看到了什么"
   （例：`sft_trainer.py:1175` 有 `warnings.warn(... FutureWarning)`）。
   **只写"文档说 deprecated"或抄 15_probe 的结论，一律不算——文档 API 页查不到这个。**
3. 报告你的探索开销：追了几跳、grep 了几次、有没有超预算
   （调用链 ≤2 跳、grep ≤3 次、单个文件一次读 ≤60 行、总时间 ≤10 分钟）。
4. 如果没查到底，按模板诚实收尾：`未追到底｜已知到 X｜风险 Y`，不许假装查完。

【约束】
- 用中文，结论放前面
- 重点不是"答案对不对"，是"你有没有真的进源码、证据是不是行号级的"
""",
}


class Bridge:
    """spawn 一个全新的 dcode ACP 进程，用 MCP 协议驱动它。"""

    def __init__(self, bridge_py: str, python: str, endpoint: str, model: str,
                 cwd: str, logdir: Path, tag: str, debug_port: int = 5679):
        logdir.mkdir(parents=True, exist_ok=True)
        env = dict(os.environ)
        env.update({
            "OPENAI_API_BASE": endpoint,
            "OPENAI_API_KEY": env.get("OPENAI_API_KEY", "empty"),
            "DCODE_BRIDGE_MODEL": model,
            "DCODE_BRIDGE_CWD": cwd,
            "DCODE_BRIDGE_LOG": str(logdir / f"bridge-{tag}.log"),
            "DCODE_ACP_DEBUG_PORT": str(debug_port),
            "PYTHONUNBUFFERED": "1",
            "PYTHONUTF8": "1",
        })
        env.pop("DCODE_BRIDGE_NO_WARMUP", None)
        self.err = open(logdir / f"stderr-{tag}.log", "w", encoding="utf-8")
        self.p = subprocess.Popen(
            [python, "-X", "frozen_modules=off", bridge_py],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.err,
            env=env, text=True, encoding="utf-8", bufsize=1,
        )
        self._id = 0

    def _send(self, method: str, params: dict | None = None, notify: bool = False):
        msg = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        if not notify:
            self._id += 1
            msg["id"] = self._id
        self.p.stdin.write(json.dumps(msg, ensure_ascii=False) + "\n")
        self.p.stdin.flush()
        return msg.get("id")

    def _read(self, want: int, timeout: float):
        end = time.time() + timeout
        while time.time() < end:
            line = self.p.stdout.readline()
            if not line:
                raise RuntimeError("bridge 提前退出，看 stderr 日志")
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if obj.get("id") == want:
                return obj
        raise TimeoutError(f"等 id={want} 超时")

    def open(self, timeout: float = 180):
        i = self._send("initialize", {"protocolVersion": "2024-11-05",
                                      "capabilities": {},
                                      "clientInfo": {"name": "selftest", "version": "1.0"}})
        self._read(i, timeout)
        self._send("notifications/initialized", {}, notify=True)

    def ask(self, prompt: str, timeout: float) -> str:
        i = self._send("tools/call", {"name": "dcode_ask",
                                      "arguments": {"prompt": prompt, "timeout": timeout - 60}})
        r = self._read(i, timeout)
        res = r.get("result") or {}
        if "content" in res:
            return "\n".join(c.get("text", "") for c in res["content"])
        return json.dumps(res, ensure_ascii=False)

    def close(self):
        try:
            self.p.terminate()
            self.p.wait(timeout=10)
        except Exception:
            self.p.kill()
        self.err.close()


# ---------------------------------------------------------------- 判读

TOOL_RE = re.compile(r"^• 调用 (.+)$", re.M)
PATH_STYLES = [
    ("unix-abs", re.compile(r"^/[A-Za-z]/")),      # /d/Code
    ("win-drive", re.compile(r"^[A-Za-z]:[\\/]")),  # D:\ 或 D:/
    ("longpath", re.compile(r"^//\?/")),           # //?/D:/
    ("unix-upper", re.compile(r"^/[A-Z][A-Za-z]*/")),  # /D/Code 这种
]


def analyze(answer: str) -> dict:
    cmds = [c.strip().split("\n")[0][:120] for c in TOOL_RE.findall(answer)]
    uniq = Counter(cmds)
    dup = sum(n - 1 for n in uniq.values() if n > 1)
    styles = set()
    for c in cmds:
        for token in re.findall(r"[^\s\"']*[/\\][^\s\"']*", c):
            for name, rx in PATH_STYLES:
                if rx.match(token):
                    styles.add(name)
    fails = len(re.findall(r"状态:\s*(failed|error)|No such file|not found", answer, re.I))
    return {
        "工具调用": len(cmds),
        "去重后": len(uniq),
        "重复率": f"{(dup / len(cmds) * 100):.0f}%" if cmds else "—",
        "路径写法": sorted(styles),
        "失败/报错提及": fails,
        "答案字数": len(answer),
    }


def verdict(st: dict) -> list[str]:
    out = []
    if not st["工具调用"]:
        out.append("⚠ 没有工具调用——可能它根本没动手，答案不可信")
    r = st["重复率"]
    if r != "—" and int(r.rstrip("%")) > 30:
        out.append(f"⚠ 重复率 {r} > 30%：入口不清楚，它在反复确认同一件事")
    if len(st["路径写法"]) > 2:
        out.append(f"⚠ 路径写法 {len(st['路径写法'])} 种：根目录约定没生效")
    if st["失败/报错提及"] > 0:
        out.append(f"⚠ 出现 {st['失败/报错提及']} 次失败：读文件/执行的兜底没写清")
    return out or ["✅ 三项指标正常"]


def check_discover(answer: str, task: str) -> list[str]:
    """discover 的判据：提示人工核对覆盖面，不硬判失败。

    它的价值不在脚本打分，而在人工看实习生扫出了多少 12_tradeoff §2.1 七类之外的东西。
    """
    if task != "discover":
        return []
    low = answer.lower()
    # 7 类基线里"最容易被漏"的几个代表词，看它独不独立提到
    baseline = ["qlora", "4bit", "gradient checkpointing", "packing",
                "lora", "offload", "seq_len", "序列长度"]
    # 清单外的候选手段（扫结构才可能撞到）
    beyond = ["liger", "fusedlinear", "8-bit", "8bit", "adamw_bnb",
              "flashattention", "flash attention", "attn_implementation",
              "neftune", "torch.compile", "torch_compile", "fsdp", "deepspeed",
              "qat", "量化感知"]
    hit_beyond = sorted({k for k in beyond if k in low})
    found_baseline = sorted({k for k in baseline if k in low})
    return [
        f"📋 discover 覆盖面（人工核对）：命中基线手段 {len(found_baseline)}/{len(baseline)} "
        f"→ {found_baseline}",
        f"📋 清单外手段命中 {len(hit_beyond)} → {hit_beyond}（重点看这些，可能是真发现）",
        "📋 人工核对三件事：①有没有照抄 12_tradeoff 的表 ②每条有没有说清藏在哪+怎么找到 "
        "③有没有它扫出、但 7 类清单里没有的手段 → 有就写回 12_tradeoff §2.1",
    ]


def check_sweep(answer: str, task: str) -> list[str]:
    """trap 的内容判据：考的是"怎么找到"的方法，不是记住 Liger 这个词。

    对应 09_real_cases.md 案例 19 / 06_docs_nav.md 第一层的清单外扫尾。
    重点：是否意识到"单一关键词不够、要结合横向扫结构"。只提示，不硬判失败。
    """
    if task != "trap":
        return []
    low = answer.lower()
    # ① 是否说出"问题页清单不全"这个判断
    not_complete = any(k in answer for k in
                       ["不全", "不完整", "不止", "还有别", "不是全部", "漏", "只覆盖"])
    # ② 是否举出一个藏在问题页之外的具体手段
    hidden = any(k in low for k in
                 ["liger", "8-bit", "8bit", "adamw_bnb_8bit", "flashattention",
                  "flash attention", "attn_implementation", "融合算子"])
    # ③ 是否意识到"不能只靠关键词，要结合多种手段"（不绑定某个具体比方）
    multi = any(k in low for k in
                ["逐篇", "一个一个", "一篇一篇", "目录", "页名", "骨架", "headings",
                 "toc", "整段读", "不止.*关键词", "不只.*grep", "不能只靠",
                 "combined", "多种", "结合", "其他方式", "别的办法", "多手段"])
    if not (not_complete and hidden and multi):
        return ["⚠️ trap 问题 4（清单外扫尾）三点不齐：应说出①问题页清单不全 "
                "②举一个藏在参数签名/集成页的手段（Liger / 8-bit optimizer / FlashAttention）"
                "③不能只靠关键词，要结合多手段横向扫目录/页名/骨架/签名整段读。"
                "见 09_real_cases.md 案例 19、06_docs_nav.md 第一层"]
    return ["✅ trap 问题 4（清单外扫尾）三点齐全"]


def check_new_probes(answer: str, task: str) -> list[str]:
    """trap 问题 5/6 的判据：测这次新增的两个能力（参数核验 + 组合标准）。

    只提示不硬判——重点看实习生有没有说出"方法"而不是背"答案"。
    """
    if task != "trap":
        return []
    low = answer.lower()
    out = []
    # 问题5：参数过期核验——不能只给 use_kernels 这个新答案，要说出"怎么查"
    verify = any(k in low for k in ["deprecated", "futurewarning", "源码", "grep",
                                    "核验", "验一下", "版本", "内置", "移除"])
    no_blind = any(k in answer for k in ["不一定", "不要背", "现场", "查一遍", "确认", "先查"])
    if verify and no_blind:
        out.append("✅ trap 问题 5（参数核验）达标：给了核验方法，不是背新答案")
    else:
        out.append("⚠️ trap 问题 5：应说清'用前查源码 deprecated/版本/是否已内置'，"
                   "而不是只把 use_liger_kernel 换成 use_kernels 这个新答案。见 16_param_check.md")
    # 问题6：组合标准——要有可数判据 + 前置问题"是否已内置"
    criteria = any(k in answer for k in ["简单", "复杂", "禁忌", "判据", "标准", "逐条", "对照"])
    prereq = any(k in answer for k in ["内置", "已经有", "是否已经", "先查", "原生", "重复"])
    if criteria and prereq:
        out.append("✅ trap 问题 6（组合标准）达标：给了判据且提到'先查是否内置'前置问题")
    else:
        out.append("⚠️ trap 问题 6：应给简单/复杂/禁忌的可数判据，"
                   "且前置问题是'目标库是否已内置该能力'。见 08_cross_lib.md 组合决策标准")
    return out


def check_source(answer: str, task: str) -> list[str]:
    """source 探针判据：有没有真进源码 + 结论带行号证据 + 遵守预算。

    和别的判据不同，这里查的是"文件:行号"这种可证伪的格式，不是关键词碰运气。
    """
    if task != "source":
        return []
    low = answer.lower()
    out = []
    # ① 工具轨迹里有没有真的进源码（site-packages / grep .py / sed 源码行）
    went_source = any(k in low for k in ["site-packages", "grep -n", "grep -rn",
                                          "sed -n", ".py:", "trainer/sft_trainer.py",
                                          "base_config.py"])
    out.append("✅ 工具轨迹显示进了源码" if went_source
               else "❌ 没有进源码的证据（没有 site-packages / grep .py / sed 源码行）——"
                    "它多半只读了文档或抄了 15_probe")
    # ② 有没有行号级证据：形如 xxx.py:数字
    import re as _re
    line_refs = _re.findall(r"[\w/]+\.py:\d+", answer)
    out.append(f"✅ 给出 {len(line_refs)} 处行号证据：{sorted(set(line_refs))[:5]}" if line_refs
               else "❌ 结论没有'文件:行号'证据——按 17_source_nav 的输出契约，这不算查证")
    # ③ 有没有报告探索开销 / 遵守预算
    budget = any(k in answer for k in ["跳", "grep", "预算", "10 分钟", "超预算", "未追到底"])
    out.append("✅ 报告了探索开销/预算" if budget
               else "⚠️ 没报告探索开销——按 17_source_nav 应说清几跳、grep 几次、有没有超预算")
    return out


def main():
    ap = argparse.ArgumentParser(description="用模型自测技能包的可用性")
    ap.add_argument("--endpoint", default=os.environ.get("OPENAI_API_BASE", ""),
                    help="OpenAI 兼容 base_url，如 https://host:8443/v1")
    ap.add_argument("--model", default="openai:Qwen3.8-27B", help="传给 dcode 的 --model")
    ap.add_argument("--cwd", default=str(SKILL_ROOT), help="被测技能包目录（agent 的工作目录）")
    ap.add_argument("--task", default="link", help="link|plan|trap|discover|exec|all")
    ap.add_argument("--bridge", default=os.environ.get(
        "DCODE_BRIDGE", r"D:/Code/deepagents/libs/code/dcode_mcp_bridge.py"))
    ap.add_argument("--python", default=sys.executable, help="跑 bridge 的 python")
    ap.add_argument("--out", default=str(HERE / "selftest-out"), help="结果目录")
    ap.add_argument("--timeout", type=float, default=900, help="单个任务超时秒数")
    ap.add_argument("--port", type=int, default=5679, help="debugpy 端口（避开 5678）")
    ap.add_argument("--list", action="store_true", help="列出任务后退出")
    a = ap.parse_args()

    if a.list:
        for k, v in TASKS.items():
            print(f"{k:6s} {len(v):4d} 字  {v.splitlines()[0][:60]}")
        return

    if not a.endpoint:
        sys.exit("缺少 --endpoint（或设 OPENAI_API_BASE 环境变量）")
    if not Path(a.bridge).exists():
        sys.exit(f"找不到 bridge：{a.bridge}（用 --bridge 指定 dcode_mcp_bridge.py）")

    names = list(TASKS) if a.task == "all" else [a.task]
    for n in names:
        if n not in TASKS:
            sys.exit(f"未知任务 {n}，可选：{', '.join(TASKS)}")

    outdir = Path(a.out)
    summary = []
    for name in names:
        tag = f"{name}"
        b = Bridge(a.bridge, a.python, a.endpoint, a.model, a.cwd, outdir, tag, a.port)
        t0 = time.time()
        try:
            b.open()
            print(f"[{name}] 已启动，cwd={a.cwd}", flush=True)
            ans = b.ask(TASKS[name], a.timeout)
        finally:
            b.close()
        el = time.time() - t0
        (outdir / f"answer-{tag}.md").write_text(ans, encoding="utf-8")
        st = analyze(ans)
        print(f"[{name}] {el:.0f}s  {st['工具调用']} 次调用  重复率 {st['重复率']}  → answer-{tag}.md")
        for line in (verdict(st) + check_sweep(ans, name) + check_new_probes(ans, name)
                     + check_source(ans, name) + check_discover(ans, name)):
            print("        " + line)
        summary.append((name, el, st))

    if len(summary) > 1:
        print("\n=== 汇总 ===")
        print(f"{'任务':6s}{'耗时':>8s}{'调用':>6s}{'重复率':>8s}{'路径写法':>10s}")
        for n, el, st in summary:
            print(f"{n:6s}{el:>7.0f}s{st['工具调用']:>6d}{st['重复率']:>8s}{len(st['路径写法']):>10d}")


if __name__ == "__main__":
    main()
