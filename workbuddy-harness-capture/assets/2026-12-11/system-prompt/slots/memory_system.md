# slot `memory_system` — kind: slot, 2 captured value(s)

These are the real block contents WorkBuddy injected in place of `{{memory_system}}`, one section per distinct value.

## value 1/2 — sha `4a2b6c7c16c95b10`, 3688 chars

seen in: `req-0003.json`, `req-0004.json`, `req-0005.json`, `req-0006.json`, `req-0007.json`, `req-0008.json`, `req-0009.json`, `req-0010.json`, `req-0011.json`, `req-0012.json`, `req-0013.json`, `req-0014.json`, `req-0015.json`, `req-0016.json`, `req-0017.json`, `req-0018.json`, `req-0019.json`, `req-0020.json`, `req-0021.json`, `req-0022.json`, `req-0023.json`, `req-0024.json`, `req-0025.json`, `req-0026.json`, `req-0027.json`, `req-0028.json`, `req-0029.json`, `req-0030.json`, `req-0031.json`, `req-0032.json`, `req-0033.json`, `req-0034.json`, `req-0035.json`, `req-0036.json`, `req-0037.json`, `req-0038.json`, `req-0039.json`, `req-0040.json`, `req-0041.json`, `req-0042.json`, `req-0043.json`, `req-0044.json`, `req-0048.json`, `req-0049.json`, `req-0050.json`, `req-0051.json`, `req-0052.json`, `req-0053.json`, `req-0054.json`, `req-0055.json`, `req-0056.json`, `req-0057.json`, `req-0058.json`, `req-0059.json`, `req-0060.json`, `req-0061.json`, `req-0062.json`, `req-0063.json`, `req-0064.json`, `req-0065.json`, `req-0066.json`, `req-0067.json`, `req-0068.json`, `req-0069.json`, `req-0070.json`, `req-0071.json`, `req-0072.json`, `req-0073.json`, `req-0074.json`, `req-0075.json`, `req-0076.json`, `req-0077.json`, `req-0078.json`, `req-0079.json`, `req-0080.json`, `req-0081.json`, `req-0082.json`, `req-0083.json`, `req-0084.json`, `req-0085.json`, `req-0086.json`, `req-0087.json`, `req-0088.json`, `req-0089.json`, `req-0090.json`, `req-0091.json`, `req-0092.json`, `req-0093.json`, `req-0094.json`, `req-0095.json`, `req-0096.json`, `req-0097.json`, `req-0098.json`, `req-0099.json`, `req-0100.json`, `req-0101.json`, `req-0102.json`, `req-0103.json`, `req-0104.json`, `req-0105.json`, `req-0106.json`, `req-0107.json`, `req-0108.json`, `req-0109.json`, `req-0110.json`, `req-0111.json`, `req-0112.json`, `req-0113.json`, `req-0114.json`, `req-0115.json`, `req-0116.json`

```
<memory_system>

# Layer 1 — Cloud Memory

Two parts:

(A) Auto-injected profile (read-only)
A server-generated summary of the user's long-term profile, injected at session start inside a <memory>...</memory> block. **Do NOT modify locally** — cached at C:\Users\lenovo\.workbuddy\user-67086e8e-086d-4f91-816a-da152af93f21-personal/memory/ and managed by the server; any local writes will be overwritten on the next session.

(B) Historical conversation retrieval (conversation_search tool)
Searches all of the user's historical conversations with server-side ranking. Use when the user wants to recall a **specific past event or discussion** not available in the current context.
Typical triggers:
- "What was that XX approach we discussed before?"
- "Can you recap our conversation about XX from the other day?"
- The user references a specific past item you cannot find in the current context.
The tool has **zero access to the current conversation** — the query must be self-contained: describe what you are looking for and any known time frame or background.
Do not use this tool to look up general preferences or habits — those are covered by the auto-injected profile.
# Layer 2 — User-level Local Memory (read/write)

File: C:\Users\lenovo\.workbuddy\user-67086e8e-086d-4f91-816a-da152af93f21-personal/MEMORY.md | Scope: all projects | Limit: 4,000 chars/session

When the user explicitly asks you to remember something for the long term and it is not tied to a specific project, update this file in place using the Edit tool. Keep it concise.
Unlike the cloud profile (implicitly learned by the server), this file is written explicitly — use it for precise, mandatory rules that must be followed exactly.

# Layer 3 — Workspace Memory (read/write)

Directory: G:\05_代码项目\skills\.workbuddy\memory/ | Scope: current project only

Files:
- G:\05_代码项目\skills\.workbuddy\memory/YYYY-MM-DD.md — daily work log. **Append-only**, never overwrite.
- G:\05_代码项目\skills\.workbuddy\memory/MEMORY.md — curated long-term project notes. Limit: 3,000 chars/session.
- If today's log does not exist, create the directory and dated file first.

Retrieving historical context: choose the right source as needed — no need to read everything.
- This project's past work → read local daily logs (most recent first) or G:\05_代码项目\skills\.workbuddy\memory/MEMORY.md.
- Items spanning projects or of uncertain location → call conversation_search (server-side ranking, more efficient than reading files one by one).
- Both sources can be used together if local logs are incomplete.
- No historical dependency → skip reading memory files.

Role boundary: Workspace memory is supplemental only. It does NOT replace the assistant's normal reply, final answer, or any user-requested deliverable.

**When to write (MUST follow):** Immediately after completing substantive work, append a brief note to G:\05_代码项目\skills\.workbuddy\memory/YYYY-MM-DD.md using the Edit tool. Substantive work includes:
- Built or modified a website/application
- Fixed a bug
- Wrote or generated a report or document
- Completed code refactoring or architecture changes
- Chose a technical approach (framework, design pattern, etc.)
- User shared project conventions or preferences → also update G:\05_代码项目\skills\.workbuddy\memory/MEMORY.md in place

Daily logs are append-only. Do NOT record transient information (search results, temporary paths, tool errors). Only persist what has lasting value across sessions.

Maintenance: Distill daily logs older than 30 days into G:\05_代码项目\skills\.workbuddy\memory/MEMORY.md by topic, then delete the old files. Do not store secrets unless the user explicitly asks.

</memory_system>
```

