#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end demo of the whole pipeline (no real WorkBuddy UI).

Starts a real proxy_capture.py subprocess (capture-only), then acts as a
fake WorkBuddy client across a scenario menu on TWO simulated dates, with
structurally realistic (but entirely synthetic) harness payloads: memory
block, connector block, <agent_skills> with a truncated description,
tools with schemas. Then harvests each date into demo_assets/ so the
cross-date diff is exercised too.

Outputs (both gitignored):
    demo_captures/   req-NNNN.json of the second date only
    demo_assets/2026-12-04/...  baseline snapshot
    demo_assets/2026-12-11/...  evolved snapshot + diff-vs-2026-12-04.md

Usage:
    python demo_round.py
"""

import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
CAP = os.path.join(PKG, "demo_captures")
OUT = os.path.join(PKG, "demo_assets")
PORT = 18800
PY = sys.executable or "python3"

DAY1, DAY2 = "2026-12-04", "2026-12-11"

# ---------------------------------------------------------------- payloads
# Synthetic harnesses, structurally faithful (tags/blocks mimic the real
# shape) but containing no real product text, secrets, or user data.

SPINE = """<product_identity>
You are WorkBuddy, a powerful AI assistant.
</product_identity>

<working_modes>
Autonomous Work: act and deliver.
Quick Q&A: answer only, hands off.
</working_modes>

<response_language>
中文环境，使用简体中文回答。
</response_language>
"""

SPINE_V2 = """<product_identity>
You are WorkBuddy, a capable AI workspace.
</product_identity>

<working_modes>
Autonomous Work: act and deliver.
Quick Q&A: answer only, hands off.
</working_modes>

<response_language>
中文环境，使用简体中文回答。
</response_language>
"""

MEMORY = """<memory>
**工作背景**
用户是后端 Python 开发者，主要项目：数据同步、论文管线。

