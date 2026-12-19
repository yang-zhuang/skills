"""拉取远端 test-reasoning-effort-realistic.py 的 JSONL 并打印汇总。

用法：
  WB_PW='...' py12/python.exe scripts/pull-realistic-result.py /root/wb-scripts/re_result-1127-1051.jsonl

只在测试由远端独立跑（本地会话断了）时用；正常情况下 test-reasoning-effort-realistic.py 自己会拉。
"""

import json
import os
import sys

import paramiko

sys.stdout.reconfigure(encoding="utf-8")
HOST = "connect.westd.seetacloud.com"
PORT = 29008
PW = os.environ["WB_PW"]

EFFORTS = ["off", "medium", "xhigh"]


def main() -> int:
    remote = sys.argv[1]
    local = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "results",
                         os.path.basename(remote))
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, port=PORT, username="root", password=PW,
              look_for_keys=False, allow_agent=False, timeout=20)
    s = c.open_sftp()
    s.get(remote, local)
    s.close()
    c.close()
    print("[拉回] %s" % os.path.abspath(local))

    recs = [json.loads(x) for x in open(local, encoding="utf-8") if x.strip()]
    ok = [r for r in recs if not r.get("error")]
    print("记录 %d 条，成功 %d" % (len(recs), len(ok)))
    for r in recs:
        if r.get("error"):
            print("  ERROR", r["case"], r["effort"], r["rep"], r["error"][:120])

    cases = []
    for r in ok:
        if r["case"] not in cases:
            cases.append(r["case"])

    print("\n%-14s %-7s %6s %7s %7s %7s %7s %7s %6s" %
          ("case", "effort", "in", "think", "answer", "total", "pps", "wall_s", "finish"))
    for cs in cases:
        for e in EFFORTS:
            rows = [r for r in ok if r["case"] == cs and r["effort"] == e]
            if not rows:
                continue
            n = len(rows)
            avg = lambda k: sum((r.get(k) or 0) for r in rows) / n
            fins = ",".join(sorted({str(r.get("finish")) for r in rows}))
            print("%-14s %-7s %6.0f %7.1f %7.1f %7.1f %7.1f %7.1f %6s" % (
                cs, e, avg("prompt_tokens"), avg("reasoning_tokens"), avg("answer_tokens"),
                avg("completion_tokens"), avg("pps"), avg("wall_s"), fins))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
