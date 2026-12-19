"""真实输入下的思考档位测试：4 类现实任务 x 3 档 x 2 次。

为什么要有这个脚本：原来的 `思考强度.md` 第 4 节用的是四道一句话短题
（prompt 19-75 token），只能证明"档位机制"（+42/+30/0 token），
不能回答"真实任务里该用哪档"——真实输入是几百到几千 token 的代码、日志、文档。

用法：
  WB_PW='...' py12/python.exe scripts/test-reasoning-effort-realistic.py
  WB_PW='...' py12/python.exe scripts/test-reasoning-effort-realistic.py --max-tokens 3000

输出：
  本机 results/reasoning-realistic-<时间戳>.jsonl   逐请求原始记录
  终端打印汇总表

远端要求：服务已在 127.0.0.1:6006 起来，且 /root/.local/share/strata/terminal/0.1.69/python/bin/python3.12 存在。
"""

import json
import os
import posixpath
import sys
import time

import paramiko

sys.stdout.reconfigure(encoding="utf-8")

HOST = "connect.westd.seetacloud.com"
PORT = 29008
USER = "root"
PW = os.environ["WB_PW"]
REMOTE_DIR = "/root/wb-scripts"
REMOTE_PY = "/root/.local/share/strata/terminal/0.1.69/python/bin/python3.12"
LOCAL_OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "results")


# ---------------------------------------------------------------- 语料

BUG_PY = r'''# ledger.py —— 订单对账脚本（生产上跑了三个月，最近开始出错）
import csv
import json
from collections import defaultdict

RATE = 0.06


def load_orders(path, rows=[]):
    """读一个 csv，返回解析后的行列表。"""
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            rows.append({
                "order_id": r["order_id"],
                "sku": r["sku"],
                "qty": int(r["qty"]),
                "unit_price": float(r["unit_price"]),
                "channel": r["channel"],
            })
    return rows


def order_amount(o):
    return o["qty"] * o["unit_price"]


def total_amount(orders):
    s = 0.0
    for o in orders:
        s += order_amount(o)
    return s


def by_channel(orders):
    agg = defaultdict(float)
    for o in orders:
        agg[o["channel"]] += order_amount(o)
    return agg


def tax(amount):
    return amount * RATE


def report(orders):
    total = total_amount(orders)
    return {
        "count": len(orders),
        "total": total,
        "tax": tax(total),
        "grand_total": total + tax(total),
        "by_channel": dict(by_channel(orders)),
    }


def main():
    day1 = load_orders("orders_2026-11-25.csv")
    day2 = load_orders("orders_2026-11-26.csv")
    print("day1 单数:", len(day1))
    print("day2 单数:", len(day2))
    r1 = report(day1)
    r2 = report(day2)
    print(json.dumps(r1, indent=2, ensure_ascii=False))
    print(json.dumps(r2, indent=2, ensure_ascii=False))
    print("两天差额:", r2["total"] - r1["total"])


if __name__ == "__main__":
    main()
'''

BUG_Q = """上面这个对账脚本现在有两个问题，财务都对出来了：

1. 每次重跑，`day2 单数` 都比上次多一倍（第二次是两倍、第三次是三倍），但 csv 文件根本没变。
2. 两天的 `total` 相加和财务系统差几分钱，单笔都对得上，合计对不上。

请指出这两个问题的根因（分别对应哪一行），然后给出修正后的完整代码。
修正要保证：同一个进程里连续调用 main() 两次，结果必须完全一样；金额合计要和"逐笔四舍五入到分再相加"一致。
最后一行输出：`修正点: <一句话>`"""


