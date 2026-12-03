# -*- coding: utf-8 -*-
"""步骤 2：提取字段 + 一览表 -> LLM 匹配，输出带编号的 JSONL。

用法（在 example 目录下）：
    python 02_match.py --limit 3
    python 02_match.py --sheet 消防（64） --header-row 2      # 换 sheet
    python 02_match.py --force                               # 重跑已成功项

流程：程序先按字段相似度从台账召回前 N 条候选（缩小输入），
再让 LLM 按 system prompt 从中挑出同一台设备、返回编号。
LLM 只返回行号+编号，整行数据由程序回原表取，避免模型抄错。
"""
import argparse
import json
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

try:
    import openpyxl
    import requests
except ImportError as _e:
    raise SystemExit(
        "缺少依赖 %s。请在命令行运行：pip install openpyxl pyyaml requests pymupdf\n"
        "注意：用哪个 python 跑本工具，就给哪个 python 装。" % getattr(_e, "name", _e)
    )

import config

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


# ---------------------------------------------------------------- 工具
def norm(s):
    """归一化：去空白、统一大小写、全角括号转半角。用于宽松比较。"""
    if s is None:
        return ""
    return re.sub(r"\s+", "", str(s)).replace("（", "(").replace("）", ")").lower()


def is_empty_value(s):
    return norm(s) in ("", "/", "-", "无", "null")


def parse_json(msg):
    """取输出里的 JSON 对象；兼容旧版「结果：」两段式。"""
    s = (msg or "").strip()
    if "```" in s:
        m = re.search(r"```(?:json)?\s*(.*?)```", s, re.S)
        if m:
            s = m.group(1).strip()
    m = re.search(r"(?m)^\s*结果\s*[:：]\s*", s)
    if m:
        s = s[m.end():].lstrip()
    i = s.find("{")
    if i < 0:
        raise ValueError("输出里找不到 JSON 对象: " + repr(s[:120]))
    obj, _ = json.JSONDecoder().raw_decode(s[i:])
    return obj


def read_ledger(path, sheet_name, header_row):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb[sheet_name]
    rows = list(ws.iter_rows(values_only=True))
    header = [str(v).strip() if v is not None else "" for v in rows[header_row - 1]]
    records = []
    for i, row in enumerate(rows[header_row:], start=header_row + 1):
        vals = ["" if v is None else str(v).strip() for v in row]
        if not any(vals):
            continue
        rec = {header[j]: vals[j] for j in range(min(len(header), len(vals))) if header[j]}
        rec["_row"] = i
        records.append(rec)
    wb.close()
    return records


def recall(fields, records, top_n):
    """程序召回：按强/中/弱证据打分，返回分数最高的若干条。"""
    f_name = norm(fields.get("设备名称"))
    f_model = norm(fields.get("型号/规格"))
    f_maker = norm(fields.get("制造商"))
    f_serial = norm(fields.get("出厂编号"))
    f_cert = norm(fields.get("检定/校准证书编号"))

    scored = []
    for r in records:
        score = 0
        r_cert = norm(r.get(config.COL_CERT))
        r_serial = norm(r.get(config.COL_SERIAL))
        r_name = norm(r.get(config.COL_NAME))
        r_model = norm(r.get(config.COL_MODEL))
        r_maker = norm(r.get(config.COL_MAKER))

        if not is_empty_value(f_cert) and f_cert == r_cert:
            score += 100
        if not is_empty_value(f_serial) and f_serial == r_serial:
            score += 80
        if f_name and f_name == r_name:
            score += 20
        if f_model and f_model == r_model:
            score += 15
        if f_maker and f_maker == r_maker:
            score += 10
        if f_name and f_name in r_name:
            score += 5
        if f_model and f_model in r_model:
            score += 3
        if score:
            scored.append((score, r))

    scored.sort(key=lambda x: -x[0])
    return [r for _, r in scored[:top_n]]


def call_model(system, user_text):
    payload = {
        "model": config.MODEL,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user_text},
        ],
        "temperature": 0.1,
        "max_tokens": config.MAX_TOKENS,
    }
    payload.update(config.EXTRA)
    t0 = time.time()
    last_err = None
    for attempt in range(config.RETRIES + 1):
        try:
            resp = requests.post(config.ENDPOINT, json=payload, timeout=config.TIMEOUT)
            if resp.status_code != 200:
                raise RuntimeError("HTTP %d: %s" % (resp.status_code, resp.text[:160]))
            d = resp.json()
            return d["choices"][0]["message"]["content"], round(time.time() - t0, 2), d.get("usage", {})
        except Exception as e:
            last_err = e
            if attempt < config.RETRIES:
                time.sleep(1.5 * (attempt + 1))
    raise last_err


def build_candidates(cands):
    lines = []
    for r in cands:
        lines.append(json.dumps({
            "行号": r["_row"],
            config.COL_NUMBER: r.get(config.COL_NUMBER, ""),
            config.COL_NAME: r.get(config.COL_NAME, ""),
            config.COL_MODEL: r.get(config.COL_MODEL, ""),
            config.COL_SERIAL: r.get(config.COL_SERIAL, ""),
            config.COL_MAKER: r.get(config.COL_MAKER, ""),
            config.COL_CERT: r.get(config.COL_CERT, ""),
        }, ensure_ascii=False))
    return "\n".join(lines)


def item_id(rec):
    """与 01_extract 一致的文件身份，防止同名 PDF 被替换后仍沿用旧匹配。"""
    return (rec.get("source_file"), int(rec.get("source_size") or 0),
            int(rec.get("source_mtime_ns") or 0))


def load_done(path):
    done = set()
    if not os.path.exists(path):
        return done
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if rec.get("status") == "ok" and rec.get("source_mtime_ns") is not None:
                done.add(item_id(rec))
    return done


