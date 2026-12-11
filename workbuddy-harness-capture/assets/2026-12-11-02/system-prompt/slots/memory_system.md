# slot `memory_system` — kind: slot, 2 captured value(s)

These are the real block contents WorkBuddy injected in place of `{{memory_system}}`, one section per distinct value.

## value 1/2 — sha `08b4f04c97788b6b`, 3884 chars

seen in: `req-0120-conversation.json`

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

Directory: C:\Users\lenovo\WorkBuddy\2026-12-11-16-06-51\.workbuddy\memory/ | Scope: current project only

Files:
- C:\Users\lenovo\WorkBuddy\2026-12-11-16-06-51\.workbuddy\memory/YYYY-MM-DD.md — daily work log. **Append-only**, never overwrite.
- C:\Users\lenovo\WorkBuddy\2026-12-11-16-06-51\.workbuddy\memory/MEMORY.md — curated long-term project notes. Limit: 3,000 chars/session.
- If today's log does not exist, create the directory and dated file first.

Retrieving historical context: choose the right source as needed — no need to read everything.
- This project's past work → read local daily logs (most recent first) or C:\Users\lenovo\WorkBuddy\2026-12-11-16-06-51\.workbuddy\memory/MEMORY.md.
- Items spanning projects or of uncertain location → call conversation_search (server-side ranking, more efficient than reading files one by one).
- Both sources can be used together if local logs are incomplete.
- No historical dependency → skip reading memory files.

Role boundary: Workspace memory is supplemental only. It does NOT replace the assistant's normal reply, final answer, or any user-requested deliverable.

**When to write (MUST follow):** Immediately after completing substantive work, append a brief note to C:\Users\lenovo\WorkBuddy\2026-12-11-16-06-51\.workbuddy\memory/YYYY-MM-DD.md using the Edit tool. Substantive work includes:
- Built or modified a website/application
- Fixed a bug
- Wrote or generated a report or document
- Completed code refactoring or architecture changes
- Chose a technical approach (framework, design pattern, etc.)
- User shared project conventions or preferences → also update C:\Users\lenovo\WorkBuddy\2026-12-11-16-06-51\.workbuddy\memory/MEMORY.md in place

Daily logs are append-only. Do NOT record transient information (search results, temporary paths, tool errors). Only persist what has lasting value across sessions.

Maintenance: Distill daily logs older than 30 days into C:\Users\lenovo\WorkBuddy\2026-12-11-16-06-51\.workbuddy\memory/MEMORY.md by topic, then delete the old files. Do not store secrets unless the user explicitly asks.

</memory_system>
```

## value 2/2 — sha `4a2b6c7c16c95b10`, 3688 chars

seen in: `req-0121-conversation.json`, `req-0122-conversation.json`, `req-0123-conversation.json`, `req-0124-conversation.json`, `req-0125-conversation.json`, `req-0126-conversation.json`, `req-0127-conversation.json`, `req-0128-conversation.json`, `req-0129-conversation.json`, `req-0130-conversation.json`, `req-0131-conversation.json`, `req-0132-conversation.json`, `req-0133-conversation.json`, `req-0134-conversation.json`, `req-0135-conversation.json`, `req-0136-conversation.json`, `req-0137-conversation.json`, `req-0138-conversation.json`, `req-0139-conversation.json`, `req-0140-conversation.json`, `req-0141-conversation.json`, `req-0142-conversation.json`, `req-0145-conversation.json`, `req-0146-conversation.json`, `req-0147-conversation.json`, `req-0148-conversation.json`, `req-0150-conversation.json`, `req-0151-conversation.json`, `req-0152-conversation.json`, `req-0153-conversation.json`, `req-0154-conversation.json`, `req-0155-conversation.json`, `req-0156-conversation.json`, `req-0157-conversation.json`, `req-0158-conversation.json`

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