ARENA_LOG = r'''======== 2026-11-26 22:41:07 serve.log ========
[22:41:07] engine: strata 0.2.22 (build 0.1.69)
[22:41:07] device: cuda:0  RTX 3090 49152 MiB  driver 595.71.05
[22:41:07] cgroup memory.max=96636764160 (90.0 GiB)  memory.high=94489280512
[22:41:08] arena: reserving 54.0 GiB via ple-io ram
[22:41:09] arena: locked 28776280883 bytes (26.8 GiB) in RAM
[22:41:09] warn: page cache reclaimable=8.1 GiB, anon=52.4 GiB
[22:41:10] kv: streaming enabled, max-context=262144, kv-resident=32768
[22:41:10] module load: 44/64 experts per layer resident, 18298 experts total
[22:41:12] FATAL: arena allocation failed: requested 57982058496 bytes, got ENOMEM
[22:41:12] FATAL: cgroup memory.current=94464344064, memory.max=96636764160, headroom=2.1 GiB
[22:41:12] shutdown with exit code 7
======== 2026-11-26 23:12:44 serve.log（第二次启动，改了参数） ========
[23:12:44] engine: strata 0.2.22 (build 0.1.69)
[23:12:45] arena: reserving 54.0 GiB via ple-io direct
[23:12:46] kv: streaming enabled, max-context=262144, kv-resident=32768
[23:12:46] conversation-cache: 11776 MiB (auto-injected by serve/server.py)
[23:12:51] module load: 44/64 experts per layer resident, 18298 experts total
[23:12:52] ready in 90.1 s
[23:14:02] req 1 done: prompt 41 tok, out 512 tok, 19.7 tok/s, draft_n=0
[23:15:31] req 2 done: prompt 1203 tok, out 480 tok, 18.9 tok/s, draft_n=0
[23:16:55] req 3 done: prompt 88 tok, out 300 tok, 20.4 tok/s, draft_n=0
[23:18:10] warn: draft acceptance 0 of 0 (model=mtp, spec=4)
[23:19:33] req 4 done: prompt 640 tok, out 1024 tok, 17.2 tok/s, draft_n=0
[23:20:40] mem: anon=50.5 GiB, file=37.1 GiB, memory.current=87.6 GiB
======== 2026-11-26 23:44:10 serve.log（第三次启动） ========
[23:44:10] arena: reserving 54.0 GiB via ple-io direct
[23:44:11] conversation-cache: disabled (explicit 0)
[23:44:16] module load: 44/64 experts per layer resident, 18298 experts total
[23:44:17] ready in 88.4 s
[23:45:12] req 1 done: prompt 39 tok, out 400 tok, 115.4 tok/s, draft_n=312
[23:45:44] req 2 done: prompt 39 tok, out 400 tok, 111.6 tok/s, draft_n=298
[23:46:05] req 3 done: prompt 39 tok, out 400 tok, 120.1 tok/s, draft_n=305
[23:46:30] mem: anon=49.8 GiB, file=21.4 GiB, memory.current=71.9 GiB
'''

ARENA_Q = """这三段日志是同一台机器、同一个模型、同一套启动命令的三次尝试（第二次只改了一个参数，第三次又改了一个）。

请回答：
1. 第一次为什么以 exit code 7 退出？把日志里的数字和它对应的上限对上，说明差多少。
2. 第二次启动成功但只有 19.7 tok/s，而第三次是 115 tok/s。第二次比第三次多出来的那块内存是什么、谁加进去的？
3. 第二次日志里 `draft acceptance 0 of 0` 和 `draft_n=0`，说明草稿器在工作吗？如果不确定，写出你下一步会跑的命令。
4. 综合三次，给出这台机器上"能跑出 115 tok/s"的最小参数集合（只写必须显式指定的）。

要求：每条结论后面用括号标注你依据的是哪一行日志。
最后一行输出：`根因: <一句话>`"""


DOC_TABLE_Q = """下面是我们内部的一份启动参数说明文档。请把里面出现的每一个启动参数抽成一张 Markdown 表格。

列固定为：`参数 | 默认值 | 取值范围/上限 | 设错的后果 | 文档是否明确写了`

规则：
- 只填文档里明确写了的；文档没写默认值就写"未写"，不要用你的常识补。
- 同一参数在多处出现，合并成一行。
- "设错的后果"要写具体后果（比如"exit 7"、"只有 19.7 tok/s"），不要写"可能变慢"这种空话。
- 表格之后再单列一节"文档里提到但没给默认值的参数"，逐个列出。

最后一行输出：`参数个数: <数字>`"""


REFACTOR_Q = """上面这个脚本一次跑几百个文件，现在有几个毛病：中途失败要整个重跑、日志里看不出是哪个文件、测试没法单独调某一层。

请把它拆成三层：`discover()` / `convert_one()` / `main()`，要求：
1. 行为完全不变（同样的输入产生同样的输出文件和同样的退出码）。
2. `convert_one` 要能单独被测试调用，不许读全局变量。
3. 失败要记到 `failures` 列表里，最后统一汇总打印，且退出码为 1。
4. 保留原有的命令行参数（一个都不许删、不许改名）。

输出：先给 3-5 行说明你改了哪里、为什么，再给完整的新代码。
最后一行输出：`函数: discover/convert_one/main`"""


