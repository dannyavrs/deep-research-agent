# deep-research-agent — design

Designed against: [`docs/requirements.md`](./requirements.md)

> Every decision below references a specific choice from the requirements interview. Alternatives that were considered are called out explicitly so a future reader can see not just *what* was chosen but *why*.

---

## Architecture (confidence: high)

### Approach

A **thin outer `StateGraph` wrapping a `create_deep_agent` core** (the "hybrid" architecture, Option C from the design interview).

The outer graph holds the pieces that need to happen *around* the research loop — pieces that would be awkward to bury inside Deep Agents' middleware stack:

```
START
  │
  ▼
┌───────────────────┐
│  input_guardrails │  ← query length / sanity check (hard reject empties)
└────────┬──────────┘
         │
         ▼
┌───────────────────┐
│   clarify_gate    │  ← human-in-the-loop interrupt() if query is vague
└────────┬──────────┘
         │
         ▼
┌───────────────────┐
│   deep_agent      │  ← create_deep_agent(...) with middleware stack
│   (the core)      │     runs the planner loop with iteration cap
└────────┬──────────┘     and wall-clock timeout wrapped around it
         │
         ▼
┌───────────────────┐
│   write_report    │  ← finalize timestamped report-{iso}.md
└────────┬──────────┘
         │
         ▼
        END
```

The deep agent core is configured with:

- `FilesystemMiddleware` backed by a **`CompositeBackend`** — ephemeral scratch in `StateBackend`, persistent knowledge in `StoreBackend`. Primary choice; pure `StoreBackend` is the documented fallback if composite routing turns out to be more trouble than it's worth.
- `SubAgentMiddleware` with one `SubAgent` spec (`researcher`), which has Tavily search as its only tool.
- `TodoListMiddleware` — the planner uses this to write, read, and refine the research plan across iterations.
- A **sequential** subagent loop (v1). Batched parallel is explicitly deferred to v1.1 per the requirements roadmap.

### Why this shape

- **Clean architecture is the #1 success criterion** (requirements §Success criteria 1). Option C gives a reader exactly two levels of structure to understand: an outer graph that shows the pipeline in four labeled nodes, and an inner deep agent that's one declarative middleware stack. A fellow AI engineer can open `graph.py` and see the whole story in under 50 lines. There is no hidden plumbing.
- **The clarify gate is a *before-the-planning* concern.** Putting it inside the deep agent would mean burying an `interrupt()` inside middleware, which is harder to read and harder to reason about. The outer graph is the honest home for it.
- **Guardrails live at the graph boundary, not inside the planner prompt.** Iteration cap and wall-clock timeout are structural safety nets, not planner hints — they belong as code-level checks around the deep agent node, not as language in a system prompt.
- **We don't reinvent the planner loop.** `SubAgentMiddleware` + `TodoListMiddleware` + `FilesystemMiddleware` already implement "plan → delegate → refine" exactly as the requirements describe it. Reimplementing that by hand would be writing plumbing instead of showcasing composition.

### Tradeoffs

**What we give up:**
- **Maximum visibility of the planner loop.** The inner loop runs inside `create_deep_agent`. A reader who wants to understand *how the planner refines the todo list* has to read the Deep Agents source, not our code. That's a real cost for a project whose pitch is "transparent alternative to black boxes." Mitigation: in the README, include a labeled trace screenshot from LangSmith showing the loop in action — the trace is where the transparency actually lives.
- **We're coupled to `deepagents` as a library.** If the Deep Agents API changes in a breaking way (it's still young), we'll feel it. Mitigation: pin `deepagents` at a specific minor version in `pyproject.toml` and upgrade deliberately.

**Alternatives considered:**
- **Option A — pure `create_deep_agent`.** Everything inside one deep agent, clarify gate implemented as a prompt instruction. Rejected because the clarify gate is cleaner as a structural interrupt than as a prompt convention, and because option C gives us somewhere to put the guardrails without polluting middleware.
- **Option B — hand-rolled `StateGraph`.** Build the entire planner loop ourselves as explicit nodes: `plan → run_subagent → refine → ...`. Rejected because the result would look like "I rebuilt Deep Agents badly" instead of "I composed Deep Agents well," which is the wrong story for a project whose thesis is that the open-source ecosystem is powerful.

