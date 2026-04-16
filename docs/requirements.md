# deep-research-agent — requirements

> These are YOUR requirements. Every decision below came from your answers during the interview. I organized your thinking into a structure; I did not add requirements you didn't express.

## Problem statement (confidence: high)

Closed "Deep Research" modes inside ChatGPT, Claude, and Gemini are black boxes: you can't see how they plan, you can't inspect or swap their components, you can't control their cost, and every run is trapped inside one vendor session. AI engineers who want to build serious research agents need an open, transparent alternative where every piece — planner, subagents, filesystem memory, search — is a clean, swappable component.

## Primary user (confidence: high)

**An AI engineer in the LangChain community** who already knows LangGraph / Deep Agents and is evaluating how to structure their own production-worthy research agent. They will judge the project by reading the code, skimming the README, and clicking through a LangSmith trace — not by running ten queries through it. The demo audience is also the critic.

Secondary "user" (the person actually running queries): **you, the author**, researching AI engineering topics. Your own workflow is the default demo.

## Success criteria (confidence: high)

1. **Clean, portable architecture.** A reader can open the repo, immediately see how the pieces fit together, and fork it to swap in their own middleware without wading through spaghetti. This is the #1 criterion — the code itself is the demo.
2. **Transparent observability via LangSmith.** Every run produces a trace that shows the planner loop, subagent calls, filesystem writes, and final synthesis. The trace should be legible enough to share as a link.
3. **Cost-effective by design.** Filesystem-backed memory keeps the main agent's context small, and the planner decides when to stop. Cost is a consequence of the architecture, not a bolt-on.

## Platform and memory (confidence: high)