def refactor_src() -> str:
    lines = ['#!/usr/bin/env python3',
             '"""batch_convert.py —— 把目录下的 dwg 批量转成 dxf。"""',
             'import argparse',
             'import glob',
             'import logging',
             'import os',
             'import shutil',
             'import subprocess',
             'import sys',
             'import tempfile',
             'import time',
             '',
             'ODA = "/opt/oda/ODAFileConverter"',
             'SUPPORTED = (".dwg",)',
             'LOG = logging.getLogger("batch")',
             '',
             '',
             'def main():',
             '    p = argparse.ArgumentParser()',
             '    p.add_argument("src")',
             '    p.add_argument("dst")',
             '    p.add_argument("--recursive", action="store_true")',
             '    p.add_argument("--overwrite", action="store_true")',
             '    p.add_argument("--timeout", type=int, default=120)',
             '    p.add_argument("--retries", type=int, default=2)',
             '    p.add_argument("--dry-run", action="store_true")',
             '    p.add_argument("--log-level", default="INFO")',
             '    args = p.parse_args()',
             '',
             '    logging.basicConfig(level=args.log_level,',
             '                        format="%(asctime)s %(levelname)s %(message)s")',
             '',
             '    pattern = "**/*.dwg" if args.recursive else "*.dwg"',
             '    files = sorted(glob.glob(os.path.join(args.src, pattern), recursive=args.recursive))',
             '    LOG.info("found %d files", len(files))',
             '',
             '    ok = 0',
             '    failed = []',
             '    t0 = time.time()',
             '    for f in files:',
             '        base = os.path.splitext(os.path.basename(f))[0]',
             '        rel = os.path.relpath(os.path.dirname(f), args.src)',
             '        out_dir = os.path.join(args.dst, rel)',
             '        out = os.path.join(out_dir, base + ".dxf")',
             '        if os.path.exists(out) and not args.overwrite:',
             '            LOG.info("skip %s (exists)", f)',
             '            continue',
             '        if args.dry_run:',
             '            LOG.info("would convert %s -> %s", f, out)',
             '            continue',
             '        os.makedirs(out_dir, exist_ok=True)',
             '        tmp = tempfile.mkdtemp(prefix="dwg_")',
             '        try:',
             '            src_copy = os.path.join(tmp, os.path.basename(f))',
             '            shutil.copy2(f, src_copy)',
             '            attempt = 0',
             '            done = False',
             '            while attempt <= args.retries and not done:',
             '                attempt += 1',
             '                r = subprocess.run(',
             '                    [ODA, tmp, tmp, "ACAD2018", "DXF", "0", "1", os.path.basename(f)],',
             '                    capture_output=True, timeout=args.timeout)',
             '                if r.returncode == 0 and os.path.exists(',
             '                        os.path.join(tmp, base + ".dxf")):',
             '                    done = True',
             '                else:',
             '                    LOG.warning("attempt %d failed for %s: rc=%s", attempt, f, r.returncode)',
             '            if not done:',
             '                raise RuntimeError("convert failed after %d attempts" % (args.retries + 1))',
             '            shutil.move(os.path.join(tmp, base + ".dxf"), out)',
             '            ok += 1',
             '            LOG.info("ok %s -> %s", f, out)',
             '        except Exception as e:',
             '            failed.append((f, repr(e)))',
             '            LOG.error("fail %s: %r", f, e)',
             '        finally:',
             '            shutil.rmtree(tmp, ignore_errors=True)',
             '',
             '    dt = time.time() - t0',
             '    LOG.info("done: ok=%d fail=%d in %.1fs", ok, len(failed), dt)',
             '    for f, e in failed:',
             '        print("FAILED", f, e)',
             '    return 1 if failed else 0',
             '',
             '',
             'if __name__ == "__main__":',
             '    sys.exit(main())',
             '']
    return "\n".join(lines)


def load_doc() -> str:
    here = os.path.dirname(os.path.abspath(__file__))
    p = os.path.join(here, "..", "references", "strata", "启动参数怎么设.md")
    return open(p, encoding="utf-8").read()


DOC_RUBRIC = ["--conversation-cache-mib", "--parallel", "--batch", "--max-context",
              "--ple-io", "--kv", "--kv-resident", "--batch-mtp", "--pool-workers",
              "--vram-reserve-mib", "--data-dir", "--spec", "--mtp"]