---

## Data model (confidence: high)

### Core entities

**`ResearchState`** — the outer `StateGraph`'s state (typed with Pydantic or `TypedDict`, final choice at implementation time):

| Field | Type | Required | Notes |
|---|---|---|---|
| `query` | `str` | yes | Original user query, unmodified |
| `clarifications` | `list[dict[str, str]]` | no | `[{question, answer}]` pairs captured during the clarify gate |
| `refined_query` | `str` | no | Post-clarification query the deep agent actually plans against |
| `messages` | `list[BaseMessage]` | yes | LangChain messages, consumed by the deep agent node |
| `subagent_call_count` | `int` | yes | Incremented by a middleware hook; compared against `MAX_SUBAGENT_CALLS` |
| `started_at` | `datetime` | yes | Set at graph entry; used for the wall-clock guardrail |
| `report_path` | `str` | no | Filled in by `write_report`; e.g. `reports/report-2026-04-14T12-34-56.md` |
| `stopped_reason` | `Literal["completed", "iteration_cap", "wall_clock"]` | no | Set when the deep agent node exits; reported in the final `report.md` header if non-`completed` |

**Filesystem contents (managed by `FilesystemMiddleware`):**

- `/scratch/` — ephemeral, backed by `StateBackend`. Per-run subagent working notes. Wiped at end of run.
  - `/scratch/plan.md` — the current todo list (the Deep Agents `TodoList` is itself serialized here)
  - `/scratch/subagent-{n}-raw.md` — the nth subagent's full gathered content (search results, excerpts, quotes)
- `/knowledge/` — persistent, backed by `StoreBackend`. Long-term memory accumulating across runs.
  - `/knowledge/reports/report-{iso_timestamp}.md` — every completed report (never overwritten)
  - `/knowledge/topics/{slug}.md` — **v1 requirement**: distilled per-topic notes the planner writes when it decides something is worth keeping across sessions. This is the mechanism that makes session #2 strictly more informed than session #1 — reports-only persistence gives you "read last time's whole report," topic notes give you "read a reusable fact." Both are v1 for the long-term-memory story to be honest.
  - `/knowledge/topics/_index.md` — **v1.1 requirement**: authoritative table of contents for every topic note. Single markdown file with a pipe-table of `| slug | topic | section | description | created |` rows, sorted by `created` descending. The planner's first action reads this file (not `ls`), uses topic + section + description to decide which notes are relevant to the current query, and only `read_file`s the specific `{slug}.md` files it needs. Keeps retrieval cheap regardless of vault size. The table is a *view*; the topic files themselves remain the source of truth for content — a corrupted index can be regenerated from the files.

**Topic note frontmatter (v1.1).** Every `/knowledge/topics/{slug}.md` file is written with YAML frontmatter of the form:

```yaml
---
slug: ai-agent-deployment-sandboxing-2026-04-19
topic: "AI Agent Deployment"
section: "Sandboxing"
description: "Architectural patterns for sandboxing persistent AI agents in production, including ephemeral environments and kernel-level isolation."
created: 2026-04-19
sources:
  - https://example.com/article
references:
  - ai-agent-deployment-sandboxing-2026-04-01
---
```

- `slug` — globally unique, schema `<topic>-<section>-<YYYY-MM-DD>`. Dates make slugs collision-free across sessions.
- `topic` / `section` — the addressing dimensions. A *topic* is the broad area ("AI Agent Deployment"); a *section* is a narrow sub-area ("Sandboxing"). Both appear as columns in the index, so the planner can pick relevant notes without loading them.
- `description` — one-sentence summary written for a future session deciding whether to load this note (not for a human reader).
- `created` — ISO date (`YYYY-MM-DD`) the note was written. Since notes are immutable there is no `last_updated`; `created` is the only timestamp.
- `sources` — URLs the researcher subagent found during this session. Empty list is allowed.
- `references` — slugs of prior notes this one builds on. Empty list is allowed. This is the mechanism that makes the corpus cross-referenceable instead of a flat pile.

