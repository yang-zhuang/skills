#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Harvest captured WorkBuddy requests into dated, diffable snapshots.

Snapshots live under  assets/YYYY-MM-DD/  and contain ONLY the parts worth
tracking over time (captures/ itself stays gitignored):

    assets/2026-12-11/
      capture-summary.md         which req files, when, model, counts
      system-prompt/
        system_prompt.filled.md    every UNIQUE system message, in capture order
        system_prompt.template.md  (>=2 prompts) {{var}} placeholders + slots table
        slots/<var>.md             real captured contents of each {{var}}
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
      - same sha in every prompt      -> constant skeleton (kept verbatim)
      - differs across prompts        -> {{block_name}} slot
      - present in only some prompts  -> {{block_name}} slot, kind=optional
    Every dynamic block becomes a `{{variable}}` placeholder whose variable
    IS the block name, so the template reads like a real prompt with holes.
    Each slot's real captured contents are written to
    `system-prompt/slots/<variable>.md` (one section per distinct value,
    labelled with sha and which captures it came from).
    Ends with a round-trip check: skeleton + capture #1 slot values must
    rebuild capture #1's prompt byte-for-byte (proves alignment lost nothing).
    Returns (markdown_text, slots) where slots =
      [(variable, kind, sha, n_variants)] for the summary line.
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
           "Constant blocks are kept verbatim. Every dynamic block is a",
           "`{{variable}}` placeholder where the variable is that block's",
           "name; its real captured contents live in `slots/<variable>.md`.",
           "kind=optional means the block appears in only some captures",
           "(conditional injection: channel, connectors, workspace, memory).",
           ""]
    slots = []      # rows for the table / caller writes slot files
    stats = {"constant": 0, "slot": 0, "optional": 0}
    for key in order:
        present = [i for i, v in enumerate(views) if key in v]
        shas = {views[i][key][0] for i in present}
        lens = sorted(len(views[i][key][1]) for i in present)
        rng = str(lens[0]) if lens[0] == lens[-1] else "%d-%d" % (lens[0], lens[-1])
        if len(present) == n and len(shas) == 1:
            stats["constant"] += 1
            out.append("<!-- CONSTANT BLOCK: %s -->" % key)
            out.append(views[0][key][1].rstrip())
            out.append("")
            continue
        kind = "optional" if len(present) < n else "slot"
        stats[kind] += 1
        out.append("{{%s}}" % key)
        out.append("<!-- fill from: slots/%s.md -->" % key)
        out.append("")
        # one entry per distinct captured value of this slot
        variants = []
        for sha in dict.fromkeys(views[i][key][0] for i in present):
            idxs = [i for i in present if views[i][key][0] == sha]
            files = sorted({f for i in idxs for f in sysps[i][1]})
            variants.append((sha, files, views[idxs[0]][key][1]))
        slots.append((key, kind, len(variants),
                      "%s, len %s" % ("differs in %d captures" % len(shas)
                                      if kind == "slot"
                                      else "present in %d/%d captures"
                                      % (len(present), n), rng),
                      variants))
    out.append("---")
    out.append("")
    out.append("## slots")
    out.append("")
    if slots:
        out.append("| variable | kind | captured values | evidence | contents |")
        out.append("|---|---|---|---|---|")
        for key, kind, nv, ev, _ in slots:
            out.append("| `{{%s}}` | %s | %d | %s | [slots/%s.md](slots/%s.md) |"
                       % (key, kind, nv, ev, key, key))
    else:
        out.append("(no slots — all blocks identical across captures)")
    out.append("")
    out.append("stats: %d constant | %d slot | %d optional"
               % (stats["constant"], stats["slot"], stats["optional"]))
    out.append("")

    # round-trip: skeleton order + capture #1 slot values must rebuild prompt #1
    rebuilt = "".join(views[0][k][1] for k in order if k in views[0])
    ok = rebuilt == sysps[0][0]
    out.append("round-trip check: template + capture #1 slot values rebuilds "
               "capture #1 (%d chars) **%s**"
               % (len(sysps[0][0]), "byte-for-byte OK" if ok else "MISMATCH — bug"))
    out.append("")
    out.append("Note: single-prompt snapshots cannot reconstruct a template — "
               "capture more scenarios (new chat, compact, other workspace, "
               "connectors on/off) and re-harvest.")
    return "\n".join(out) + "\n", slots


def write_slot_files(snap, slots):
    """One markdown file per slot variable, holding its real captured values."""
    if not slots:
        return []
    written = []
    for key, kind, nv, ev, variants in slots:
        parts = ["# slot `%s` — kind: %s, %d captured value(s)" % (key, kind, nv),
                 "",
                 "These are the real block contents WorkBuddy injected in "
                 "place of `{{%s}}`, one section per distinct value." % key,
                 ""]
        for j, (sha, files, text) in enumerate(variants, 1):
            parts.append("## value %d/%d — sha `%s`, %d chars"
                         % (j, len(variants), sha, len(text)))
            parts.append("")
            parts.append("seen in: %s" % ", ".join("`%s`" % f for f in files))
            parts.append("")
            parts.append("```")
            parts.append(text.rstrip("\n"))
            parts.append("```")
            parts.append("")
        p = os.path.join(snap, "system-prompt", "slots", key + ".md")
        w(p, "\n".join(parts) + "\n")
        written.append(p)
    return written


# ---------------------------------------------------------------- write