def build_cases():
    refactor_src_text = refactor_src()
    cases = [
        {
            "name": "bug_py",
            "prompt": BUG_PY + "\n\n" + BUG_Q,
            "rubric": [("可变默认参数", ["默认参数", "default argument", "rows=[]", "可变"]),
                       ("浮点/精度", ["Decimal", "round(", "浮点", "精度", "分"])],
        },
        {
            "name": "log_arena",
            "prompt": ARENA_LOG + "\n\n" + ARENA_Q,
            "rubric": [("exit 7 与内存上限", ["exit 7", "exit code 7", "90 GiB", "memory.max"]),
                       ("多锁 26.8 GiB", ["26.8", "28776280883"]),
                       ("对话缓存 11776", ["11776", "conversation-cache", "对话缓存"]),
                       ("草稿器判据", ["draft_n", "0 of 0", "短请求", "过滤"])],
        },
        {
            "name": "doc_table",
            "prompt": load_doc() + "\n\n---\n\n" + DOC_TABLE_Q,
            "rubric": [(p, [p]) for p in DOC_RUBRIC],
        },
        {
            "name": "code_refactor",
            "prompt": refactor_src_text + "\n\n---\n\n" + REFACTOR_Q,
            "rubric": [("三个函数都在", ["def discover", "def convert_one", "def main"]),
                       ("保留参数", ["--recursive", "--overwrite", "--dry-run"]),
                       ("退出码", ["return 1", "exit(1)", "sys.exit(1)"])],
        },
    ]
    return cases


# ---------------------------------------------------------------- 远端执行

REMOTE_RUNNER = r'''
import json, sys, time, urllib.request

CASES = json.load(open(sys.argv[1], encoding="utf-8"))
OUT = sys.argv[2]
EFFORTS = ["off", "medium", "xhigh"]
REPS = int(sys.argv[3])
MAXTOK = int(sys.argv[4])
if len(sys.argv) > 5 and sys.argv[5] != "all":
    ONLY_CASES = sys.argv[5].split(",")
    CASES = [c for c in CASES if c["name"] in ONLY_CASES]
if len(sys.argv) > 6 and sys.argv[6] != "all":
    EFFORTS = sys.argv[6].split(",")

def post(body, timeout=1800):
    req = urllib.request.Request(
        "http://127.0.0.1:6006/v1/chat/completions",
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))

with open(OUT, "a", encoding="utf-8") as fh:
    for rep in range(1, REPS + 1):
        for case in CASES:
            for effort in EFFORTS:
                body = {
                    "model": "strata",
                    "messages": [{"role": "user", "content": case["prompt"]}],
                    "max_tokens": MAXTOK,
                    "temperature": 0,
                    "reasoning_effort": effort,
                }
                t0 = time.time()
                try:
                    d = post(body)
                    u = d.get("usage", {})
                    t = d.get("timings", {})
                    msg = d["choices"][0].get("message", {})
                    rec = {
                        "case": case["name"], "effort": effort, "rep": rep,
                        "prompt_tokens": u.get("prompt_tokens"),
                        "completion_tokens": u.get("completion_tokens"),
                        "reasoning_tokens": (u.get("completion_tokens_details") or {}).get("reasoning_tokens", 0),
                        "prompt_ms": t.get("prompt_ms"),
                        "predicted_ms": t.get("predicted_ms"),
                        "prefill_pps": t.get("prompt_per_second"),
                        "pps": t.get("predicted_per_second"),
                        "draft_n": t.get("draft_n"),
                        "draft_ok": t.get("draft_n_accepted"),
                        "finish": d["choices"][0].get("finish_reason"),
                        "answer": msg.get("content") or "",
                        "reasoning": msg.get("reasoning_content") or "",
                        "wall_s": round(time.time() - t0, 2),
                        "error": None,
                    }
                except Exception as e:
                    rec = {"case": case["name"], "effort": effort, "rep": rep,
                           "error": repr(e), "wall_s": round(time.time() - t0, 2)}
                rec["answer_tokens"] = (rec.get("completion_tokens") or 0) - (rec.get("reasoning_tokens") or 0)
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                fh.flush()
                print("%s %-6s rep%d  in=%s think=%s ans=%s pps=%s %ss %s" % (
                    rec["case"], effort, rep, rec.get("prompt_tokens"), rec.get("reasoning_tokens"),
                    rec.get("answer_tokens"), rec.get("pps"), rec["wall_s"], rec.get("finish")), flush=True)
'''