**Collision policy (v1.1: no-overwrite).** Notes are immutable. The planner generates unique slugs per the `<topic>-<section>-<YYYY-MM-DD>` schema, so collisions should not happen. If a collision does occur (same planner-generated slug twice in one session, or the same query re-run in one day), `write_report_node._allocate_unique_slug` appends a `-2`, `-3`, … disambiguator and writes a new file — it **never** overwrites. The index gets one row per file.

Each research run produces new, date-stamped notes that reference earlier ones; the corpus grows monotonically. This is the mechanism that makes the "moat is accumulation" framing real: after N sessions the corpus contains N sessions' worth of cross-referenced, addressable knowledge, not N overwrites of one monolithic note.

### Data flow

1. User submits query → `ResearchState.query` is populated.
2. `input_guardrails` node validates length / non-emptiness → rejects with a clear error if malformed.
3. `clarify_gate` node invokes a small LLM call whose only job is "is this query specific enough to research?" If no, it calls `interrupt()` with clarification questions and **waits**. Once resumed with answers, it builds `refined_query` and appends clarifications to state. If yes, it passes through with `refined_query = query`.
4. `deep_agent` node runs the Deep Agents core. The planner reads `refined_query`, writes `plan.md`, and enters the subagent loop. Each subagent call:
   - Writes its full gathered content to `/scratch/subagent-raw.md` (the expensive bytes live here, not in the main agent's prompt)
   - Returns a **structured brief** to the main agent's context — `## Findings` / `## Entities mentioned` / `## Summary` sections, each finding/entity carrying a source URL from Tavily. The brief preserves specific facts (entity names, URLs) that a one-liner could not carry, while still being much smaller than the raw file. The brief doubles as the LangSmith trace annotation.
   - A middleware hook increments `subagent_call_count`; if it hits `MAX_SUBAGENT_CALLS`, the hook forces the planner toward synthesis on its next turn
   - A separate middleware hook checks `datetime.utcnow() - started_at > WALL_CLOCK_LIMIT`; if so, same forcing behavior
5. When the planner decides it's done (or is forced to stop), the deep agent node returns the final assistant message.
6. `write_report` node reads `/scratch/subagent-*-raw.md` files as the planner requests and writes a timestamped `report-{iso}.md` to `/knowledge/reports/` via the `StoreBackend` (so it persists across restarts). Sets `report_path` on state. In the same node, for every `(topic, section)` pair the planner emitted in its synthesis JSON block, it writes a `/knowledge/topics/<topic>-<section>-<date>.md` note wrapped with YAML frontmatter (`slug`, `topic`, `section`, `description`, `created`, `sources`, `references`), then upserts a row into `/knowledge/topics/_index.md`. **Notes are immutable.** If a slug collides with an existing file, `_allocate_unique_slug` appends a `-2`, `-3`, … disambiguator — the new note is written to the disambiguated key and the prior note is preserved untouched. This is the mechanism by which session #2 can tool-call-fetch reusable facts from session #1 AND build on them without destroying the earlier work — the corpus accumulates instead of collapsing into the latest state.

### Persistence strategy

- **Within a run:** `StateBackend` holds `/scratch/*`. Wiped automatically when the graph run ends.
- **Across runs:** `StoreBackend` holds `/knowledge/*`. Keyed by a fixed namespace (`("deep-research-agent", "knowledge")`). Persistence is achieved by passing an **explicit `SqliteStore("./langgraph.db")` at compile time** inside `build_graph()` — we do *not* rely on `langgraph-cli[inmem]`'s default, which is an ephemeral `InMemoryStore` (confirmed via the `langchain-skills:langgraph-persistence` plugin skill). `langgraph.db` is gitignored. The agent can read previous reports *and* distilled topic notes on future runs and use them as context for related queries — the "weeks of memory" promise from requirements.

---

## Interfaces (confidence: high)

### User-facing interface

- **Primary:** LangGraph Studio UI, launched via `langgraph dev`. User types queries into the chat panel; sees the graph execute node-by-node; reads the final report in the assistant message.
- **Clarification UX:** when the clarify gate interrupts, Studio surfaces the interrupt as a pending input request. The user answers in the same chat panel and the graph resumes.
- **Report artifact:** every completed run writes a `report-{iso}.md` file to the persistent store. Users can view reports via:
  1. The assistant message in Studio (contains the same content as the file).
  2. Reading from the Store namespace directly (e.g. a small `scripts/list_reports.py` helper — nice-to-have, not v1 critical).

### External dependencies

| Dependency | Purpose | Failure handling |
|---|---|---|
| **Tavily** (via `langchain-tavily`'s `TavilySearch`) | Web search for subagents | **One retry with exponential backoff on transient errors**, then return a "search_failed: {reason}" string to the subagent. The subagent logs it, the planner sees the one-liner summary note the failure, and the planner decides whether to retry via a new todo or move on. No hard-fail of the run. |
| **OpenRouter** (via `langchain-openrouter`'s `ChatOpenRouter`) | LLM backend for main agent + subagents | OpenRouter has its own fallback routing internally. If the whole OpenRouter API is unreachable, the LangChain client raises — we let the exception propagate and the graph run fails cleanly. No custom retry layer for v1. **Documented fallback:** swap `ChatOpenRouter(...)` for `init_chat_model("anthropic:claude-sonnet-4-6")` — one-line change — if OpenRouter proves unreliable. |
| **LangSmith** | Tracing | Fire-and-forget; the LangChain SDK swallows tracing failures and the graph continues normally. No code changes needed. |
| **LangGraph Store** (bundled with `langgraph dev`) | Persistent `/knowledge/` backend | If the store is unavailable, the `StoreBackend` raises on write. For v1, this is a hard failure — we assume `langgraph dev` ships with a working store. |

### Internal communication

- **Outer graph ↔ deep agent node:** standard LangGraph state passing — the deep agent receives `messages` and `refined_query` from `ResearchState`, returns updated `messages` and a `stopped_reason`.
- **Main agent ↔ subagent:** via `SubAgentMiddleware`'s `task` tool (standard Deep Agents pattern). Subagent result is a text string — the one-liner. Full content lives on the filesystem and is accessed via `read_file` tool calls when the planner or synthesizer decides it needs it.
- **Middleware ↔ state:** guardrail hooks (`subagent_call_count++`, wall-clock check) run as LangChain middleware hooks that read/write the graph state. These are the enforcement points for the two structural guardrails.

---

## Tech stack (confidence: high)

- **Language / runtime:** Python 3.11+ — required by `deepagents` and modern LangGraph.
- **Framework:** `langgraph` + `deepagents`. LangGraph for the outer `StateGraph`; Deep Agents for the inner planner / subagent / filesystem middleware stack.
- **Key dependencies:**
  - `deepagents` — the middleware stack (pinned to a specific minor version for stability; the library is still evolving)
  - `langgraph` — graph runtime
  - `langgraph-cli[inmem]` — provides `langgraph dev` with the bundled in-process Store
  - `langchain-openrouter` — native LangChain OpenRouter integration (`ChatOpenRouter`)
  - `langchain-tavily` — `TavilySearch` tool
  - `python-dotenv` — loads `.env`
  - `pydantic` — state schema typing
- **Dev tools:** `pyproject.toml` for dependencies, `ruff` for lint/format, `pytest` for unit tests (minimum: one test that the outer graph compiles and one smoke test for the clarify gate). No heavy test harness for v1 — the LangSmith trace is the integration test.
- **Configuration** (via `.env` + module-level constants):
  - `OPENROUTER_API_KEY`, `TAVILY_API_KEY`, `LANGSMITH_API_KEY`, `LANGSMITH_TRACING=true`, `LANGSMITH_PROJECT=deep-research-agent`
  - `MAIN_AGENT_MODEL` — default `deepseek/deepseek-v3.2` via OpenRouter
  - `SUBAGENT_MODEL` — default `nvidia/nemotron-3-super-120b-a12b` via OpenRouter (cheaper, grunt work)
  - `MAX_SUBAGENT_CALLS` — default `10`
  - `WALL_CLOCK_LIMIT_SECONDS` — default `900` (15 min)

---

## Risks (confidence: medium)

### Technical risks, ordered by severity

1. **Planner judgment quality.** The entire "when to stop, when to chase a contradiction, when to refine a todo" policy is delegated to the main agent's LLM judgment. The guardrails cap the blast radius but don't make the planner *smart*. If the planner decides to stop too early, reports will be shallow; if it keeps adding todos, every run hits the iteration cap. This is the single biggest quality lever in the entire project.
2. **OpenRouter tool-calling reliability on free-tier subagent model.** If `nvidia/nemotron-3-super-120b-a12b` is flaky with Tavily's tool schema via OpenRouter's routing layer, subagents will misbehave in hard-to-debug ways — the failure surface is "LLM generates bad tool call" rather than "API returns 500." Free-tier models may also have rate limits or downtime without notice.
3. **`CompositeBackend` routing complexity.** Keeping `/scratch/` ephemeral and `/knowledge/` persistent requires a clear routing rule and disciplined use of paths. If the rule is fuzzy, files end up in the wrong backend and either get lost (scratch in StateBackend wiped too early) or pollute long-term memory with junk.
4. **Clarify gate friction.** If the gate is too aggressive, it becomes annoying and every query triggers follow-ups; if it's too lax, it never fires and vague queries waste budget. Calibration is a prompt-engineering problem, not a code problem, but it's a real risk.
5. **Deep Agents API churn.** The library is young. A minor version bump could break our middleware stack.

*(The "`langgraph dev` Store persistence semantics" item that previously sat at #4 has been resolved — design now mandates an explicit `SqliteStore` at compile time. See §Persistence strategy and §Decisions that refine.)*

### Mitigation

1. **Planner judgment.** Iterate the planner prompt against real LangSmith traces. Include in the system prompt: explicit stopping criteria, examples of when to add a todo vs. synthesize, and the instruction that thin evidence should be flagged in the report rather than hidden. **Fallback:** if quality is bad, lower the `MAX_SUBAGENT_CALLS` default and rely more on depth-per-subagent than breadth.
2. **OpenRouter tool-calling.** Main agent on DeepSeek V3.2 via OpenRouter, subagents on NVIDIA Nemotron 3 Super (free tier) via OpenRouter. Both must pass a tool-calling smoke test (Task 2.1) before any real subagent work. **Fallback:** if Nemotron free-tier is flaky or rate-limited, swap to the paid tier (`nvidia/nemotron-3-super-120b-a12b`) or promote DeepSeek V3.2 for both roles.
3. **CompositeBackend.** Document the routing rule explicitly: *everything under `/scratch/` is ephemeral, everything under `/knowledge/` is persistent, and there is no third category*. Enforce in code by composing the backend with a path-prefix router. **Fallback:** drop to pure `StoreBackend` and rely on per-run namespacing (requirements explicitly allow this fallback).
4. **Clarify gate.** Include a small handful of example queries (3-4 clear, 3-4 vague) in a test file and manually verify the gate fires correctly on each. Re-run after prompt edits.
5. **Deep Agents churn.** Pin the `deepagents` version in `pyproject.toml`. Revisit the pin deliberately, not automatically.

### If time runs out

If you're running out of time before v1 is done, cut in this order:
1. **Wall-clock guardrail** (requirements safety net #3). Iteration cap is more important; wall-clock is belt-and-suspenders.
2. **Free-tier Nemotron for subagents** — swap to paid Nemotron tier or promote DeepSeek V3.2 for both roles. Gets you a working agent faster at slightly higher cost.
3. **`CompositeBackend`** — fall back to pure `StoreBackend` with path namespacing. Requirements explicitly permit this.

**Do not cut:** the clarify gate, the iteration cap, the filesystem-first summary pattern, LangSmith tracing, persistent `/knowledge/reports/`, or persistent `/knowledge/topics/`. Those are the pieces that *are* the demo — the topic notes specifically are what make the "reusable cross-session facts" differentiator real. Cutting any of them means not having v1 at all.

---

## Contradictions with requirements

- None found. Every decision above either implements a specific requirement or resolves an open question with explicit traceability.

## Decisions that refine (not contradict) the requirements

Captured here for visibility so a future reader can see where design went beyond what the requirements said:

1. **The outer graph has four nodes** (`input_guardrails → clarify_gate → deep_agent → write_report`), not just the three implied by requirements (clarify, research loop, output). `input_guardrails` was added as a deliberate safety net to hard-reject empty / malformed input before any LLM call.
2. **Two-tier model split** (DeepSeek V3.2 for main agent, NVIDIA Nemotron 3 Super free-tier for subagents). Requirements said "OpenRouter is a candidate, model choice is a design decision" — design resolves it this way because the filesystem-first architecture already shields the main agent's context from the bulk of the tokens, so spending on a strong reasoning model (DeepSeek V3.2) for the planner has high leverage while subagents benefit from the free-tier cost ($0/token) since their job is straightforward: call Tavily, write results to file, return a one-liner.
3. **`/scratch/` and `/knowledge/` as a concrete path convention** for the `CompositeBackend` routing rule. Requirements named the backend but didn't prescribe the path scheme.
4. **Tavily failure handling is retry-once-then-fail-soft-to-planner**, not hard-fail. Requirements said the agent's response to thin/contradictory evidence is transparency — extending that to "tool failed" seemed the obviously consistent answer.
5. **Explicit `SqliteStore` at compile time, not `langgraph-cli[inmem]` defaults.** Requirements said "persists across restarts, for weeks." The `langchain-skills:langgraph-persistence` plugin skill confirmed the default `InMemoryStore` shipped with `langgraph-cli[inmem]` is ephemeral, so design mandates passing `SqliteStore("./langgraph.db")` to `compile(store=...)` inside `build_graph()` from the start — not as a fallback after a failed verification. `langgraph.db` is gitignored.
6. **`/knowledge/topics/{slug}.md` is v1-required, not v1.1-optional.** The "long-term memory" differentiator is only honest if future sessions can fetch reusable *facts*, not just whole previous reports. Topic notes are the mechanism. The `write_report` node writes both in the same pass.
7. **Topic index file (`/knowledge/topics/_index.md`) as the retrieval mechanism instead of `ls` (v1.1).** The planner's first action is a single `read_file` on the index, not an `ls` of the topics directory. This keeps the first-action token cost constant regardless of vault size — at 5 topics `ls` is fine, at 50 it either drives the planner to read too many files (context bloat) or to guess from filenames (silent moat failure). The index carries topic + section + description + created columns per row so the planner can pick relevant notes with high precision and treat stale notes with appropriate skepticism. The change is deliberately small: it is not FTS5, not a grep tool, not an episodic/semantic split — all of those remain available as v1.2+ work and the index is forward-compatible with any of them. See `docs/scope-guardrails.md` for the explicit exclusions.

8. **No-overwrite / accumulation-is-the-moat (v1.1, reframe).** The earlier design allowed `write_report` to overwrite an existing topic note when the planner re-synthesized the same slug. That made the corpus collapse into whatever the latest session emitted. The v1.1 reframe inverts this: **notes are immutable, slugs carry dates, and the collision policy is "allocate a disambiguator" rather than "overwrite."** Rationale: the research capability itself (one agent runs Tavily + synthesis) is commoditized by Perplexity / Gemini Deep Research / ChatGPT Deep Research. The differentiator has to be the *corpus that accumulates across sessions* — immutable, addressable, cross-referenced. The `references` frontmatter field lets each note cite prior notes it built on, so the corpus becomes a graph of dated knowledge, not a pile of latest-wins blobs. Decomposition (§7 planner prompt) ensures each note is narrow enough to be independently reusable. Together these three — immutability, cross-referencing, decomposition — are what make the moat real. E2E run on 2026-04-19 confirmed all five success criteria under this policy (session 2 was faster AND cheaper than session 1 AND cited session 1 notes by slug).

9. **Researcher subagent return contract is a structured brief (v1.2).** The v1.0–v1.1 contract had subagents return a one-line summary (≤100 chars). The v1.1 e2e review showed this was too compressed to carry source URLs or specific entity names — topic notes shipped with `sources: []` and generic framing ("companies use sandboxing") despite Tavily returning real URLs and specific facts. The fix: the researcher returns a structured brief with `## Findings` (specific facts + URLs), `## Entities mentioned` (proper-noun company/product/framework names + URLs), and `## Summary` (2–4 sentences of context, no new facts). Hard ceiling 1200 tokens, target 400–800. Raw content continues to live in `/scratch/subagent-raw.md` and the planner continues not to read scratch files — only the per-call return value changes. This is a subagent-contract refinement; no other part of the system changes.
