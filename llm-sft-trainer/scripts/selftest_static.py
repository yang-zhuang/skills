# -*- coding: utf-8 -*-
"""selftest_static.py — 文档一致性静态自测（不依赖端点，秒级）。

改完 skill 先跑这个，再跑 selftest.py 的 LLM 探针。
查的是"文档内部有没有自相矛盾"，比如篇数写错、引用指向不存在的文件、
规矩只写在注释里没进正文、脚本编译不过。这些错误 LLM 自测测不出来。

用法：
    python scripts/selftest_static.py
退出码 0 = 全过，1 = 有失败项。
"""
import re, sys, py_compile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except AttributeError:
    pass

# 根目录 = 本脚本所在目录的上一级，不写死绝对路径（技能包挪位置也能用）
ROOT = Path(__file__).resolve().parent.parent
REF = ROOT / "references"
EXPECTED_DOCS = 18  # 改文档篇数时同步改这里
fails, oks = [], []


def ck(cond, ok, bad):
    (oks if cond else fails).append(ok if cond else bad)


def main():
    # 1. 篇数真实值
    md_files = sorted(p.name for p in REF.glob("[0-9]*.md"))
    n = len(md_files)
    ck(n == EXPECTED_DOCS, f"[篇数] 实际 {n} 篇，与预期一致",
       f"[篇数] FAIL 实际 {n} 篇，预期 {EXPECTED_DOCS}")

    # 2. SKILL.md / README.md 写的篇数
    for f in ("SKILL.md", "README.md"):
        t = (ROOT / f).read_text(encoding="utf-8")
        m = re.search(r"(\d+) 篇流程文档", t)
        ck(m and int(m.group(1)) == n, f"[{f}] 篇数标 {m.group(1) if m else '?'} 正确",
           f"[{f}] FAIL 篇数标 {m.group(1) if m else '缺失'}，实际 {n}")

    # 3. SKILL.md 引用的文档都存在（排除训练产出物，它们不是 references 文档）
    ARTIFACTS = {"00_task_profile.md", "01_env_report.md", "02_training_plan.md",
                 "03_dataset_report.md", "05_eval_report.md"}
    t = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    refs = set(re.findall(r"references/(\d+_[a-z_]+\.md)", t))
    refs |= {r for r in re.findall(r"`(\d+_[a-z_]+\.md)`", t) if r not in ARTIFACTS}
    missing = sorted(r for r in refs if not (REF / r).exists())
    ck(not missing, f"[引用] SKILL.md 提到 {len(refs)} 篇，全部存在",
       f"[引用] FAIL 引用了不存在的文件: {missing}")

    # 4. 关键新文档的核心动作都在（防止"写了文件但写漏了"）
    core = {
        "16_param_check.md": ["deprecated", "版本对齐", "换参数", "去掉参数"],
        "06_docs_nav.md": ["第五层", "add_fused_lm_head"],
        "08_cross_lib.md": ["组合决策标准", "禁忌"],
        "10_measure.md": ["弃用层"],
        "17_source_nav.md": ["找入口", "停止信号", "文件:行号", "版本对齐"],
    }
    for fname, kws in core.items():
        p = REF / fname
        if not p.exists():
            ck(False, "", f"[{fname}] FAIL 文件缺失")
            continue
        body = p.read_text(encoding="utf-8")
        absent = [k for k in kws if k not in body]
        ck(not absent, f"[{fname}] 核心内容齐全", f"[{fname}] FAIL 缺少: {absent}")

    # 5. SKILL 引用了 16（新增能力必须进入口）
    ck("16_param_check" in t, "[SKILL] 已引用 16_param_check",
       "[SKILL] FAIL 未引用 16_param_check")
    ck("心法五层" in t, "[SKILL] 已称心法五层", "[SKILL] FAIL 仍写四层")

    # 6. 04_train 不把 use_liger_kernel 当固定答案（应指向 16 核验）
    t04 = (REF / "04_train.md").read_text(encoding="utf-8")
    ck("16_param_check" in t04, "[04] Liger 段指向 16 核验",
       "[04] FAIL Liger 段未指向 16 核验")

    # 7. sh 铁律：templates 下的 .sh 零 $ 变量
    sh_files = list((ROOT / "templates").glob("*.sh"))
    bad_sh = []
    for s in sh_files:
        for i, ln in enumerate(s.read_text(encoding="utf-8").splitlines(), 1):
            if "$" in ln:
                bad_sh.append(f"{s.name}:{i}")
    ck(not bad_sh, f"[sh铁律] {len(sh_files)} 个模板脚本零 $ 变量",
       f"[sh铁律] FAIL 发现 $ 变量: {bad_sh}")

    # 8. 所有脚本编译通过
    py_files = list((ROOT / "scripts").glob("*.py"))
    compile_fail = []
    for py in py_files:
        try:
            py_compile.compile(str(py), doraise=True)
        except Exception as e:
            compile_fail.append(f"{py.name}: {e}")
    ck(not compile_fail, f"[编译] {len(py_files)} 个脚本全部通过",
       f"[编译] FAIL {compile_fail}")

    print("=== 静态自测结果 ===")
    for x in oks:
        print("  OK   " + x)
    for x in fails:
        print("  FAIL " + x)
    print(f"\n{len(oks)} passed, {len(fails)} failed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