def w(path, text):
    # newline="\n": on Windows the default text mode would write CRLF,
    # making on-disk files differ from their sha1 in analysis.md
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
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
        purpose = (rec.get("agent_purpose")
                   or hdr.get("X-Agent-Purpose") or hdr.get("x-agent-purpose") or "?")
        ver = hdr.get("X-Client-Version") or hdr.get("x-client-version") or "?"
        conv = (rec.get("conversation_id")
                or hdr.get("X-Conversation-ID") or hdr.get("x-conversation-id")
                or "?")
        atype = (rec.get("agent_type") or hdr.get("X-Agent-Type")
                 or hdr.get("x-agent-type") or "?")
        lines.append("- `%s` at %s  model=%s  messages=%d  tools=%d  "
                     "channel=%s  type=%s  conv=%s  client=%s" % (
            os.path.basename(path), rec.get("captured_at", "?"),
            req.get("model"), len(req.get("messages", [])),
            len(req.get("tools", [])), purpose, atype, str(conv)[:13], ver))
    lines += ["", "unique system prompts: %d   tools: %d" % (len(sysps), len(tools))]
    w(os.path.join(snap, "capture-summary.md"), "\n".join(lines) + "\n")

    # -- system prompt + analysis
    parts = []
    for i, (content, files) in enumerate(sysps, 1):
        parts.append("<!-- unique system prompt #%d, seen in: %s -->\n\n%s"
                     % (i, ", ".join(files), content))
    w(os.path.join(snap, "system-prompt", "system_prompt.filled.md"),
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
    # system_prompt.filled.md and are listed in the template as separate channels.
    if len(sysps) >= 2:
        maxlen = max(len(c) for c, _ in sysps)
        main = [(c, f) for c, f in sysps if len(c) >= maxlen * 0.25]
        light = [(c, f) for c, f in sysps if len(c) < maxlen * 0.25]
        tpl, slots = build_template(main)
        if light:
            extra = ["", "## excluded light-channel prompts", "",
                     "These are not the main harness (different purpose, "
                     "much shorter); full text is in `system_prompt.filled.md`:", ""]
            for c, f in light:
                extra.append("- %d chars, seen in: %s" % (len(c), ", ".join(f)))
            tpl += "\n".join(extra) + "\n"
        w(os.path.join(snap, "system-prompt", "system_prompt.template.md"), tpl)
        write_slot_files(snap, slots)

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
        dup_count = {}
        for folder, name, desc in skill_rows:
            # same name may appear twice (e.g. computer-use ships EN+ZH
            # entries under one folder) — keep both, suffix the later ones
            n = dup_count.get((folder_slug(folder), name), 0) + 1
            dup_count[(folder_slug(folder), name)] = n
            key = name if n == 1 else "%s-%02d" % (name, n)
            sindex[key] = {"folder": folder, "slug": folder_slug(folder),
                           "sha": sha1(desc), "truncated": desc.endswith("…")}
            w(os.path.join(snap, "skills", folder_slug(folder), key + ".md"),
              "# %s\n\n- folder: `%s`\n- description (%d chars%s):\n\n%s\n"
              % (name, folder, len(desc),
                 ", TRUNCATED in system prompt" if desc.endswith("…") else "",
                 desc))
        w(os.path.join(snap, "skills", "index.json"),
          json.dumps(sindex, ensure_ascii=False, indent=2, sort_keys=True))
        # cross-reference: the skill list is a dynamic slot too — but it
        # lives in the Skill tool's description, not the system prompt,
        # so the prompt template alone would miss it. Note it in template.
        tpl_path = os.path.join(snap, "system-prompt",
                                "system_prompt.template.md")
        if os.path.isfile(tpl_path):
            src_note = ("system prompt" if all("from tools" not in b
                                               for b in raw_blocks)
                        else "tools descriptions (not the system prompt)")
            with open(tpl_path, "a", encoding="utf-8", newline="\n") as f:
                f.write("\n## dynamic slots OUTSIDE the system prompt\n\n"
                        "- skill list (%d skills): injected in %s; harvested "
                        "under [../skills/](../skills/) — index.json, raw "
                        "block, one file per skill.\n"
                        % (len(sindex), src_note))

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
    # Snapshot dirs are YYYY-MM-DD or same-day variants YYYY-MM-DD-NN.
    # Lexicographic order matches chronological order here ("" < "-02" …),
    # so a same-day -02 harvest diffs against the same-day baseline.
    dated = re.compile(r"^\d{4}-\d{2}-\d{2}(-\d{2})?$")
    dates = [d for d in os.listdir(out_root)
             if dated.match(d) and d < date]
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
        f = os.path.join(p, "system-prompt", "system_prompt.filled.md")
        return open(f, encoding="utf-8").read().splitlines() if os.path.isfile(f) else []
    d = list(difflib.unified_diff(sys_lines(pdir), sys_lines(cdir),
                                  fromfile=prev + "/system_prompt.filled.md",
                                  tofile=cur + "/system_prompt.filled.md", lineterm=""))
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
            # recursive: works with both flat req-*.json and the newer
            # per-conversation layout captures/<conv-id>/req-NNNN-*.json
            paths += sorted(glob.glob(os.path.join(s, "**", "req-*.json"),
                                      recursive=True))
        else:
            paths.append(s)
    recs = load_captures(paths)
    if not recs:
        sys.exit("no chat-completion captures found in: %s" % ", ".join(srcs))
    harvest(recs, args.out, args.date)


if __name__ == "__main__":
    main()
