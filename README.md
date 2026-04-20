# deep-research-agent

An AI research agent with **persistent, cross-session memory** — built with [LangGraph](https://github.com/langchain-ai/langgraph) + [Deep Agents](https://github.com/langchain-ai/deep-agents), deployed via `langgraph dev`.

Every AI assistant today has the same problem: clear the context and it forgets everything. This agent doesn't. It accumulates immutable, dated, cross-referenced notes to a filesystem and reads them back on demand on every future session — so each run is a strict addition to a growing body of knowledge, not a one-shot that evaporates.

## The thesis

The raw one-shot research capability is commoditized — Perplexity, Gemini Deep Research, ChatGPT Deep Research are all good at it. The moat is **the corpus that accumulates across sessions**: immutable, addressable, cross-referenced. Session 10 is smarter than session 1 because it starts with 10 sessions of distilled knowledge it can cite, extend, and build on — without stuffing any of it into the live context window.

Three design invariants that make this real:
- **Notes are immutable.** Slugs encode `<topic>-<section>-<YYYY-MM-DD>`. On collision, the writer allocates a `-2` disambiguator — never overwrites.
- **The corpus is a graph.** Every note's `references` frontmatter field lists prior-session slugs it built on. Cross-linking is load-bearing, not cosmetic.
- **Retrieval is index-first, not `ls`-first.** A single `read_file` on `/knowledge/topics/_index.md` returns a pipe-table of every note's topic + section + description. The planner picks what's relevant and loads only those files. Retrieval stays constant-cost as the vault grows.

## Architecture — the outer graph

```mermaid
flowchart TB
    START([user query]) --> IG[input_guardrails<br/><sub>length / non-empty checks</sub>]
    IG --> CG[clarify_gate<br/><sub>interrupt if vague</sub>]
    CG --> DA[deep_agent<br/><sub>create_deep_agent with<br/>iteration-cap middleware</sub>]
    DA --> WR[write_report<br/><sub>persist report + topic_notes<br/>update index</sub>]
    WR --> END([final answer])

    subgraph inner [deep_agent core]
        direction TB
        P[planner<br/><sub>Claude Sonnet 4.6</sub>]
        P -->|1. read_file| IDX[(_index.md)]
        P -->|2. read_file per relevant slug| NOTES[(prior topic notes)]
        P -->|3. write_todos| TL[todo list]
        P -->|4. task per gap| R[researcher subagent<br/><sub>Gemini 2.5 Flash<br/>tavily_search ONLY</sub>]
        R -->|structured brief| P
        P -->|5. markdown report + topic_notes JSON| OUT[final message]
    end

    DA -.contains.-> inner

    style DA fill:#e1f5ff,stroke:#0066cc
    style inner fill:#f9f9f9,stroke:#999,stroke-dasharray: 5 5
    style P fill:#fff3e0,stroke:#e65100
    style R fill:#e8f5e9,stroke:#2e7d32
```

Four outer nodes, all guardrails structural (clarify gate, iteration cap, wall-clock timeout) — not prompt-level. The inner deep-agent loop is where the research actually happens: read the index, load prior notes, delegate gaps to a restricted researcher, synthesize, emit notes.

The researcher is deliberately the dumbest agent in the system: **one tool (`tavily_search`), no filesystem, no todos, no summarization.** It runs one search, formats a structured brief (Findings / Entities / Summary with URLs), and returns. The planner does all the thinking.

## Architecture — the filesystem

```mermaid
flowchart LR
    subgraph state [StateBackend — ephemeral]
        direction TB
        SCRATCH["/scratch/<br/><sub>per-run working memory<br/>wiped at graph end</sub>"]
        SCRATCH --> PLAN["/scratch/plan.md<br/><sub>Deep Agents todo list</sub>"]
    end

    subgraph store [StoreBackend — AsyncSqliteStore — persistent]
        direction TB
        KNOW["/knowledge/<br/><sub>the moat lives here</sub>"]
        KNOW --> REPORTS["/knowledge/reports/<br/><sub>per-run reports (immutable)</sub>"]
        KNOW --> TOPICS["/knowledge/topics/<br/><sub>distilled per-section notes (immutable)</sub>"]
        TOPICS --> IDX["/knowledge/topics/_index.md<br/><sub>authoritative pipe-table<br/>slug | topic | section | description | created</sub>"]
        TOPICS --> NOTES["/knowledge/topics/{slug}.md<br/><sub>YAML frontmatter + body<br/>sources:[URLs] references:[prior slugs]</sub>"]
    end

    ROUTER{CompositeBackend<br/>path-prefix router} --> state
    ROUTER --> store

    SUBAGENT[researcher subagent]
    PLANNER[planner]

    SUBAGENT -.uses Tavily, never touches FS.-> ROUTER
    PLANNER -->|read_file| IDX
    PLANNER -->|read_file per slug| NOTES
    PLANNER -->|write_report appends| REPORTS
    PLANNER -->|write_report appends| NOTES
    PLANNER -->|write_report upserts row| IDX

    style state fill:#fff8e1,stroke:#f57c00
    style store fill:#e3f2fd,stroke:#0277bd
    style IDX fill:#fce4ec,stroke:#c2185b,stroke-width:2px
    style NOTES fill:#e8f5e9,stroke:#2e7d32
    style ROUTER fill:#f3e5f5,stroke:#6a1b9a
```

A single `CompositeBackend` routes filesystem operations by path prefix: `/scratch/*` goes to the ephemeral `StateBackend` (lives in graph state, wiped when the run ends), everything else (`/knowledge/*`) goes to the persistent `StoreBackend` backed by `AsyncSqliteStore` at `./langgraph.db`. There is no third category — that discipline is what keeps ephemeral and persistent unambiguously separated.

**A topic note looks like this on disk:**

```yaml
---
slug: langgraph-core-concepts-2026-04-20
topic: "langgraph"
section: "core-concepts"
description: "StateGraph, nodes, edges, state schema, compilation, and checkpointing in LangGraph"
created: 2026-04-20
sources:
  - "https://reference.langchain.com/python/langgraph/graph/state/StateGraph"
  - "https://github.com/LangChain-OpenTutorial/LangChain-OpenTutorial/..."
references: []
---

LangGraph models execution as a directed graph with a shared, typed state...
```

**A session-2 note that builds on session-1 looks like this:**

```yaml
---
slug: langgraph-vs-crewai-comparison-2026-04-20
topic: "langgraph-vs-crewai"
section: "comparison"
description: "Head-to-head comparison of LangGraph and CrewAI for production agent systems"
created: 2026-04-20
sources:
  - "https://www.zenml.io/blog/langgraph-vs-crewai"
references:
  - langgraph-overview-2026-04-20          # ← from session 1
  - langgraph-core-concepts-2026-04-20     # ← from session 1
  - crewai-programming-model-2026-04-20    # ← same session sibling
  - crewai-state-memory-2026-04-20
  - crewai-ecosystem-2026-04-20
---
```

## Demo — cross-session knowledge reuse

Run with `MAIN_AGENT_MODEL=anthropic/claude-sonnet-4.6`, `SUBAGENT_MODEL=google/gemini-2.5-flash`.

**Session 1 — cold start, empty corpus:**
> *"What is LangGraph? Explain its core concepts: StateGraph, nodes, edges, state schema, and how it differs from plain LangChain."*

- `read_file /knowledge/topics/_index.md` → file not found — first session.
- Four `task` calls to the researcher for the four sub-areas.
- Writes **2 topic notes** (`langgraph-overview`, `langgraph-core-concepts`) + a structured 5.8K-char report.
- **12 chat calls, ~98K tokens.**

**Session 2 — warm start, corpus has session 1's notes:**
> *"Compare LangGraph and CrewAI for production agent systems. Cover programming model, state handling, and ecosystem."*

- `read_file /knowledge/topics/_index.md` → returns 2 rows.
- `read_file` on both S1 notes — no fresh research for LangGraph.
- Four `task` calls for the CrewAI side + a comparison synthesis.
- Writes **4 new topic notes**, including a comparison note whose `references` field links both S1 slugs and the three new CrewAI sibling slugs.
- Report prose cites S1 inline: *"LangGraph (as established in `langgraph-core-concepts-2026-04-20`) is built on..."*
- **21 chat calls, ~211K tokens.**

The moat is structurally real: session 2 explicitly stands on session 1 rather than re-doing it, and every emitted note is addressable by other sessions.

## Quickstart

```bash
git clone https://github.com/dannyavrs/deep-research-agent.git
cd deep-research-agent
uv sync

cp .env.example .env
# Fill in: OPENROUTER_API_KEY, TAVILY_API_KEY, LANGSMITH_API_KEY
# Recommended: MAIN_AGENT_MODEL=anthropic/claude-sonnet-4.6
#              SUBAGENT_MODEL=google/gemini-2.5-flash

langgraph dev   # opens LangGraph Studio at http://127.0.0.1:2024
```

## Tech stack

| Component | Choice | Why |
|---|---|---|
| Framework | LangGraph + Deep Agents | Filesystem middleware, subagent delegation, todo planning — all built-in |
| Planner model | Claude Sonnet 4.6 (via OpenRouter) | Handles judgment tasks (gap analysis, cross-linking, prior-note reuse) cleanly; Anthropic prompt-caching middleware gives us a bonus on repeated system-prompt tokens |
| Subagent model | Gemini 2.5 Flash (via OpenRouter) | Researcher is a formatter, not a reasoner — 363 tok/s, $0.15/$0.60 per MTok fits perfectly |
| Search | Tavily | Clean API, good results, LangChain integration |
| Persistence | AsyncSqliteStore | `langgraph dev`-compatible, survives restarts, file-based |
| Tracing | LangSmith | Full visibility into every LLM call, tool use, and subagent dispatch |

Models are swappable via `.env` (`MAIN_AGENT_MODEL`, `SUBAGENT_MODEL`). Everything below in the code layout is a single concern per file.

```
src/deep_research_agent/
├── graph.py                    # outer StateGraph wiring + AsyncSqliteStore
├── state.py                    # ResearchState (Pydantic)
├── models.py                   # ChatOpenRouter factories
├── nodes/
│   ├── input_guardrails.py     # reject empty / malformed query
│   ├── clarify_gate.py         # interrupt() if query is vague
│   ├── deep_agent_node.py      # planner + create_deep_agent assembly
│   └── write_report.py         # persist report + topic notes + upsert _index.md
├── middleware/
│   ├── filesystem.py           # CompositeBackend: /scratch → state, /knowledge → store
│   └── guardrails.py           # MAX_SUBAGENT_CALLS iteration cap
├── subagents/
│   └── researcher.py           # CompiledSubAgent — tavily_search is the ONLY tool
└── tools/
    └── tavily.py               # TavilySearch wrapper
```

## What I learned building this

The full story, bug by bug, is in `docs/phase2-walkthrough.md` and `docs/phase2.5-walkthrough.md`. The `CHANGELOG.md` reads like a lab notebook.

Key lessons, in order of how much they surprised me:

- **The subagent return contract is the bottleneck — the raw file is a red herring.** v1.0 had subagents return a one-line summary and write everything to `/scratch/`, on the theory that the planner could pull from scratch when needed. The planner never did. So topic notes shipped with `sources: []` and generic framing despite Tavily returning real URLs. v1.2 changed the return contract to a structured brief without changing the rest of the system. Result: notes now carry real URLs and proper-noun entities that downstream sessions can build on. *Anything the planner doesn't see in the per-call return value might as well not exist.*

- **Don't trust the library to stop injecting tools.** `create_deep_agent` auto-injects a 4-middleware stack (TodoList + Filesystem + Summarization + PatchToolCalls) into every `SubAgent` spec regardless of what you pass. The researcher had 9+ tools we never asked for, and Flash took them seriously — looping on `write_todos`, delegating nested `task` calls, burning 211K subagent tokens per cold run for what should've been ~5K. Fix: ship the researcher as a pre-compiled `CompiledSubAgent` built via `langchain.agents.create_agent(middleware=[], tools=[tavily_search])`. **−97% subagent tokens, overnight.**

- **A regex with `[^`]*` is a time bomb in any system whose data sometimes contains markdown code identifiers.** A pre-existing parser silently dropped well-formed topic notes whenever the planner quoted code in backticks (`` `callable_agents` ``). It only surfaced when v1.2's richer briefs made the planner quote more specific framework names. Brace-counting beats regex for nested or content-aware structures.

- **Switching the planner model changes the message shape, not just the quality.** Gemini Flash packs prose and the final `topic_notes` JSON into one message. Claude Sonnet splits them across two or three assistant messages. Taking `messages[-1].content` worked for Flash and broke for Sonnet (reports came out with only frontmatter). The robust fix is to walk backward to the last tool message and concatenate every AI message after it.

- **The cross-session memory failure mode wasn't about reading — it was about using.** When debugging "why doesn't the planner use prior notes," I instrumented the tool trace and found the planner DID read the index and DID read the prior notes — and then delegated fresh research on the same sub-areas anyway. Model limitation. The fix was prompt imperatives that make the loaded slugs "ground truth" for downstream steps, plus switching the planner to Sonnet.

- **`ls` scales poorly.** v1.0 used `ls /knowledge/topics/` as the retrieval starting point. At 5 topics it's fine; at 50 it drives the planner to either load too much (context bloat) or guess from filenames (silent moat failure). A single `_index.md` with `(topic, section, description, created)` columns stays constant-cost.

- **Model latency matters more than per-token cost.** DeepSeek V3.2 is cheap but 20–40s per call through OpenRouter. Flash is slightly more expensive per token but 10× faster, and total cost is lower because context doesn't accumulate while waiting.

## License

MIT