def main() -> int:
    max_tokens = 3000
    if "--max-tokens" in sys.argv:
        max_tokens = int(sys.argv[sys.argv.index("--max-tokens") + 1])
    reps = 2
    if "--reps" in sys.argv:
        reps = int(sys.argv[sys.argv.index("--reps") + 1])
    only_cases = "all"
    if "--cases" in sys.argv:
        only_cases = sys.argv[sys.argv.index("--cases") + 1]
    only_efforts = "all"
    if "--efforts" in sys.argv:
        only_efforts = sys.argv[sys.argv.index("--efforts") + 1]

    cases = build_cases()
    print("语料规模（字符数，实际 token 以 API 返回为准）：")
    for c in cases:
        print("  %-14s %6d 字符" % (c["name"], len(c["prompt"])))

    os.makedirs(LOCAL_OUT, exist_ok=True)
    stamp = time.strftime("%m%d-%H%M")
    local_jsonl = os.path.abspath(os.path.join(LOCAL_OUT, "reasoning-realistic-%s.jsonl" % stamp))

    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, port=PORT, username=USER, password=PW,
                   look_for_keys=False, allow_agent=False,
                   timeout=20, banner_timeout=30, auth_timeout=30)
    sftp = client.open_sftp()
    client.exec_command("mkdir -p " + REMOTE_DIR, timeout=20)[1].channel.recv_exit_status()

    cases_path = posixpath.join(REMOTE_DIR, "re_cases.json")
    runner_path = posixpath.join(REMOTE_DIR, "re_runner.py")
    remote_out = posixpath.join(REMOTE_DIR, "re_result-%s.jsonl" % stamp)
    with sftp.open(cases_path, "w") as f:
        f.write(json.dumps(cases, ensure_ascii=False))
    with sftp.open(runner_path, "w") as f:
        f.write(REMOTE_RUNNER)
    sftp.close()

    cmd = "%s %s %s %s %d %d %s %s" % (REMOTE_PY, runner_path, cases_path, remote_out,
                                       reps, max_tokens, only_cases, only_efforts)
    print("\n[远端] %s\n" % cmd)
    chan = client.get_transport().open_session()
    chan.exec_command(cmd)
    start = time.time()
    while True:
        if chan.recv_ready():
            sys.stdout.write(chan.recv(65536).decode("utf-8", "replace"))
            sys.stdout.flush()
        if chan.exit_status_ready():
            while chan.recv_ready():
                sys.stdout.write(chan.recv(65536).decode("utf-8", "replace"))
            break
        if time.time() - start > 7200:
            print("\n[超时 2 小时]")
            break
        time.sleep(0.5)
    print("\n[远端退出码] %s  总用时 %.1f 分钟" % (chan.recv_exit_status(), (time.time() - start) / 60))

    sftp = client.open_sftp()
    sftp.get(remote_out, local_jsonl)
    sftp.close()
    client.close()
    print("[结果] %s" % local_jsonl)
    summarize(local_jsonl, cases)
    return 0


def summarize(path: str, cases) -> None:
    recs = [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]
    ok = [r for r in recs if not r.get("error")]
    if not ok:
        print("没有成功记录")
        return
    print("\n输入规模：")
    for c in cases:
        vals = sorted({r["prompt_tokens"] for r in ok if r["case"] == c["name"]})
        print("  %-14s prompt_tokens=%s" % (c["name"], vals))

    print("\n%-14s %-7s %8s %8s %8s %8s %8s %8s" %
          ("case", "effort", "in", "think", "answer", "total", "pps", "wall_s"))
    for c in cases:
        for e in ["off", "medium", "xhigh"]:
            rows = [r for r in ok if r["case"] == c["name"] and r["effort"] == e]
            if not rows:
                continue
            n = len(rows)
            avg = lambda k: sum((r.get(k) or 0) for r in rows) / n
            print("%-14s %-7s %8.0f %8.1f %8.1f %8.1f %8.1f %8.1f" % (
                c["name"], e, avg("prompt_tokens"), avg("reasoning_tokens"),
                avg("answer_tokens"), avg("completion_tokens"), avg("pps"), avg("wall_s")))

    print("\n关键点命中（粗判，非人工判分；括号内是命中的关键词数/总数）：")
    for c in cases:
        for e in ["off", "medium", "xhigh"]:
            rows = [r for r in ok if r["case"] == c["name"] and r["effort"] == e]
            if not rows:
                continue
            scores = []
            for r in rows:
                blob = (r.get("answer") or "") + (r.get("reasoning") or "")
                hit = 0
                for _, kws in c["rubric"]:
                    if any(k.lower() in blob.lower() for k in kws):
                        hit += 1
                scores.append(hit)
            print("  %-14s %-7s %.1f/%d" % (c["name"], e, sum(scores) / len(scores), len(c["rubric"])))


if __name__ == "__main__":
    raise SystemExit(main())
