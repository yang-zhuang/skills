#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Harvest captured WorkBuddy requests into dated, diffable snapshots.

Snapshots live under  assets/YYYY-MM-DD/  and contain ONLY the parts worth
tracking over time (captures/ itself stays gitignored):

    assets/2026-12-11/
      capture-summary.md         which req files, when, model, counts
      system-prompt/
        system_prompt.md         every UNIQUE system message, in capture order
        analysis.md              block inventory: tags, sections, sizes
      tools/
        tools.json               full tool definitions (deduped by name)
        manifest.json            {tool_name: sha1(schema)} for fast diffs
      skills/
        available_skills.raw.md  the raw <available_skills> block
        index.json               {skill: {folder, sha1(desc)}}
        <folder>/<name>.md       one file per skill package
      diff-vs-<prev-date>.md     auto diff against the newest older snapshot

Multiple captures are merged: identical system prompts are deduped
(by sha1), tool/skill sets are unioned. Send one simple message per
scenario (see references/dynamic-harness.md), then harvest them together.

Usage:
    python harvest_assets.py captures/                       # all req-*.json
    python harvest_assets.py captures/req-0001.json ...      # explicit files
    python harvest_assets.py captures/ --date 2026-12-11 --out assets
"""

import argparse
import datetime
import glob
import hashlib
import json
import os
import re
import sys
import difflib

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def sha1(text):
    return hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()[:16]


def brief(s, n=100):
    s = (s or "").replace("\n", " ").strip()
    return s[:n] + ("…" if len(s) > n else "")


# ---------------------------------------------------------------- load

def load_captures(paths):
    recs = []
    for p in paths:
        if not p.endswith(".json"):
            print("skip non-json: %s" % p)
            continue
        try:
            with open(p, "r", encoding="utf-8") as f:
                rec = json.load(f)
        except (json.JSONDecodeError, UnicodeDecodeError):
            print("skip non-json file: %s" % p)
            continue
        req = rec.get("request", rec)
        if not isinstance(req, dict) or "messages" not in req:
            continue
        recs.append((p, rec, req))
    return recs


# ---------------------------------------------------------------- extraction

def unique_system_prompts(recs):
    """[(content, [capture files...])] preserving first-seen order."""
    seen = {}
    order = []
    for path, rec, req in recs:
        for m in req["messages"]:
            if m.get("role") == "system" and m.get("content"):
                h = sha1(m["content"])
                if h not in seen:
                    seen[h] = [m["content"], []]
                    order.append(h)
                seen[h][1].append(os.path.basename(path))
    return [seen[h] for h in order]


def merged_tools(recs):
    by_name = {}
    for path, rec, req in recs:
        for t in req.get("tools", []):
            fn = t.get("function", t)
            name = fn.get("name") or "?"
            if name not in by_name:
                by_name[name] = t
    return by_name


SKILLS_RE = re.compile(r"<(available_skills|agent_skills)>\n(.*?)</\1>", re.S)
ENTRY_RE = re.compile(r"^- ([A-Za-z][\w:.\-]{1,63}):[ \t]*(.*)$")
FOLDER_RE = re.compile(r"^skills under folder:[ \t]*(.+)$")


def folder_slug(path):
    base = re.split(r"[\\/]", path.strip())[-1] or "unknown"
    return re.sub(r"[^\w.\-]", "_", base)[:60]


def parse_skills(block):
    """-> [(folder, name, description)]"""
    skills, folder, cur = [], "(none)", None
    for line in block.split("\n"):
        mf = FOLDER_RE.match(line)
        if mf:
            folder, cur = mf.group(1).strip(), None
            continue
        me = ENTRY_RE.match(line)
        if me:
            cur = [folder, me.group(1), me.group(2)]
            skills.append(cur)
        elif cur is not None and line.strip():
            cur[2] = (cur[2] + " " + line.strip()).strip()
    return skills


TOP_TAG_RE = re.compile(r"^<([a-z][a-z0-9_-]*)>\s*$", re.M)
H2_RE = re.compile(r"^#{1,3} .*$", re.M)


def block_inventory(text):
    """Top-level XML-ish tag blocks + markdown headings, with sizes + sha."""
    rows = []
    starts = [(m.start(), m.group(1)) for m in TOP_TAG_RE.finditer(text)]
    for i, (pos, tag) in enumerate(starts):
        end = starts[i + 1][0] if i + 1 < len(starts) else len(text)
        rows.append((tag, end - pos, sha1(text[pos:end])))
    heads = [(m.start(), m.group(0)) for m in H2_RE.finditer(text)]
    for i, (pos, head) in enumerate(heads):
        end = heads[i + 1][0] if i + 1 < len(heads) else len(text)
        rows.append((head, end - pos, sha1(text[pos:end])))
    return rows


def split_blocks(text):
    """Segment by top-level XML tag blocks -> [(key, text)] in order.

    Text before the first tag becomes "preamble". This coarser split (vs
    block_inventory's overlapping view) is what template alignment uses:
    tag names are stable keys to match the same block across captures.
    """
    starts = [(m.start(), m.group(1)) for m in TOP_TAG_RE.finditer(text)]
    if not starts:
        return [("whole", text)]
    blocks = []
    if starts[0][0] > 0:
        blocks.append(("preamble", text[:starts[0][0]]))
    for i, (pos, tag) in enumerate(starts):
        end = starts[i + 1][0] if i + 1 < len(starts) else len(text)
        blocks.append((tag, text[pos:end]))
    return blocks


def build_template(sysps):
    """Reconstruct the harness template from >=2 differing system prompts.

    Align by tag name across all prompts:
      - same sha in every prompt        -> constant skeleton (kept verbatim)
      - differs across prompts          -> SLOT (dynamic fill)
      - present in only some prompts    -> OPTIONAL SLOT (conditional injection)
    Returns markdown text.
    """
    views = []  # per prompt: {key: (sha, text)}
    for content, files in sysps:
        views.append({k: (sha1(t), t) for k, t in split_blocks(content)})
    n = len(views)
    # key order: prompt #1 order first, then new keys in later prompts
    order = list(views[0].keys())
    seen = set(order)
    for v in views[1:]:
        for k in v:
            if k not in seen:
                order.append(k)
                seen.add(k)

    out = ["# harness template — reconstructed from %d unique system prompts" % n,
           "",
           "Legend: constant blocks are kept verbatim; dynamic regions are",
           "marked `⟦SLOT⟧`. An OPTIONAL slot appears in only some captures",
           "(conditional injection: channel, connectors, workspace, memory...).",
           ""]
    stats = {"constant": 0, "slot": 0, "optional": 0}
    for key in order:
        present = [i for i, v in enumerate(views) if key in v]
        shas = {views[i][key][0] for i in present}
        if len(present) == n and len(shas) == 1:
            stats["constant"] += 1
            out.append("<!-- CONSTANT BLOCK: %s -->" % key)
            out.append(views[0][key][1].rstrip())
            out.append("")
        elif len(present) < n:
            stats["optional"] += 1
            lens = sorted(len(views[i][key][1]) for i in present)
            out.append("⟦OPTIONAL-SLOT: %s | present in %d/%d captures, "
                       "len %s⟧" % (key, len(present), n,
                                    lens[0] if lens[0] == lens[-1]
                                    else "%d-%d" % (lens[0], lens[-1])))
            out.append("")
        else:
            stats["slot"] += 1
            lens = sorted(len(views[i][key][1]) for i in present)
            out.append("⟦SLOT: %s | differs in %d captures, "
                       "len %s⟧" % (key, len(shas),
                                    lens[0] if lens[0] == lens[-1]
                                    else "%d-%d" % (lens[0], lens[-1])))
            out.append("")
    out.append("---")
    out.append("")
    out.append("stats: %d constant | %d slot | %d optional"
               % (stats["constant"], stats["slot"], stats["optional"]))
    out.append("")
    out.append("Note: single-prompt snapshots cannot reconstruct a template — "
               "capture more scenarios (new chat, compact, other workspace, "
               "connectors on/off) and re-harvest.")
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- write

def w(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def harvest(recs, out_root, date):
    snap = os.path.join(out_root, date)
    if os.path.isdir(snap):
        n = 2
        while os.path.isdir(os.path.join(out_root, "%s-%02d" % (date, n))):
            n += 1
        date = "%s-%02d" % (date, n)
        snap = os.path.join(out_root, date)
    os.makedirs(snap, exist_ok=True)

    sysps = unique_system_prompts(recs)
    tools = merged_tools(recs)

    # -- capture summary
    lines = ["# capture summary — %s" % date, ""]
    for path, rec, req in recs:
        hdr = rec.get("headers", {})
        purpose = hdr.get("X-Agent-Purpose") or hdr.get("x-agent-purpose") or "?"
        ver = hdr.get("X-Client-Version") or hdr.get("x-client-version") or "?"
        lines.append("- `%s` at %s  model=%s  messages=%d  tools=%d  "
                     "channel=%s  client=%s" % (
            os.path.basename(path), rec.get("captured_at", "?"),
            req.get("model"), len(req.get("messages", [])),
            len(req.get("tools", [])), purpose, ver))
    lines += ["", "unique system prompts: %d   tools: %d" % (len(sysps), len(tools))]
    w(os.path.join(snap, "capture-summary.md"), "\n".join(lines) + "\n")

    # -- system prompt + analysis
    parts = []
    for i, (content, files) in enumerate(sysps, 1):
        parts.append("<!-- unique system prompt #%d, seen in: %s -->\n\n%s"
                     % (i, ", ".join(files), content))
    w(os.path.join(snap, "system-prompt", "system_prompt.md"),
      "\n\n---\n\n".join(parts) + "\n")

    ana = ["# system prompt analysis — %s" % date, "",
           "sha = first 16 hex of sha1(block text) — identical sha across "
           "snapshots means the block is untouched.", ""]
    for i, (content, files) in enumerate(sysps, 1):
        ana.append("## system prompt #%d  (%d chars, %d occurrence(s))"
                   % (i, len(content), len(files)))
        ana.append("")
        ana.append("| block | chars | sha |")
        ana.append("|---|---|---|")
        for tag, size, h in block_inventory(content):
            ana.append("| %s | %d | `%s` |" % (tag.replace("|", "\\|"), size, h))
        ana.append("")
    w(os.path.join(snap, "system-prompt", "analysis.md"), "\n".join(ana) + "\n")

    # -- reconstructed template (needs >=2 distinct prompts to align).
    # Only align harness-scale prompts: tiny light-channel prompts (e.g.
    # purpose=conversation_topic: 2KB, 0 tools — just titles the chat)
    # would make every real block look "optional". They stay in
    # system_prompt.md and are listed in the template as separate channels.
    if len(sysps) >= 2:
        maxlen = max(len(c) for c, _ in sysps)
        main = [(c, f) for c, f in sysps if len(c) >= maxlen * 0.25]
        light = [(c, f) for c, f in sysps if len(c) < maxlen * 0.25]
        tpl = build_template(main)
        if light:
            extra = ["", "## excluded light-channel prompts", "",
                     "These are not the main harness (different purpose, "
                     "much shorter); full text is in `system_prompt.md`:", ""]
            for c, f in light:
                extra.append("- %d chars, seen in: %s" % (len(c), ", ".join(f)))
            tpl += "\n".join(extra) + "\n"
        w(os.path.join(snap, "system-prompt", "template.md"), tpl)

    # -- tools
    w(os.path.join(snap, "tools", "tools.json"),
      json.dumps([tools[k] for k in sorted(tools)], ensure_ascii=False, indent=2))
    manifest = {name: sha1(json.dumps(t, sort_keys=True, ensure_ascii=False))
                for name, t in tools.items()}
    w(os.path.join(snap, "tools", "manifest.json"),
      json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True))

    # -- skills
    # Skill lists hide in two places: the system prompt (older builds) AND
    # tool descriptions — e.g. the `Skill` tool's description carries a full
    # <available_skills> block (verified 2026-12-11: 8,914 chars in desc,
    # zero in system prompt). Scan both; dedupe blocks by sha.
    raw_blocks, skill_rows, seen_blocks = [], [], set()

    def scan(text, source):
        for m in SKILLS_RE.finditer(text or ""):
            h = sha1(m.group(0))
            if h in seen_blocks:
                continue
            seen_blocks.add(h)
            raw_blocks.append(m.group(0)
                              if source == "system-prompt"
                              else "<!-- from tools: %s -->\n\n%s"
                              % (source, m.group(0)))
            skill_rows.extend(parse_skills(m.group(2)))

    for content, files in sysps:
        scan(content, "system-prompt")
    for name, t in tools.items():
        scan(t.get("function", t).get("description"), name)
    if raw_blocks:
        w(os.path.join(snap, "skills", "available_skills.raw.md"),
          "\n\n<!-- next capture -->\n\n".join(raw_blocks) + "\n")
        sindex = {}
        for folder, name, desc in skill_rows:
            sindex[name] = {"folder": folder, "slug": folder_slug(folder),
                            "sha": sha1(desc), "truncated": desc.endswith("…")}
            w(os.path.join(snap, "skills", folder_slug(folder), name + ".md"),
              "# %s\n\n- folder: `%s`\n- description (%d chars%s):\n\n%s\n"
              % (name, folder, len(desc),
                 ", TRUNCATED in system prompt" if desc.endswith("…") else "",
                 desc))
        w(os.path.join(snap, "skills", "index.json"),
          json.dumps(sindex, ensure_ascii=False, indent=2, sort_keys=True))

    # -- diff vs newest older snapshot
    prev = find_prev(out_root, date)
    diff_vs_prev(out_root, prev, date, snap) if prev else w(
        os.path.join(snap, "diff-vs-previous.md"),
        "# diff\n\nNo previous snapshot in %s — this is the baseline.\n" % out_root)

    print("snapshot written: %s" % snap)
    print("  system prompts: %d unique | tools: %d | skills: %d"
          % (len(sysps), len(tools), len(skill_rows)))
    if prev:
        print("  diff vs %s -> %s" % (prev, os.path.join(snap, "diff-vs-%s.md" % prev)))
    return snap


def find_prev(out_root, date):
    base = re.match(r"^(\d{4}-\d{2}-\d{2})", date).group(1)
    dates = [d for d in os.listdir(out_root)
             if DATE_RE.match(d) and d < base]
    return max(dates) if dates else None


def diff_vs_prev(out_root, prev, cur, snap):
    pdir, cdir = os.path.join(out_root, prev), snap
    out = ["# diff: %s -> %s" % (prev, cur), ""]

    def load_json(p):
        try:
            with open(p, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    tm_old, tm_new = (load_json(os.path.join(pdir, "tools", "manifest.json")),
                      load_json(os.path.join(cdir, "tools", "manifest.json")))
    sk_old, sk_new = (load_json(os.path.join(pdir, "skills", "index.json")),
                      load_json(os.path.join(cdir, "skills", "index.json")))

    def diff_set(title, old, new, changed=True):
        out.append("## %s" % title)
        added, removed = sorted(set(new) - set(old)), sorted(set(old) - set(new))
        out.append("- added: %s" % (", ".join(added) or "无"))
        out.append("- removed: %s" % (", ".join(removed) or "无"))
        if changed:
            mod = sorted(k for k in set(old) & set(new) if old[k] != new[k])
            out.append("- changed: %s" % (", ".join(mod) or "无"))
        out.append("")

    diff_set("tools", tm_old, tm_new)
    diff_set("skills", sk_old, sk_new)

    def sys_lines(p):
        f = os.path.join(p, "system-prompt", "system_prompt.md")
        return open(f, encoding="utf-8").read().splitlines() if os.path.isfile(f) else []
    d = list(difflib.unified_diff(sys_lines(pdir), sys_lines(cdir),
                                  fromfile=prev + "/system_prompt.md",
                                  tofile=cur + "/system_prompt.md", lineterm=""))
    out.append("## system prompt diff (unified, first 300 lines)")
    out.append("")
    if not d:
        out.append("(no textual change)")
    else:
        out.append("```diff")
        out.extend(d[:300])
        if len(d) > 300:
            out.append("... (%d more lines, run difff manually)" % (len(d) - 300))
        out.append("```")
    w(os.path.join(snap, "diff-vs-%s.md" % prev), "\n".join(out) + "\n")


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description="harvest captures into dated snapshots")
    ap.add_argument("src", nargs="+", help="captures dir or specific req-*.json files")
    ap.add_argument("--date", default=datetime.date.today().isoformat())
    ap.add_argument("--out", default="assets")
    args = ap.parse_args()

    srcs = args.src if isinstance(args.src, list) else [args.src]
    paths = []
    for s in srcs:
        if os.path.isdir(s):
            paths += sorted(glob.glob(os.path.join(s, "req-*.json")))
        else:
            paths.append(s)
    recs = load_captures(paths)
    if not recs:
        sys.exit("no chat-completion captures found in: %s" % ", ".join(srcs))
    harvest(recs, args.out, args.date)


if __name__ == "__main__":
    main()
