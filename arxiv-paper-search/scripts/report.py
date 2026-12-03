#!/usr/bin/env python3
"""Generate Chinese daily reports from the ledger.

Each batch (same user query AND same search date) becomes its OWN report
file — batches are never merged into one document. Facts (counts, score
distributions, paper entries) are computed here from the CSV ledger. The
LLM only turns the fact sheet into prose and must not invent anything.
If the LLM call fails for a batch, the fact sheet itself is written as
that batch's report, so this step never breaks the pipeline.

    python report.py                     # one report per batch, LLM prose
    python report.py --no-llm            # fact sheets only, no LLM call
    python report.py --batch RSI         # batches whose raw query contains "RSI"
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from datetime import date, datetime
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))

from _config import DEFAULT_LEDGER_NAME, DEFAULT_OUTPUT_DIR
from ledger import load_rows
from llm_client import chat

PROMPT_FILE = SCRIPTS.parent / "references" / "agent-report.md"


def one_line(text: str) -> str:
    """Collapse whitespace; keep content intact (no truncation)."""
    return " ".join(str(text).split())


def fmt_entry(row: dict, extra: str = "", with_abstract: bool = False) -> str:
    title = one_line(row["title"])
    reason = one_line(row["visual_note"] or row["metadata_note"])
    line = "- [{}] {} | 初筛{}分，复筛{}分，水文风险{}，类别 {}".format(
        row["arxiv_id"] or "?", title,
        row["metadata_score"] or "-", row["visual_score"] or "-",
        row["water_risk"] or "-", row["category"] or "-",
    )
    if extra:
        line += " | " + extra
    lines = [line]
    if reason:
        lines.append("  理由：" + reason)
    if with_abstract and row["abstract"]:
        lines.append("  摘要：" + one_line(row["abstract"]))
    if row["status"] == "completed" and row["pdf_file"]:
        lines.append("  PDF：pdfs/" + row["pdf_file"])
    elif row["status"] != "completed":
        lines.append("  PDF 未入库（未走完入库流程）")
    return "\n".join(lines)


def visual_score_of(row: dict) -> int:
    try:
        return int(row["visual_score"])
    except (TypeError, ValueError):
        return -1


def tier_of(row: dict) -> str:
    """Reading tier from the second-screen score: >=9 must-read, 8 basic, <=7 optional."""
    v = visual_score_of(row)
    if v >= 9:
        return "必读"
    if v == 8:
        return "基础阅读"
    return "可选"


def big_drops(rows: list[dict]) -> list[tuple[dict, int, int]]:
    """Papers whose second-screen score fell 3+ points below the first screen."""
    out = []
    for r in rows:
        try:
            m, v = int(r["metadata_score"]), int(r["visual_score"])
        except (TypeError, ValueError):
            continue
        if m - v >= 3:
            out.append((r, m, v))
    return out


def contradictory_calls(rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """Calls that look self-contradictory: archived but not low risk; dropped but low risk."""
    done_risky = [r for r in rows
                  if r["status"] == "completed" and r["water_risk"] and r["water_risk"] != "low"]
    dropped_low = [r for r in rows
                   if r["status"] == "dropped" and r["visual_score"] and r["water_risk"] == "low"]
    return done_risky, dropped_low


def fate_of(row: dict) -> str:
    return {"completed": "已入库", "dropped": "已淘汰"}.get(row["status"], row["status"])


def batch_facts(query: str, search_date: str, rows: list[dict]) -> list[str]:
    status = Counter(r["status"] for r in rows)
    meta_scored = [r for r in rows if r["metadata_score"]]
    dropped_meta = [r for r in rows if r["status"] == "dropped" and not r["visual_score"]]
    vis_scored = [r for r in rows if r["visual_score"]]
    dropped_vis = [r for r in rows if r["status"] == "dropped" and r["visual_score"]]
    completed = sorted(
        (r for r in rows if r["status"] == "completed"),
        key=visual_score_of, reverse=True,
    )
    leftovers = [r for r in rows if r["status"] not in ("completed", "dropped")]

    dates = sorted(r["published"][:10] for r in rows if r["published"])
    pending = ", ".join(
        "{} {}".format(k, v) for k, v in sorted(status.items())
        if k not in ("completed", "dropped")
    )

    lines = []
    if dates:
        lines.append("- 论文提交日期范围：{} ~ {}".format(dates[0], dates[-1]))
    lines.append("- 候选总数：{}；终态 completed {} / dropped {}；未完结：{}".format(
        len(rows), status.get("completed", 0), status.get("dropped", 0),
        pending or "无"))
    lines.append("- 初筛：{} 篇评分，通过 {} / 淘汰 {}；分数分布 {}".format(
        len(meta_scored), len(meta_scored) - len(dropped_meta), len(dropped_meta),
        dict(sorted(Counter(r["metadata_score"] for r in meta_scored).items())) or "无"))
    lines.append("- 复筛：{} 篇评分，approve {} / drop {}；水文风险分布 {}".format(
        len(vis_scored), len(vis_scored) - len(dropped_vis), len(dropped_vis),
        dict(Counter(r["water_risk"] for r in vis_scored)) or "无"))
    lines.append("- 入库 {} 篇".format(len(completed)))
    if vis_scored:
        lines.append("- 复筛覆盖范围说明：复筛只看了每篇论文的前 8 页和后 3 页的整页图，中间页没看。")

    cats = Counter(r["category"] for r in rows if r["category"])
    if cats:
        lines.append("- 类别情况：" + "、".join(
            "{} {} 篇".format(k, v) for k, v in cats.most_common()))

    tiers = {"必读": [], "基础阅读": [], "可选": []}
    for r in completed:
        tiers[tier_of(r)].append(r)
    if completed:
        lines.append("- 分层情况：必读 {} 篇 / 基础阅读 {} 篇 / 可选 {} 篇".format(
            len(tiers["必读"]), len(tiers["基础阅读"]), len(tiers["可选"])))

    gaps = big_drops(rows)
    if gaps:
        lines.append("- 复筛时分数掉了 3 分以上的论文（建议人工复核）：")
        for r, m, v in gaps:
            lines.append("  - [{}] {} | 初筛 {} 分，复筛 {} 分，{}。{}".format(
                r["arxiv_id"] or "?", one_line(r["title"]), m, v, fate_of(r),
                one_line(r["visual_note"] or r["metadata_note"] or "")))

    done_risky, dropped_low = contradictory_calls(rows)
    if done_risky or dropped_low:
        lines.append("- 判断里自相矛盾的地方：")
        for r in done_risky:
            lines.append("  - [{}] 已入库但水文风险是 {}，不是 low".format(
                r["arxiv_id"] or "?", r["water_risk"]))
        for r in dropped_low:
            lines.append("  - [{}] 已淘汰但水文风险是 low（可能只是没看全页面，不是水文）".format(
                r["arxiv_id"] or "?"))

    if dropped_meta:
        lines.append("- 初筛淘汰清单：")
        lines += [fmt_entry(r) for r in dropped_meta]
    if dropped_vis:
        lines.append("- 复筛淘汰清单：")
        lines += [fmt_entry(r) for r in dropped_vis]
    if leftovers:
        lines.append("- 未完结清单：")
        lines += [fmt_entry(r) for r in leftovers]
    if completed:
        lines.append("- 入库清单（按默认分层分块；分层节的论文名单以这里为准，一篇不能漏、一篇不能多）：")
        tier_head = {
            "必读": "### 默认必读（复筛 9 分及以上）",
            "基础阅读": "### 默认基础阅读（复筛 8 分）",
            "可选": "### 默认可选（复筛 7 分及以下）",
        }
        for tier in ("必读", "基础阅读", "可选"):
            grp_t = tiers[tier]
            if not grp_t:
                continue
            lines.append("{}，共 {} 篇：".format(tier_head[tier], len(grp_t)))
            lines += [fmt_entry(r, with_abstract=True) for r in grp_t]
    return lines


def human_query(raw_query: str, query: str) -> str:
    """Turn the stored search description into plain Chinese for the report title."""
    if raw_query:
        labels = {
            "title": "标题含", "keywords": "全部命中", "any-keywords": "任一命中",
            "authors": "作者", "exclude": "排除", "categories": "类别",
            "id-list": "指定编号", "date": "日期", "days": "近",
        }
        parts = []
        for chunk in raw_query.split(" | "):
            if "=" not in chunk:
                continue
            key, value = chunk.split("=", 1)
            label = labels.get(key, key)
            parts.append("{}：{}".format(label, value) if label != "近" else "近 {} 天".format(value))
        return "；".join(parts) or raw_query
    # Legacy rows with no raw_query: pull the search terms out of the machine query.
    terms = list(dict.fromkeys(re.findall(r"(?:ti|abs):([^\s()]+)", query)))
    if terms:
        return "标题或摘要任一命中：{}".format(", ".join(terms))
    return query


def build_fact_sheet(query: str, search_date: str, grp: list[dict]) -> str:
    """Fact sheet for ONE batch. Batches are reported separately, never merged.

    `query` is the grouping key (raw user query if recorded, else the machine
    query). The two display strings come from the row columns directly so the
    reader sees both what the user typed and what arXiv actually received.
    """
    raw = grp[0]["raw_query"] or ""
    machine = grp[0]["query"] or query
    display = human_query(raw, machine)
    head = [
        "# 事实清单（脚本生成，模型只能引用不能修改）",
        "- 报告生成时间：{}".format(datetime.now().strftime("%Y-%m-%d %H:%M")),
        "- 当前日期：{}".format(date.today().isoformat()),
        "### 批次：{}（搜索日期 {}）".format(display, search_date),
        "- 原始搜索词（用户输入的人话版）：{}".format(display),
        "- 实际执行的检索式（发给 arXiv 的原样存档）：{}".format(machine),
    ]
    return "\n".join(head + batch_facts(query, search_date, grp))


def batch_slug(query: str) -> str:
    """Short readable filename token derived from the user query."""
    tokens: list[str] = []
    m = re.search(r"any-keywords=([^,\s]+)", query)
    if m:
        tokens.append(m.group(1))
    tokens += re.findall(r"(?:ti|abs):([^\s()]+)", query)
    tokens = list(dict.fromkeys(t for t in tokens if t))
    slug = re.sub(r"[^0-9A-Za-z]+", "-", "-".join(tokens)).strip("-").lower()
    return slug[:40] or "batch"


ARXIV_ID_RE = re.compile(r"\[(\d{4}\.\d{4,5})\]")

REQUIRED_SECTIONS = [
    "# arXiv 筛选报告",
    "## 今天搜了什么、筛了多少、留了多少",
    "## 这批论文都在研究什么",
    "## 复筛有没有问题",
    "## 分层阅读建议",
    "## 被淘汰的论文",
    "## 接下来做什么",
]

TIER_RANK = {"必读": 2, "基础阅读": 1, "可选": 0}


def default_tier_of(row: dict) -> str:
    return tier_of(row)


def tier_section_of(report_text: str):
    """Extract the tier-recommendation section; None if the section is absent."""
    if "## 分层阅读建议" not in report_text:
        return None
    sec = report_text.split("## 分层阅读建议", 1)[1]
    if "## 被淘汰的论文" in sec:
        sec = sec.split("## 被淘汰的论文", 1)[0]
    return sec


def missing_required_sections(text: str) -> list[str]:
    """Required sections absent from the report, in skeleton order."""
    return [h for h in REQUIRED_SECTIONS if h not in text]


def report_structure_problems(report_text: str, completed: list[dict], dropped: list[dict]) -> list[str]:
    """Deterministic structure check on the LLM report. Returns human-readable
    problems (empty list = pass).

    Checked: all seven sections present; the tier section covers EVERY
    archived paper and no dropped paper; tier annotations (升级/降级/维持)
    agree with the code-computed default tier; each tier subsection's
    claimed count matches the entries actually listed under it.
    """
    problems: list[str] = []
    for heading in REQUIRED_SECTIONS:
        if heading not in report_text:
            problems.append("报告缺少必需的一节：{}".format(heading))

    sec = tier_section_of(report_text)
    done_ids = {r["arxiv_id"]: r for r in completed if r["arxiv_id"]}
    dropped_ids = {r["arxiv_id"] for r in dropped if r["arxiv_id"]}
    if sec is None:
        if done_ids:
            problems.append("缺少'## 分层阅读建议'一节，但本批次有 {} 篇入库论文需要分层".format(len(done_ids)))
        return problems

    # Per-subsection coverage: subsection headings carry the current tier.
    # Headings may be "### 必读（N 篇）" or bold "**必读**" variants —
    # accept both so a formatting slip cannot bypass the checks.
    subsections = re.split(r"^### ", sec, flags=re.M)
    listed_ids: set[str] = set()
    current_tier = ""
    for chunk in subsections:
        head_line = chunk.split("\n", 1)[0]
        for name in TIER_RANK:
            if name in head_line:
                current_tier = name
        ids_here = re.findall(r"\*\*\[(\d{4}\.\d{4,5})\]", chunk)
        listed_ids.update(ids_here)
        m = re.search(r"（(\d+)\s*篇）", head_line)
        if m and current_tier:
            claimed, actual = int(m.group(1)), len(ids_here)
            if claimed != actual:
                problems.append("{}小节标题写'{} 篇'，实际列出 {} 篇，两者必须一致".format(
                    current_tier, claimed, actual))
        # Track tier also from bold-only headings inside the chunk.
        for line in chunk.split("\n"):
            bold = re.match(r"^\*\*(必读|基础阅读|可选)\**\s*$", line.strip())
            if bold:
                current_tier = bold.group(1)
            ann = re.search(r"（默认\s*([^，,）]+?)\s*，\s*(维持|升级|降级)\s*）", line)
            if not ann:
                continue
            pid_m = re.search(r"\[(\d{4}\.\d{4,5})\]", line)
            pid = pid_m.group(1) if pid_m else None
            row = done_ids.get(pid) if pid else None
            if row is None:
                continue
            claimed_default = ann.group(1).strip()
            direction = ann.group(2)
            real_default = default_tier_of(row)
            if claimed_default != real_default:
                problems.append(
                    "[{}] 标注'默认{}'，但该篇复筛 {} 分，代码默认层是{}，标注与事实不符".format(
                        pid, claimed_default, row["visual_score"], real_default))
            rank_now, rank_def = TIER_RANK.get(current_tier, -1), TIER_RANK[real_default]
            # Upgrading means moving toward 必读 (higher rank); downgrading the reverse.
            if direction == "升级" and rank_now <= rank_def:
                problems.append("[{}] 标注'升级'，但现在所在的{}层并不比默认{}层高，方向矛盾".format(
                    pid, current_tier, real_default))
            if direction == "降级" and rank_now >= rank_def:
                problems.append("[{}] 标注'降级'，但现在所在的{}层并不比默认{}层低，方向矛盾".format(
                    pid, current_tier, real_default))

    missing = set(done_ids) - listed_ids
    if missing:
        problems.append("分层节遗漏了 {} 篇入库论文：{}".format(
            len(missing), ", ".join(sorted(missing))))
    intruders = listed_ids & dropped_ids
    if intruders:
        problems.append("以下 {} 篇是被淘汰的论文，混进了分层节：{}".format(
            len(intruders), ", ".join(sorted(intruders))))
    return problems


def main() -> None:
    parser = argparse.ArgumentParser(description="Chinese daily reports, one file per batch")
    parser.add_argument("--ledger", default=str(DEFAULT_OUTPUT_DIR / DEFAULT_LEDGER_NAME))
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR / "reports"))
    parser.add_argument("--batch", default="",
                        help="only report batches whose raw query contains this substring")
    parser.add_argument("--no-llm", action="store_true",
                        help="write the fact sheet without calling the LLM")
    parser.add_argument("--base", default=None)
    parser.add_argument("--model", default=None)
    args = parser.parse_args()

    rows = load_rows(args.ledger)
    if not rows:
        print("ledger is empty: {}".format(args.ledger))
        sys.exit(1)

    # A batch = one search run: same user query AND same search date. Running
    # the same keywords on another day is a different batch and must not mix.
    groups: dict[tuple[str, str], list[dict]] = {}
    for r in rows:
        query = r["raw_query"] or r["query"] or "(未记录原始查询)"
        day = r["search_date"] or "(未记录)"
        groups.setdefault((query, day), []).append(r)
    if args.batch:
        groups = {k: v for k, v in groups.items() if args.batch in k[0]}
    # Newest search first; undated (legacy) rows at the end.
    ordered = sorted(groups.items(), key=lambda kv: kv[0][1], reverse=True)
    if not ordered:
        print("no batch matches --batch {!r}".format(args.batch))
        sys.exit(1)

    system = PROMPT_FILE.read_text(encoding="utf-8")
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    used_names: set[str] = set()

    for (query, day), grp in ordered:
        fact_sheet = build_fact_sheet(query, day, grp)

        report_text = None
        if not args.no_llm:
            kwargs = {}
            if args.base:
                kwargs["base"] = args.base
            if args.model:
                kwargs["model"] = args.model
            completed = [r for r in grp if r["status"] == "completed"]
            dropped = [r for r in grp if r["status"] == "dropped"]
            user_msg = fact_sheet
            best_text, best_problems = None, None
            # Up to 3 attempts: after each, code checks report structure
            # (all sections present, tier section covers every archived
            # paper, annotations agree with defaults) and feeds the concrete
            # gaps back as a revision requirement.
            for attempt in range(3):
                try:
                    text = chat(system, user_msg, temperature=0.0, **kwargs).strip()
                except Exception as exc:
                    print("LLM call failed, falling back to fact sheet: {}".format(exc))
                    break
                problems = report_structure_problems(text, completed, dropped)
                print("structure check attempt {}: {} problem(s)".format(attempt + 1, len(problems)))
                for p in problems:
                    print("  - " + p)
                if best_problems is None or len(problems) < len(best_problems):
                    best_text, best_problems = text, problems
                if not problems:
                    report_text = text
                    break
                if attempt < 2:
                    fix = [
                        "", "---",
                        "【修正要求】你上一版报告存在以下结构问题，"
                        "请重新输出完整的修正版报告（从头到尾全部七节，不是补丁）：",
                    ]
                    fix += ["- " + p for p in problems]
                    fix.append("再次强调：七节缺一不可；分层节必须恰好覆盖清单入库清单的全部 "
                               "{} 篇论文，编号一一对应；淘汰论文只准出现在第 6 节；"
                               "'默认层'只能按复筛分数（9 及以上必读 / 8 基础阅读 / 7 及以下可选）判断，"
                               "与初筛分数无关。修正时不要缩水：所有节都要完整写完，"
                               "尤其最后的'被淘汰的论文'和'接下来做什么'两节。".format(len(completed)))
                    user_msg = fact_sheet + "\n".join(fix)
            if report_text is None and best_text is not None:
                # Long batches tend to truncate the tail sections. If every
                # remaining problem is a missing trailing section, ask for a
                # dedicated continuation and splice it in by heading order.
                still_missing = missing_required_sections(best_text)
                other_problems = [p for p in best_problems if p not in
                                  ["报告缺少必需的一节：{}".format(h) for h in still_missing]]
                if still_missing and not other_problems:
                    last_present = max(
                        (REQUIRED_SECTIONS.index(h) for h in REQUIRED_SECTIONS
                         if h in best_text), default=-1)
                    if all(REQUIRED_SECTIONS.index(h) == last_present + i + 1
                           for i, h in enumerate(still_missing)):
                        try:
                            repair_msg = (
                                fact_sheet + "\n\n---\n你刚才已经写好了报告的前面部分（附在下面）。"
                                "现在只补写缺失的节：" + "、".join(still_missing) + "。"
                                "只输出这些缺失节的内容（含各自的 ## 标题），按骨架顺序，"
                                "不要重复已有节，完整度和之前保持一致。\n\n"
                                "=== 你已写好的部分 ===\n" + best_text
                            )
                            tail = chat(system, repair_msg, temperature=0.0, **kwargs).strip()
                            repaired = best_text.rstrip() + "\n\n" + tail
                            problems2 = report_structure_problems(repaired, completed, dropped)
                            print("tail repair: {} problem(s) remaining".format(len(problems2)))
                            if len(problems2) < len(best_problems):
                                best_text, best_problems = repaired, problems2
                        except Exception as exc:
                            print("tail repair call failed: {}".format(exc))
                report_text = best_text
                if best_problems:
                    print("WARNING: best attempt still has {} structure "
                          "problems after retries".format(len(best_problems)))
                print("LLM report generated, {} chars".format(len(report_text)))

        slug = batch_slug(query)
        name = "report_{}_{}.md".format(stamp, slug)
        n = 2
        while name in used_names:
            name = "report_{}_{}-{}.md".format(stamp, slug, n)
            n += 1
        used_names.add(name)
        out = out_dir / name
        if report_text:
            body = report_text
            source = "LLM(agnes) based on the fact sheet"
        else:
            body = fact_sheet
            source = "fact sheet only (LLM disabled or failed)"
        out.write_text("<!-- source: {} -->\n\n{}\n".format(source, body), encoding="utf-8")
        print("report written: {}".format(out))


if __name__ == "__main__":
    main()