def process_item(item, records, system, top_n):
    """处理单份证书；供线程池调用，不共享可变状态。"""
    name = item["source_file"]
    fields = item["fields"]
    try:
        cands = recall(fields, records, top_n)
        # 只传匹配用得到的 5 个字段；日期/有效期不参与匹配，不喂给模型
        match_fields = {
            "设备名称": fields.get("设备名称"),
            "型号/规格": fields.get("型号/规格"),
            "制造商": fields.get("制造商"),
            "出厂编号": fields.get("出厂编号"),
            "检定/校准证书编号": fields.get("检定/校准证书编号"),
        }
        user_text = (
            "【证书提取字段】\n%s\n\n"
            "【台账候选行】共 %d 条\n%s\n\n"
            "按 system prompt 的四步法判断，只输出一个 JSON：第一个键是分析，后面是结果字段。"
            % (json.dumps(match_fields, ensure_ascii=False), len(cands), build_candidates(cands))
        )
        raw, elapsed, usage = call_model(system, user_text)
        match = parse_json(raw)
        # 单个 JSON：分析是第一个键，取出来单独存，结果对象里不再重复
        analysis = str(match.pop("分析", "") or "").strip()
        rec = {
            "source_file": name,
            "source_size": item.get("source_size"),
            "source_mtime_ns": item.get("source_mtime_ns"),
            "status": "ok",
            "fields": fields,
            "到期日期": item.get("到期日期"),
            "analysis": analysis,
            "match": match,
            "ledger_row": None,
            "audit": {
                "model": config.MODEL,
                "candidate_count": len(cands),
                "elapsed_sec": elapsed,
                "usage": usage,
                "raw": raw,
            },
        }
        if match.get("匹配") is True:
            # 行号会随人工插行/删行漂移，只作审计保留；定位台账一律按编号
            no = str(match.get("编号") or "").strip()
            hit = next((r for r in records if str(r.get(config.COL_NUMBER) or "").strip() == no), None)
            if hit is None:
                raise ValueError("模型给的编号不在台账里: %r" % no)
            rec["ledger_row"] = hit
        return rec
    except Exception as e:
        return {
            "source_file": name,
            "source_size": item.get("source_size"),
            "source_mtime_ns": item.get("source_mtime_ns"),
            "status": "error",
            "error": "%s: %s" % (type(e).__name__, str(e)[:200]),
        }


def main(argv=None):
    ap = argparse.ArgumentParser(description="证书字段与一览表匹配")
    ap.add_argument("--input", default=config.EXTRACT_JSONL, help="步骤1的 JSONL")
    ap.add_argument("--ledger", default=config.LEDGER_XLSX, help="一览表 xlsx")
    ap.add_argument("--sheet", default=config.LEDGER_SHEET, help="工作表名称")
    ap.add_argument("--header-row", type=int, default=config.LEDGER_HEADER_ROW, help="表头所在行")
    ap.add_argument("--out", default=config.MATCH_JSONL, help="输出 JSONL")
    ap.add_argument("--top", type=int, default=8, help="召回候选数")
    ap.add_argument("--limit", type=int, default=0, help="只跑前 N 条")
    ap.add_argument("--force", action="store_true", help="全部重跑并覆盖输出（默认断点续传：跳过已成功项）")
    ap.add_argument("--workers", type=int, default=4, help="并发线程数（默认 4）")
    args = ap.parse_args(argv)

    with open(os.path.join(config.PROMPT_DIR, "02_match_system.md"), "r", encoding="utf-8") as f:
        system = f.read()

    records = read_ledger(args.ledger, args.sheet, args.header_row)
    print("台账 [%s] 读入 %d 行" % (args.sheet, len(records)))

    items = []
    with open(args.input, "r", encoding="utf-8") as f:
        for line in f:
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if rec.get("status") == "ok":
                items.append(rec)
    # 提取结果里出现过的文件才是还要匹配的；用它收敛本文件的旧记录。
    alive = set(x.get("source_file") for x in items)
    done = set() if args.force else load_done(args.out)
    items = [x for x in items if item_id(x) not in done]
    if args.limit:
        items = items[: args.limit]

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    if args.force:
        open(args.out, "w", encoding="utf-8").close()
        print("全量重跑模式：已清空旧输出 %s" % args.out)
    print("待匹配 %d 条；已跳过 %d 条；输出 %s" % (len(items), len(done), args.out))

    def finish():
        """收尾：收敛本文件的旧记录，避免同名 PDF 反复重跑后一行行堆下去。"""
        total, kept = config.compact_jsonl(args.out, alive)
        if kept < total:
            print("已收敛记录：%d -> %d 条（只留每个文件的最新一条）" % (total, kept))

    if not items:
        finish()
        return

    print("并发线程数:", args.workers)
    ok = fail = 0
    write_lock = threading.Lock()
    with open(args.out, "a", encoding="utf-8") as out:
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures = {
                pool.submit(process_item, item, records, system, args.top): item["source_file"]
                for item in items
            }
            for i, future in enumerate(as_completed(futures), 1):
                name = futures[future]
                rec = future.result()
                with write_lock:
                    out.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    out.flush()
                if rec["status"] == "ok":
                    ok += 1
                    m = rec["match"]
                    tag = m.get("编号") if m.get("匹配") is True else "待人工"
                    print("[%d/%d] %s -> %s (%s)" % (i, len(items), name, tag, m.get("置信度")))
                else:
                    fail += 1
                    print("[%d/%d] %s -> FAIL %s" % (i, len(items), name, rec.get("error", "")))
    print("完成：成功 %d / 失败 %d" % (ok, fail))
    finish()


if __name__ == "__main__":
    main()
