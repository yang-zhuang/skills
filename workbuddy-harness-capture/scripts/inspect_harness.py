#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Analyze requests captured by proxy_capture.py.

Answers the real questions:
  - what is WorkBuddy's system prompt?            -> system_prompt.md
  - which tools (names + schemas) are exposed?    -> tools.json + console table
  - which skills are listed, and how?             -> console (looks for skill blocks inside system prompt)
  - what else rides in every request?             -> console summary (params, headers)

Usage:
    python inspect_harness.py captures/req-0001.json
    python inspect_harness.py captures/            # uses latest req-*.json
    python inspect_harness.py captures/req-0001.json --out harness_report
Writes (into --out DIR, default harness_report):
    system_prompt.md   every system message, in order
    tools.json         full tool definitions
    messages.json      the whole messages array (for deep dives)
"""

import argparse
import glob
import json
import os
import re
import sys


def find_latest(captures_dir):
    # recursive: flat req-*.json and per-conversation captures/<conv>/req-*.json
    files = sorted(glob.glob(os.path.join(captures_dir, "**", "req-*.json"),
                             recursive=True))
    if not files:
        sys.exit("no req-*.json found in %s — run proxy_capture.py first "
                 "and send one message in WorkBuddy" % captures_dir)
    return files[-1]


def load_record(path):
    with open(path, "r", encoding="utf-8") as f:
        rec = json.load(f)
    req = rec.get("request", rec)
    if "messages" not in req:
        note = rec.get("note") or ""
        print("WARNING: %s has no messages field (%s). "
              "It may be a /v1/models test or a non-chat call; "
              "pick a chat completion capture instead." % (path, note))
        sys.exit(1)
    return rec, req


def brief(s, n=120):
    s = (s or "").replace("\n", " ").strip()
    return s[:n] + ("…" if len(s) > n else "")


def find_skill_traces(system_text):
    """Heuristic: locate skill mentions inside system prompt(s)."""
    patterns = [
        (r"<available_skills>", "</available_skills>"),
        (r"# Available Skills", r"\n# "),
        (r"skills under folder", r"\n\n"),
    ]
    hits = []
    for a, b in patterns:
        m = re.search(a, system_text)
        if m:
            end = system_text.find(b, m.end())
            hits.append(system_text[m.start():end if end > 0 else m.start() + 3000])
    names = sorted(set(re.findall(
        r"(?:^- |^### |\*\*)([a-z][a-z0-9:-]{2,60})(?=\s|\*\*:|$)",
        system_text, re.M)))
    return hits, names


def main():
    ap = argparse.ArgumentParser(description="inspect captured WorkBuddy request")
    ap.add_argument("src", help="req-NNNN.json or a captures/ directory")
    ap.add_argument("--out", default="harness_report", help="report output dir")
    ap.add_argument("--preview", type=int, default=40,
                    help="how many messages to preview in console")
    args = ap.parse_args()

    src = args.src
    if os.path.isdir(src):
        src = find_latest(src)
    rec, req = load_record(src)

    os.makedirs(args.out, exist_ok=True)
    msgs = req["messages"]
    tools = req.get("tools", [])

    # ---- write artifacts
    with open(os.path.join(args.out, "system_prompt.md"), "w", encoding="utf-8") as f:
        f.write("<!-- from %s, captured %s -->\n" %
                (os.path.basename(src), rec.get("captured_at", "?")))
        for i, m in enumerate(msgs):
            if m.get("role") == "system":
                f.write("\n\n---\n\n## system message #%d\n\n%s\n" % (i, m.get("content", "")))
    with open(os.path.join(args.out, "tools.json"), "w", encoding="utf-8") as f:
        json.dump(tools, f, ensure_ascii=False, indent=2)
    with open(os.path.join(args.out, "messages.json"), "w", encoding="utf-8") as f:
        json.dump(msgs, f, ensure_ascii=False, indent=2)

    # ---- console report
    print("=" * 70)
    print("capture      : %s" % src)
    print("captured_at  : %s" % rec.get("captured_at", "?"))
    print("model sent   : %s" % req.get("model"))
    sys_msgs = [m for m in msgs if m.get("role") == "system"]
    other_params = {k: v for k, v in req.items()
                    if k not in ("messages", "model", "tools")}
    print("params       : %s" % json.dumps(other_params, ensure_ascii=False))
    print("system msgs  : %d  (total %d chars)"
          % (len(sys_msgs), sum(len(m.get("content") or "") for m in sys_msgs)))
    print("tools        : %d" % len(tools))
    print("messages     : %d total -> %s" % (
        len(msgs), " ".join("%d:%s" % (i, m.get("role"))
                            for i, m in enumerate(msgs[:args.preview]))))

    print("-" * 70)
    print("TOOL NAMES:")
    names = []
    for t in tools:
        fn = t.get("function", t)
        names.append(fn.get("name", "?"))
    for i in range(0, len(names), 5):
        print("  " + ", ".join(names[i:i + 5]))

    all_sys = "\n".join(m.get("content") or "" for m in sys_msgs)
    hits, skill_names = find_skill_traces(all_sys)
    if hits:
        print("-" * 70)
        print("SKILL BLOCK FOUND in system prompt (%d block(s))" % len(hits))
        for h in hits[:2]:
            print("  " + brief(h, 300))
    if skill_names:
        print("candidate skill-like names in system prompt: %s"
              % ", ".join(skill_names[:40]))

    print("-" * 70)
    print("first 600 chars of system prompt:")
    print((sys_msgs[0].get("content") or "")[:600] if sys_msgs else "(none)")
    print("-" * 70)
    print("written to %s/: system_prompt.md, tools.json, messages.json" % args.out)


if __name__ == "__main__":
    main()
