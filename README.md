# deep-research-agent

An AI agent with **persistent, infinite memory** — built with [LangGraph](https://github.com/langchain-ai/langgraph) + [Deep Agents](https://github.com/langchain-ai/deep-agents), deployed via `langgraph dev`.

## The thesis

Every AI assistant today has the same problem: clear the context and it forgets everything. ChatGPT, Claude, Gemini — they all start from scratch every session.

This agent doesn't. It writes knowledge to a filesystem and reads it back on demand. Session 10 is smarter than session 1 because it has 10 sessions of accumulated, organized knowledge it can browse selectively — **without stuffing everything into the context window at once**.

The key ideas:
- **Progressive disclosure** — the agent uses `ls`, `read_file`, `grep` to fetch relevant context on demand, not load everything at once
- **Two-tier storage** — `/scratch/` for ephemeral working memory, `/knowledge/` for persistent long-term memory backed by SQLite
- **Filesystem-first** — subagents write full findings to `/scratch/` and return a structured brief (Findings / Entities / Summary, every item carrying a source URL) so the planner gets the specifics without ever loading the raw file

## How it works

```
START → deep_agent → write_report → END
```

1. Agent checks `/knowledge/topics/` for prior research on the topic
2. Reads any relevant topic notes from past sessions
3. Plans research only for gaps in existing knowledge
4. Delegates to researcher subagents (Tavily web search)
5. Synthesizes combining existing knowledge + new findings
6. `write_report` saves the report + distilled topic notes for future sessions

## Demo: cross-session knowledge reuse

**Session 1** — "What is LangGraph?" (cold start, no prior knowledge)
- `ls /knowledge/topics/` → empty
- Researches from scratch, saves `langgraph.md` topic notes
- **17 seconds, 34K tokens**

**Session 2** — "Compare LangGraph and CrewAI" (warm start)
- `ls /knowledge/topics/` → finds `langgraph.md`
- `read_file /knowledge/topics/langgraph.md` → loads prior knowledge
- Only researches **CrewAI** (already knows LangGraph)
- **33 seconds, 63K tokens** — skipped half the research

Each session makes the next one faster and cheaper.

## Quickstart

```bash
# Clone and install
git clone <repo-url>
cd deep-research-agent
uv sync

# Configure
cp .env.example .env
# Fill in: OPENROUTER_API_KEY, TAVILY_API_KEY, LANGSMITH_API_KEY

# Run
langgraph dev
```

## Tech stack

| Component | Choice | Why |
|-----------|--------|-----|
| Framework | LangGraph + Deep Agents | Filesystem middleware, subagent delegation, todo planning — all built-in |
| Models | Gemini 2.5 Flash (via OpenRouter) | 363 tok/s, $0.15/$0.60 per MTok — fast enough for 7+ LLM calls per cycle |
| Search | Tavily | Clean API, good results, LangChain integration |
| Persistence | AsyncSqliteStore | `langgraph dev`-compatible, survives restarts |
| Tracing | LangSmith | Full visibility into every LLM call and tool use |

Models are swappable via `.env` (`MAIN_AGENT_MODEL`, `SUBAGENT_MODEL`).

## Architecture

```
src/deep_research_agent/
├── graph.py              # outer StateGraph, store wiring
├── state.py              # ResearchState schema
├── models.py             # ChatOpenRouter model factories
├── nodes/
│   ├── deep_agent_node.py    # planner + create_deep_agent assembly
│   └── write_report.py       # report + topic notes persistence
├── middleware/
│   ├── filesystem.py         # CompositeBackend: /scratch/ → ephemeral, /knowledge/ → persistent
│   └── guardrails.py         # iteration cap on subagent calls
├── subagents/
│   └── researcher.py         # Tavily search + file-write contract
└── tools/
    └── tavily.py             # TavilySearch wrapper
```

## What I learned building this

See [`docs/phase2-walkthrough.md`](./docs/phase2-walkthrough.md) for the full story — 8 bugs found and fixed, 3 model pivots, and the realization that the moat isn't the search loop, it's the persistent knowledge layer.

Key lessons:
- **Model latency matters more than per-token cost.** DeepSeek V3.2 is cheap but 20-40s per call through OpenRouter. Gemini Flash is slightly more expensive but 10x faster — and total cost is lower because context doesn't accumulate while waiting.
- **The Deep Agents framework handles the hard parts.** FilesystemMiddleware, SubAgentMiddleware, TodoListMiddleware, SummarizationMiddleware — all auto-included. You configure, not implement.
- **CompositeBackend strips route prefixes.** If your route is `/knowledge/`, then `StoreBackend` sees keys without that prefix. This cost hours of debugging.
- **Prompt engineering for tool use is fragile.** Gemini Flash ignores instructions unless they're at the top, capitalized, and explicit. "IMPORTANT: Your VERY FIRST action must ALWAYS be: ls /knowledge/topics/" works. A polite suggestion in a subsection doesn't.
- **The subagent return contract is the bottleneck — the raw file is a red herring.** v1.0 had subagents return a one-line summary and write everything to `/scratch/`, on the theory that the planner could pull from scratch when needed. The planner never did. So the topic notes shipped with `sources: []` and generic framing despite Tavily returning real URLs. v1.2 changed the return contract to a structured brief (Findings / Entities / Summary, every item with a source URL) without changing the rest of the system. Result: notes now carry real URLs (northflank.com, nhimg.org) and proper-noun entities (Northflank, OAuth2, MicroVMs, Akeyless) that downstream sessions can build on. The lesson: anything the planner doesn't see in the per-call return value might as well not exist.
- **A regex with `[^`]*` is a time bomb in any system whose data sometimes contains markdown code identifiers.** A pre-existing parser silently dropped well-formed topic notes whenever the planner quoted code in backticks (`` `callable_agents` ``). v1.1 was almost certainly affected; v1.2's richer briefs surfaced the bug because the planner now mentions specific framework names more often. Brace-counting beats regex for nested or content-aware structures.

## License

MIT