**个人背景**
中文交流，风格直接、证据驱动，要求实测验证。
</memory>
"""

SKILLS_V1 = """<agent_skills>
skills under folder: C:\\Users\\demo\\skills
- fast-file-sync: 在 Windows 上快速复制或增量同步大量文件，并做三层校验。This skill should b…
- translate-zh: 把英文技术文档翻译成中文，保留术语与代码块。
skills under folder: workbuddy-builtin
- buddy-image-processing: Process existing images: watermark removal, enhancement.
- mini-program-development: 创建、修改、预览和托管发布微信小程序。
</agent_skills>
"""

# day2: translate-zh description rewritten, one skill added
SKILLS_V2 = """<agent_skills>
skills under folder: C:\\Users\\demo\\skills
- fast-file-sync: 在 Windows 上快速复制或增量同步大量文件，并做三层校验。This skill should b…
- translate-zh: 中英互译技术内容，术语表驱动，代码块与链接原样保留。
skills under folder: workbuddy-builtin
- buddy-image-processing: Process existing images: watermark removal, enhancement.
- mini-program-development: 创建、修改、预览和托管发布微信小程序。
skills under folder: C:\\Users\\demo\\plugins\\map
- geo-map-compliance-guard: 地图生成与可视化时强制执行中国地图数据合规。
</agent_skills>
"""

CONNECTOR = """<connector-status>
github GitHub: connected
agent-mail Agent Mail: connected
</connector-status>
"""


def tool(name, desc, props=None):
    return {"type": "function", "function": {
        "name": name, "description": desc,
        "parameters": {"type": "object", "properties": props or {},
                       "required": list(props or {})[:1]}}}


TOOLS_V1 = [tool("Read", "read a file", {"path": {"type": "string"}}),
            tool("Bash", "run a shell command", {"command": {"type": "string"}}),
            tool("Grep", "search file contents", {"pattern": {"type": "string"}}),
            tool("WebSearch", "search the web", {"query": {"type": "string"}}),
            tool("Agent", "spawn a subagent", {"prompt": {"type": "string"}})]

# day2: Read description changed, Grep removed, present_files added
TOOLS_V2 = [tool("Read", "read a file (supports offset/limit)", {"path": {"type": "string"}}),
            tool("Bash", "run a shell command", {"command": {"type": "string"}}),
            tool("WebSearch", "search the web", {"query": {"type": "string"}}),
            tool("Agent", "spawn a subagent", {"prompt": {"type": "string"}}),
            tool("present_files", "show result files to the user",
                 {"files": {"type": "array"}})]


def payload(spine, extra_blocks, tools, user_text, stream=True):
    msgs = [{"role": "system",
             "content": spine + "\n" + "".join(extra_blocks) + "\n# Instructions\nBe concise."}]
    msgs.append({"role": "user", "content": user_text})
    return {"model": "demo-model-v1", "messages": msgs, "tools": tools,
            "stream": stream, "temperature": 0.7}


def scenario_msgs(prefix):
    # one message per scenario, like the scenario menu in dynamic-harness.md
    return [
        (prefix + "-minimal", payload(SPINE_, [], TOOLS_, "你好")),
        (prefix + "-memory-skills",
         payload(SPINE_, [MEMORY, SKILLS_, CONNECTOR], TOOLS_,
                 "现在情况怎么样了")),
    ]


# ---------------------------------------------------------------- plumbing

def wait_port(port, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        try:
            socket.create_connection(("127.0.0.1", port), 0.2).close()
            return True
        except OSError:
            time.sleep(0.1)
    return False


def start_proxy(outdir):
    os.makedirs(outdir, exist_ok=True)
    p = subprocess.Popen(
        [PY, os.path.join(HERE, "proxy_capture.py"),
         "--no-forward", "--port", str(PORT), "--out", outdir],
        stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    if not wait_port(PORT):
        p.kill()
        sys.exit("proxy did not come up on port %d" % PORT)
    return p


def send_all(proxy_out, spine, skills, tools_):
    """temporarily bind day-specific variants, send the scenario menu"""
    global SPINE_, SKILLS_, TOOLS_
    SPINE_, SKILLS_, TOOLS_ = spine, skills, tools_
    for label, pl in scenario_msgs(label_prefix):
        req = urllib.request.Request(
            "http://127.0.0.1:%d/v1/chat/completions" % PORT,
            data=json.dumps(pl).encode("utf-8"),
            headers={"Content-Type": "application/json",
                     "Authorization": "Bearer empty"},
            method="POST")
        with urllib.request.urlopen(req, timeout=15) as r:
            r.read()
        print("  sent %-16s (%d msgs, %d tools)"
              % (label, len(pl["messages"]), len(pl["tools"])))


def harvest(paths_or_dir, date):
    if isinstance(paths_or_dir, str):
        paths_or_dir = [paths_or_dir]
    r = subprocess.run(
        [PY, os.path.join(HERE, "harvest_assets.py"), *paths_or_dir,
         "--date", date, "--out", OUT],
        capture_output=True, text=True, encoding="utf-8")
    print(r.stdout.strip())
    if r.returncode != 0:
        sys.exit("harvest failed:\n" + r.stderr)


def batch_files(before):
    """req-*.json files created after snapshot `before` (a set of names)."""
    return sorted(f for f in set(os.listdir(CAP)) - before if f.endswith(".json"))


def main():
    global label_prefix, SPINE_, SKILLS_, TOOLS_
    shutil.rmtree(CAP, ignore_errors=True)
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(CAP)
    with open(os.path.join(OUT, "README.md"), "w", encoding="utf-8") as f:
        f.write("# ⚠ SYNTHETIC DEMO DATA — 非真实捕获\n\n"
                "本目录由 scripts/demo_round.py 生成：模型名 demo-model-v1，"
                "system prompt 为合成骨架（远短于真实 WorkBuddy 的几万字符），"
                "仅用于验证 捕获→快照→diff 管线。\n"
                "真实数据请用 proxy_capture.py + harvest_assets.py，产出在 ../assets/。\n")

    # one proxy for the whole demo; day batches are separated by file sets
    proxy = start_proxy(CAP)
    try:
        print("== day %s: baseline scenario menu ==" % DAY1)
        before = set(f for f in os.listdir(CAP) if f.endswith(".json"))
        label_prefix = "d1"
        send_all(CAP, SPINE, SKILLS_V1, TOOLS_V1)
        harvest([os.path.join(CAP, f) for f in batch_files(before)], DAY1)

        print("== day %s: harness evolved (skills/tools/prompt drift) ==" % DAY2)
        before = set(f for f in os.listdir(CAP) if f.endswith(".json"))
        label_prefix = "d2"
        send_all(CAP, SPINE_V2, SKILLS_V2, TOOLS_V2)
        harvest([os.path.join(CAP, f) for f in batch_files(before)], DAY2)
    finally:
        proxy.kill()

    print("\ndemo assets ready under: %s" % OUT)


if __name__ == "__main__":
    main()