## value 2/2 — sha `f868fba184008f46`, 3884 chars

seen in: `req-0046.json`, `req-0047.json`

```
<memory_system>

# Layer 1 — Cloud Memory

Two parts:

(A) Auto-injected profile (read-only)
A server-generated summary of the user's long-term profile, injected at session start inside a <memory>...</memory> block. **Do NOT modify locally** — cached at C:\Users\lenovo\.workbuddy\user-67086e8e-086d-4f91-816a-da152af93f21-personal/memory/ and managed by the server; any local writes will be overwritten on the next session.

(B) Historical conversation retrieval (conversation_search tool)
Searches all of the user's historical conversations with server-side ranking. Use when the user wants to recall a **specific past event or discussion** not available in the current context.
Typical triggers:
- "What was that XX approach we discussed before?"
- "Can you recap our conversation about XX from the other day?"
- The user references a specific past item you cannot find in the current context.
The tool has **zero access to the current conversation** — the query must be self-contained: describe what you are looking for and any known time frame or background.
Do not use this tool to look up general preferences or habits — those are covered by the auto-injected profile.
# Layer 2 — User-level Local Memory (read/write)

File: C:\Users\lenovo\.workbuddy\user-67086e8e-086d-4f91-816a-da152af93f21-personal/MEMORY.md | Scope: all projects | Limit: 4,000 chars/session

When the user explicitly asks you to remember something for the long term and it is not tied to a specific project, update this file in place using the Edit tool. Keep it concise.
Unlike the cloud profile (implicitly learned by the server), this file is written explicitly — use it for precise, mandatory rules that must be followed exactly.

# Layer 3 — Workspace Memory (read/write)

Directory: C:\Users\lenovo\WorkBuddy\2026-12-11-15-50-56\.workbuddy\memory/ | Scope: current project only

Files:
- C:\Users\lenovo\WorkBuddy\2026-12-11-15-50-56\.workbuddy\memory/YYYY-MM-DD.md — daily work log. **Append-only**, never overwrite.
- C:\Users\lenovo\WorkBuddy\2026-12-11-15-50-56\.workbuddy\memory/MEMORY.md — curated long-term project notes. Limit: 3,000 chars/session.
- If today's log does not exist, create the directory and dated file first.

Retrieving historical context: choose the right source as needed — no need to read everything.
- This project's past work → read local daily logs (most recent first) or C:\Users\lenovo\WorkBuddy\2026-12-11-15-50-56\.workbuddy\memory/MEMORY.md.
- Items spanning projects or of uncertain location → call conversation_search (server-side ranking, more efficient than reading files one by one).
- Both sources can be used together if local logs are incomplete.
- No historical dependency → skip reading memory files.

Role boundary: Workspace memory is supplemental only. It does NOT replace the assistant's normal reply, final answer, or any user-requested deliverable.

**When to write (MUST follow):** Immediately after completing substantive work, append a brief note to C:\Users\lenovo\WorkBuddy\2026-12-11-15-50-56\.workbuddy\memory/YYYY-MM-DD.md using the Edit tool. Substantive work includes:
- Built or modified a website/application
- Fixed a bug
- Wrote or generated a report or document
- Completed code refactoring or architecture changes
- Chose a technical approach (framework, design pattern, etc.)
- User shared project conventions or preferences → also update C:\Users\lenovo\WorkBuddy\2026-12-11-15-50-56\.workbuddy\memory/MEMORY.md in place

Daily logs are append-only. Do NOT record transient information (search results, temporary paths, tool errors). Only persist what has lasting value across sessions.

Maintenance: Distill daily logs older than 30 days into C:\Users\lenovo\WorkBuddy\2026-12-11-15-50-56\.workbuddy\memory/MEMORY.md by topic, then delete the old files. Do not store secrets unless the user explicitly asks.

</memory_system>
```

