# Phase 2 walkthrough — what was built, what broke, and what we learned

## The big picture

The agent is a **personal AI with persistent memory**. It writes knowledge to files and reads them back on demand, so its context window never fills up and it gets smarter over time. Web search (Tavily) is just one tool — the real architecture is the two-tier filesystem that gives the agent infinite, persistent memory.

```
User query
    │
    ▼
┌──────────────────────────────────────────────────┐
│  deep_agent (Gemini 2.5 Flash via OpenRouter)    │
│                                                  │
│  1. Checks memory  ls /knowledge/topics/         │
│  2. Reads notes    read_file relevant topics     │
│  3. Plans          write_todos for gaps only     │
│  4. Delegates      task → researcher subagent    │
│  5. Synthesizes    combines memory + new research│
└──────────┬───────────────────────────────────────┘
           │
           ▼
┌──────────────────────────────────────────────────┐
│  write_report                                    │
│  saves report + topic notes to persistent store  │
└──────────────────────────────────────────────────┘
```

## What each file does

### Models (`models.py`)

Two model factories, both defaulting to Gemini 2.5 Flash:
- `get_main_model()` — the planner/orchestrator
- `get_subagent_model()` — the researcher

Both go through OpenRouter. Model IDs are configurable via `.env`.

### Tools (`tools/tavily.py`)

Thin wrapper around Tavily's search API. Returns web search results (URLs, titles, snippets). Capped at 3 results per query to limit token bloat.

### Subagents (`subagents/researcher.py`)

A SubAgent spec that tells the Deep Agents framework how to create a researcher on demand:
- **System prompt** enforces the filesystem-first contract: write ALL findings to `/scratch/subagent-raw.md`, return only a one-line summary
- **Tools**: Tavily search only
- **One search per delegation** to keep the subagent's context small

### Middleware

**`middleware/filesystem.py`** — CompositeBackend routing:
- `/scratch/*` → `StateBackend` (ephemeral, lost at end of run)
- `/knowledge/*` → `StoreBackend` (persistent SQLite, survives restarts)

**`middleware/guardrails.py`** — Async `@wrap_tool_call` that counts `task` tool calls. When it hits `MAX_SUBAGENT_CALLS`, forces the planner to stop and synthesize.

### Nodes

**`nodes/deep_agent_node.py`** — Assembles the deep agent with: model + planner prompt + researcher subagent + filesystem backend + iteration cap middleware. The planner prompt's first instruction is to check `/knowledge/topics/` for prior knowledge before doing any research.

**`nodes/write_report.py`** — Saves the report to `/knowledge/reports/` and extracts topic notes to `/knowledge/topics/`. Keys are stored WITHOUT the `/knowledge/` prefix because `CompositeBackend` strips the route prefix before delegating to `StoreBackend`.

### Graph (`graph.py`)

`START → deep_agent → write_report → END`. Opens `AsyncSqliteStore` with `isolation_level=None` (autocommit) to avoid transaction conflicts between nodes.

## How a research run actually flows

### Session 1 (cold start — no prior knowledge)

1. Agent calls `ls /knowledge/topics/` → empty
2. Plans research from scratch via `write_todos`
3. Delegates to researcher subagent → Tavily search → writes findings to `/scratch/`
4. Synthesizes and produces topic notes JSON block
5. `write_report` saves report + topic notes to persistent store

### Session 2 (warm start — prior knowledge exists)

1. Agent calls `ls /knowledge/topics/` → finds `langgraph.md`
2. Calls `read_file /knowledge/topics/langgraph.md` → loads prior knowledge
3. Plans research for gaps only (already knows LangGraph, only researches CrewAI)
4. Delegates 1 subagent call instead of 2
5. Synthesizes combining existing knowledge + new research

**This is the moat.** Session 2 is faster and cheaper because it builds on session 1.

## Problems we faced and how we solved them

### Problem 1: Nemotron free-tier can't do tool calling

**Symptom**: The `nvidia/nemotron-3-super-120b-a12b:free` model returns prose instead of structured tool calls when tools are bound via `bind_tools()`.

**Root cause**: Free-tier models on OpenRouter may not support the full tool-calling protocol.

**Fix**: Swapped to the paid tier (`nvidia/nemotron-3-super-120b-a12b` without `:free`). Tool calling works immediately. Later replaced entirely with Gemini 2.5 Flash for speed.

### Problem 2: Sync middleware in async context

**Symptom**: `NotImplementedError: Asynchronous implementation of awrap_tool_call is not available`.