- **Filesystem** is the Deep Agents `FilesystemMiddleware` (not raw OS files, not LangGraph's generic state). This keeps the project portable and aligned with the Deep Agents ecosystem.
- **Persistence scope**: the filesystem must persist **across restarts**, not just within a single run or `langgraph dev` session. The agent should be able to build up knowledge over **weeks** as you run more queries against it. This implies a persistent backend (e.g. `StoreBackend`) rather than the ephemeral `StateBackend`; the exact backend choice is a design-phase decision.
- **Secrets** are loaded from a simple `.env` file (Tavily API key, LangSmith key, model provider key).

## User journey (confidence: high)

### Step 1: Trigger
The user runs `langgraph dev` locally and opens LangGraph Studio. They type a research query into the Studio chat panel (e.g. *"Compare LangGraph and CrewAI for production agents"*).

### Step 2: Clarification gate (if needed)
The main agent first evaluates whether the query is specific enough. If the query is too vague, the agent interrupts and asks follow-up questions before building any research plan. The user answers, and only then does planning begin. (The cost of a clarification round is explicitly accepted as worth it to avoid a weak, general report.)

### Step 3: Plan
The main agent writes a research plan — a todo list of subquestions — to the filesystem.

### Step 4: Sequential subagent loop
For each todo, the main agent spawns a **subagent** (one at a time, not in parallel). Each subagent has access to Tavily search and writes its **full gathered content** — search results, excerpts, notes — to its own file in the filesystem. What flows back into the main agent's context is only a **one-line summary** (e.g. *"Gathered 8 sources on LangGraph vs CrewAI state models; key finding: LangGraph uses explicit state schema, CrewAI uses implicit memory"*). That one-liner doubles as the subagent's trace annotation in LangSmith. The main agent only re-reads full file content later, during synthesis, and only for files it explicitly decides it needs. This is the mechanism that keeps the loop cost-effective: the expensive raw content never sits in the main agent's prompt.

After every subagent returns, the main agent refines the todo list: adding new steps, dropping obsolete ones, or resolving contradictions by queueing a follow-up subagent.

### Step 5: Synthesis
When the main agent decides the plan is complete, it reads the relevant files from the filesystem and writes a final timestamped report to disk.

### Step 6: Output
The user receives a timestamped markdown file on the filesystem (e.g. `report-2026-04-14T12-34-56.md`) — new reports never overwrite old ones, so the accumulated work stays intact.

The report has the structure:
1. **Executive summary** (3-5 sentences)
2. **Key findings** (bulleted)
3. **Detailed sections** (one per major subquestion, mirroring the todo list)
4. **Sources** (numbered list with titles and URLs, referenced inline as `[1]`, `[2]`)

Length is unbounded — the agent writes as much as the material warrants. Citations are mandatory and non-negotiable.

Every step above is visible as a LangSmith trace.

## Edge cases handled in v1 (confidence: medium)

- **Vague query**: the agent interrupts before planning and asks clarifying questions via a human-in-the-loop pause. Only proceeds once the query is specific enough.
- **Contradictory or thin evidence during research**: the main agent may queue a follow-up subagent to resolve it (when it judges the gap is material). Any conflicts that still survive into the final report are **flagged transparently** in the prose — no silent averaging, no hidden disagreements.
- **Tavily zero-results**: not treated as a realistic concern for v1; no special handling.

## Uncertainty handling (confidence: medium)

The agent's policy is **transparency first**: when it isn't confident, it surfaces the uncertainty in the final report rather than hiding it behind a confident tone. The main agent is allowed to spend extra subagent runs to reduce uncertainty when it judges the topic is important. Both the "when to stop researching" and "when to chase a conflict" decisions are delegated to the main agent's judgment for v1.

## V1 safety guardrails (confidence: high)

The main agent's judgment governs the planner loop, but it runs **inside three hard safety nets** so a misbehaving planner cannot burn the user's budget or loop forever:

1. **Clarify gate** (pre-research) — if the query is too vague, the outer graph pauses via human-in-the-loop and asks follow-ups before any planning begins.
2. **Iteration cap** (during research) — a configurable maximum number of subagent spawns per run. If the planner tries to exceed it, the graph forces synthesis.
3. **Wall-clock timeout** (during research) — a configurable maximum run duration. If the run exceeds it, the graph forces synthesis and annotates the report that it was time-limited.

## Open questions to revisit before production

1. **Smarter stopping / budget policy.** The v1 guardrails above are a safety net, not a policy. A future version needs a more honest answer to "when is enough, enough?" — candidates: per-run token budgets, cost-aware stopping, a dedicated "are-we-done" evaluator subagent, or a hybrid. Pulled out of v1 because implementing it cleanly requires token-counting infrastructure that isn't in scope yet.
2. **How aggressive the planner should be about chasing contradictions** is the same question wearing a different hat — both fall under an "agent decision policy" that needs design before the agent runs on anyone else's money.
3. **Model selection.** The main agent and subagents both need an LLM. The choice affects cost, quality, and portability. OpenRouter is a candidate (single API key, swap models freely, easy to compare on cost). This is a **design-phase decision** — to be resolved with explicit options and tradeoffs before any code is written.

## Out of scope for v1 (post-v1 roadmap)

These are explicitly deferred, not rejected. Revisit after v1 ships.

1. **Production deployment** — v1 runs on `langgraph dev` only. A best-practice production path is a future conversation.
2. **Batched parallel sync subagents** — explicit v1.1 target. V1 is intentionally sequential so the planner can learn from each subagent before deciding the next step. In v1.1, the loop upgrades to "spawn a batch of N concurrent sync subagents → wait for all → refine the todo list → spawn the next batch" using the standard Deep Agents concurrent-subagents pattern (`max_concurrent_research_units`). Sequential and batched modes should share the same planner prompt contract where possible so the upgrade is a small, contained change.

   *Explicitly not in scope for this project (any version):* Deep Agents v0.5 `AsyncSubAgent` (remote LangGraph server, fire-and-forget via Agent Protocol). That pattern is a separate experiment; it fundamentally changes the user experience to "kick off, check later" and would require deploying a second LangGraph server. It's deliberately kept out of this repo's story so this project stays focused on its thesis: clean, composable middleware inside a single graph.
3. **Multi-user / auth / persistence beyond the filesystem** — no accounts, no database, filesystem only.
4. **Web UI or custom frontend** — LangGraph Studio is the UI for v1.
5. **Multiple search providers** — Tavily only; no Exa, SerpAPI, or Brave fallback.
6. **Cost tracking dashboard / budget enforcement** — tied to the stopping-condition open question above.
7. **Research topic restriction / guardrails** — no filtering forcing queries to be "AI engineering only"; the project is simply optimized for and demoed with AI topics.
8. **Formal evaluation harness** comparing the agent against ChatGPT / Claude / Gemini Deep Research modes. The README may make the argument; v1 doesn't build a benchmark suite to prove it.
9. **MCP integration** — not needed for Tavily-based research in v1.
10. **Benchmark tables in the README** — nice to have, not v1 code scope.

## Delivery format

A LangGraph project runnable via `langgraph dev`, with clean middleware composition, filesystem-first memory, LangSmith tracing enabled out of the box, and a shareable example trace linked from the README.