**Root cause**: The `@wrap_tool_call` decorator checks `iscoroutinefunction(func)`. A sync function creates only the sync `wrap_tool_call` method. But `ainvoke()` calls the async path, which doesn't exist.

**Fix**: Make the middleware function `async` and `await handler(request)` instead of `return handler(request)`.

### Problem 3: DeepSeek V3.2 is catastrophically slow through OpenRouter

**Symptom**: A single research run with 2 subagent calls took 5+ minutes and timed out. Each LLM call through OpenRouter took 20-40 seconds.

**Root cause**: DeepSeek V3.2 has good per-token pricing but very high latency through OpenRouter's routing layer. With 7+ sequential LLM calls per subagent cycle, the latency compounds.

**Token analysis** (18 LLM calls, 104K tokens total):
- Planner calls: 5.5K-6.5K prompt tokens each (lean — one-liner contract working)
- Researcher calls: 3K-12K each (context grows as search results accumulate)
- Researchers consumed 63% of total tokens despite being the "cheap" model

**Fix**: Swapped both models to Gemini 2.5 Flash. Same run went from 5+ minutes to **17 seconds**. Token usage dropped from 104K to 34K for session 1.

### Problem 4: Planner reading raw files defeats the filesystem-first invariant

**Symptom**: 99.8K prompt tokens for a 2-subagent run. The planner was reading `/scratch/subagent-{n}-raw.md` files (2-5K tokens each) back into its own context.

**Root cause**: The original planner prompt said "read its raw findings from `/scratch/subagent-{n}-raw.md`." This pulled all the content back into context, undoing the cost savings of having subagents write to files.

**Fix**: Changed the prompt to tell the planner to work from the one-line summaries returned by subagents. "Do NOT read the raw files. The raw files are for the report writer, not for you."

### Problem 5: SQLite transaction conflict between nodes

**Symptom**: `sqlite3.OperationalError: cannot start a transaction within a transaction` when `write_report_node` tries to save to the store after `deep_agent_node` completes.

**Root cause**: The `aiosqlite` connection defaults to `isolation_level=""` which auto-begins transactions. The deep agent's inner graph leaves a transaction state that conflicts with `write_report_node`'s `aput` calls.

**Fix**: Open the connection with `isolation_level=None` (autocommit mode): `await aiosqlite.connect(path, isolation_level=None)`.

### Problem 6: `write_report_node` saves with wrong key prefix

**Symptom**: Agent calls `ls /knowledge/topics/` and gets an empty list, even though files were saved by `write_report_node`.

**Root cause**: `CompositeBackend` strips the route prefix (`/knowledge/`) before delegating to `StoreBackend`. So when the agent calls `ls /knowledge/topics/`, the `StoreBackend` actually searches for keys starting with `/topics/`. But `write_report_node` was saving with the full path `/knowledge/topics/langgraph.md` as the key. The keys never matched.

**Fix**: Save with the prefix stripped: `/topics/langgraph.md` instead of `/knowledge/topics/langgraph.md`. The agent sees `/knowledge/topics/langgraph.md` because `CompositeBackend` re-adds the prefix when presenting results.

### Problem 7: Agent ignores "check memory first" prompt instruction

**Symptom**: Session 2 goes straight to researching without calling `ls /knowledge/topics/` first, despite the prompt saying to.

**Root cause**: Gemini 2.5 Flash is fast but less instruction-following than larger models. The original prompt buried the memory-check instruction in a section header.

**Fix**: Made the instruction impossible to miss: "IMPORTANT: Your VERY FIRST action must ALWAYS be: ls /knowledge/topics/". Moved it to the top of the prompt, before any other instructions. Gemini follows it reliably now.

### Problem 8: `create_file_data` format matters for `StoreBackend`

**Symptom**: Files saved to the store by `write_report_node` are invisible to `StoreBackend.ls()`.

**Root cause**: `StoreBackend` expects file entries to have `created_at` and `modified_at` timestamps. Our initial `_file_data()` helper only included `content` and `encoding`.

**Fix**: Use `create_file_data()` from `deepagents.backends.utils`, which includes all required fields.

## Final performance numbers

| Metric | DeepSeek + Nemotron (initial) | Gemini 2.5 Flash (final) |
|--------|-------------------------------|--------------------------|
| Session 1 (cold) | >5 min (timed out) | **17s** |
| Session 2 (warm) | never tested | **33s** |
| Tokens (session 1) | ~150K (incomplete) | **34K** |
| Knowledge reuse | never worked | **proven** |
| Cost per run | ~$0.15+ | ~$0.02-0.04 |
