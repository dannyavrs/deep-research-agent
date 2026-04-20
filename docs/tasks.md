# deep-research-agent — tasks

Derived from: [`docs/requirements.md`](./requirements.md) and [`docs/design.md`](./design.md)

---

## Standing rule for implementation

Before writing code for any task below, **invoke the matching `langchain-skills` plugin skill** (listed next to each task as `🧠 skill: <name>`). Those skills pull in the current LangChain / LangGraph / Deep Agents patterns — they're more authoritative than model training data, which may lag behind real releases (the Deep Agents v0.5 discussion during design was a concrete example of why this matters).

When a task has no skill listed, no invocation is needed — it's generic Python / project plumbing.

---

## Phase 1 — Foundation

**Goal:** A runnable (empty) LangGraph project that starts under `langgraph dev`, loads in Studio, and emits traces to LangSmith. Persistence strategy is verified before any real code is built on top of it.

- [ ] **Task 1.1 — Scaffold the project**
  Create `pyproject.toml` with pinned dependencies (`deepagents`, `langgraph`, `langgraph-cli[inmem]`, `langchain-openrouter`, `langchain-tavily`, `python-dotenv`, `pydantic`), an `.env.example` with the five required keys (`OPENROUTER_API_KEY`, `TAVILY_API_KEY`, `LANGSMITH_API_KEY`, `LANGSMITH_TRACING=true`, `LANGSMITH_PROJECT=deep-research-agent`), and a `src/deep_research_agent/` package layout.
  **Acceptance:** `uv sync` (or `pip install -e .`) succeeds. `python -c "import deep_research_agent"` works.
  **Complexity:** small
  🧠 skill: `langchain-skills:langchain-dependencies`

- [ ] **Task 1.2 — Create `langgraph.json`**
  Point the config at a stub `build_graph()` entry in `src/deep_research_agent/graph.py` that returns a trivially compiled `StateGraph`.
  **Acceptance:** `langgraph dev` starts without errors and Studio loads the graph.
  **Complexity:** small
  🧠 skill: `langchain-skills:langgraph-fundamentals`

- [ ] **Task 1.3 — Wire explicit `SqliteStore` and verify round-trip persistence**
  The `langchain-skills:langgraph-persistence` plugin skill confirms `langgraph-cli[inmem]`'s default `InMemoryStore` is ephemeral, so we skip the "try default first" dance. Instantiate `SqliteStore("./langgraph.db")` inside `build_graph()` and pass it to `compile(store=...)`. Add `langgraph.db` to `.gitignore`. Then write a one-off `scripts/verify_store_persistence.py` that opens the same `SqliteStore` directly, calls `store.put(("deep-research-agent", "knowledge"), "test-persistence", {"value": "hello"})`, exits; kill `langgraph dev`; restart; run a second invocation that reads the key back via `store.get(...)` and asserts. **Do not proceed to Phase 2 until this passes** — the whole "weeks of memory" promise depends on it.
  **Acceptance:** a key written in one `langgraph dev` session is readable in the next session.
  **Complexity:** small
  🧠 skill: `langchain-skills:langgraph-persistence`

- [ ] **Task 1.4 — Implement trivial echo graph**
  `START → echo → END`, where `echo` just copies `query` into a final assistant message. Proves the `ResearchState` schema, the outer graph wiring, and the LangSmith tracing pipeline all work end-to-end.
  **Acceptance:** submitting a query in Studio returns the query back as a message; the run appears as a trace in LangSmith.
  **Complexity:** small
  🧠 skill: `langchain-skills:langgraph-fundamentals`

- [ ] **Verify Phase 1:** `langgraph dev` starts, Studio loads, echo query returns, LangSmith trace appears, and a key written to the `SqliteStore` under `("deep-research-agent", "knowledge")` in one session is readable in the next.

---

## Phase 2 — Core research loop

**Goal:** A working (but minimally-guarded) research agent. A real query produces a real timestamped, cited report on disk, with a legible LangSmith trace. A **hardcoded iteration cap is already in place** so misbehaving planner runs can't infinite-loop.

- [ ] **Task 2.1 — ⚠️ Configure `ChatOpenRouter` with two-model split** *(RISKY — design §Risks #2)*
  Create `src/deep_research_agent/models.py`: `get_main_model()` returns `ChatOpenRouter(model="deepseek/deepseek-v3.2")`, `get_subagent_model()` returns `ChatOpenRouter(model="nvidia/nemotron-3-super-120b-a12b:free")`. Write a **tool-calling smoke test** that binds a trivial tool (e.g. `add(a, b)`) to the Nemotron model and verifies it produces a well-formed tool call. If Nemotron free-tier tool-calling via OpenRouter is flaky, swap to paid tier or promote DeepSeek V3.2 for subagents and flag for later. Do not discover this problem inside the research loop — verify in isolation.
  **Acceptance:** Nemotron tool-calling smoke test passes; DeepSeek V3.2 smoke test passes.
  **Complexity:** small
  **Risk:** flaky cheap-model tool-calling is the second-most-likely cause of inexplicable v1 failures.
  🧠 skill: `langchain-skills:langchain-fundamentals`

- [ ] **Task 2.2 — Wire up `TavilySearch` tool (happy path only)**
  Import `TavilySearch` from `langchain-tavily`, configure it from `TAVILY_API_KEY`. No retry, no fail-soft logic yet — that comes in Phase 3.
  **Acceptance:** a direct call to the tool with a known query returns results.
  **Complexity:** small

- [ ] **Task 2.3 — Define the `researcher` `SubAgent` spec**
  Write the researcher prompt, bind `TavilySearch` as its only tool, configure it to use the subagent model from 2.1. The prompt must instruct: *write full gathered content to `/scratch/subagent-{n}-raw.md` via `write_file`, return only a one-line summary* — this contract is what makes the cost-effectiveness story real.
  **Acceptance:** the subagent spec instantiates without error; the prompt explicitly enforces the file-write + one-line-summary contract.
  **Complexity:** small
  🧠 skill: `langchain-skills:deep-agents-orchestration`

- [ ] **Task 2.4 — ⚠️ Assemble `FilesystemMiddleware` with `CompositeBackend`** *(RISKY — design §Risks #3)*
  Implement the path router: `/scratch/*` → `StateBackend` (ephemeral), `/knowledge/*` → `StoreBackend` (persistent). Write a standalone unit test for the router **before plugging it into the agent** — give it a list of paths and assert the right backend is selected. Document the routing rule inline as a single comment because the invariant is not obvious from the code alone. **Fallback** (design-approved): drop to pure `StoreBackend` with namespacing if this proves too fragile.
  **Acceptance:** router unit tests pass for both `/scratch/*` and `/knowledge/*` paths; wiring into `FilesystemMiddleware` compiles.
  **Complexity:** medium
  **Risk:** the architectural heart of the cost-effectiveness claim.
  🧠 skill: `langchain-skills:deep-agents-memory`

- [ ] **Task 2.5 — Assemble the deep agent core**
  Call `create_deep_agent(model=..., subagents=[researcher], middleware=[FilesystemMiddleware(...), SubAgentMiddleware(...), TodoListMiddleware(...)])`. Wrap it as the `deep_agent` node in the outer `StateGraph`. Read `refined_query` from state, pass it in as the user message.
  **Acceptance:** `build_graph()` compiles a graph that has the deep_agent node wired in place of the echo node from 1.4.
  **Complexity:** medium
  🧠 skill: `langchain-skills:deep-agents-core`

- [ ] **Task 2.6 — Hardcoded iteration cap safety net**
  Implement the `subagent_call_count` increment as a `SubAgentMiddleware` hook (or the nearest-equivalent hook point the current Deep Agents API exposes — **verify the hook signature with the middleware skill before writing it**). Hardcode `MAX_SUBAGENT_CALLS = 10` as a module constant for now. When the count reaches the cap, push a synthesis-forcing instruction into the planner's next turn. Mark `stopped_reason = "iteration_cap"` on state. No env-var configuration yet — that's Phase 3's job.
  **Acceptance:** a deliberately pathological test query (e.g. "research every possible subtopic") hits the cap within 10 subagent calls and the run terminates cleanly.
  **Complexity:** medium
  🧠 skill: `langchain-skills:langchain-middleware`

- [ ] **Task 2.7 — Implement the `write_report` node (reports + topic notes)**
  Reads the deep agent's final assistant message + any `/scratch/subagent-*-raw.md` files the planner synthesized from, writes a timestamped `report-{iso}.md` to `/knowledge/reports/` via `StoreBackend`, sets `report_path` on state. The report header includes `stopped_reason` if not `"completed"` (already wired in 2.6). **In the same node**, for every topic the planner flagged as worth keeping across sessions (instruct this in the planner prompt: "at synthesis time, emit a list of `{slug, distilled_note}` pairs for facts a future research session on a related topic would want to re-use"), write one `/knowledge/topics/{slug}.md` file per pair via the same `StoreBackend`. Topic notes never overwrite — if a slug collides, append a timestamp suffix. This is the v1 mechanism that makes session #2 strictly more informed than session #1.
  **Acceptance:** a query produces both (a) a timestamped report file in `/knowledge/reports/` and (b) at least one `/knowledge/topics/{slug}.md` file, both of which survive a `langgraph dev` restart.
  **Complexity:** small-medium

- [ ] **Task 2.8 — First real end-to-end run + planner prompt tuning** *(iterative)*
  Run the fixed test query (*"Compare LangGraph and CrewAI for production agents"*), inspect the LangSmith trace, iterate on the planner system prompt until the loop behaves reasonably: builds a sensible todo list, delegates to subagents, refines between runs, stops at a sane depth, writes a cited report. This is where **design §Risks #1 (planner judgment)** becomes tunable.
  **Acceptance:** three different test queries each produce a report that would pass a "would I share this on Twitter?" smell test.
  **Complexity:** medium (iterative — expect multiple passes)
  **Risk:** the biggest quality lever in the project.

- [ ] **Verify Phase 2:** a real research query produces a real timestamped cited report *and* at least one `/knowledge/topics/{slug}.md` note, both readable after a `langgraph dev` restart. The LangSmith trace clearly shows `plan → [subagent, summary, refine] × N → synthesize`, and a pathological query hits the hardcoded cap cleanly instead of running forever.

---

## Phase 2.5 — Topic index (v1.1, pre-ship)

**Goal:** Replace the planner's first action (`ls /knowledge/topics/`) with a single `read_file` of an authoritative index. Retrieval cost becomes constant in vault size, and each topic note carries `last_updated` + `sources` frontmatter so staleness is visible at read time. No new scope beyond this — grep, FTS5, and episodic/semantic splits are all deferred. See `v1.1-topic-index-spec.md` for the full spec and `docs/scope-guardrails.md` for the explicit exclusions.

- [ ] **Task 2.5.1 — Define topic note frontmatter format**
  YAML frontmatter with keys `slug`, `description`, `last_updated`, `sources` (list of URLs, empty list allowed). Documented in `docs/design.md` §Data model → "Topic note frontmatter (v1.1)".
  **Acceptance:** spec language in `docs/design.md` matches the format used by the implementation.
  **Complexity:** small

- [ ] **Task 2.5.2 — Implement `_update_topic_index` helper in `write_report.py`**
  Read existing `/topics/_index.md` via `store.aget(STORE_NAMESPACE, ...)` (keys are stripped of the `/knowledge/` prefix — same pattern as reports). Parse the pipe-table rows with simple `split("|")` — no markdown parser. Upsert by `slug`. Sort rows by `last_updated` descending. Re-serialize and write back via `store.aput(..., create_file_data(content))`. Handle the "file does not exist" case by starting with an empty table skeleton. On malformed input, log a warning and overwrite with a fresh empty table (rebuild-from-files is deferred to v1.2).
  **Acceptance:** unit tests cover: missing file → new table with one row; existing file → upsert preserves other rows; same-slug upsert replaces in place; rows are sorted desc.
  **Complexity:** small-medium

- [ ] **Task 2.5.3 — Update `write_report_node` to use frontmatter and maintain the index**
  For each topic in the `topic_notes` JSON block: build frontmatter from `slug` + `description` + `sources` + today's ISO date, prepend to note body, call `create_file_data(...)`, write to `/topics/{slug}.md`. **Overwrite on collision** (retire the `-{iso}` suffix branch) — the index tracks logical topics, so forked files would break the model. After each topic write, call `_update_topic_index` with the same slug/description/date.
  **Acceptance:** writing a topic produces a file with valid frontmatter; the index gets one row per logical slug; a repeat write on the same slug overwrites the file and updates (not duplicates) the row.
  **Complexity:** small

- [ ] **Task 2.5.4 — Update planner prompt to read the index instead of `ls`**
  In `src/deep_research_agent/nodes/deep_agent_node.py`, replace the `ls /knowledge/topics/` first-action block with an instruction to `read_file /knowledge/topics/_index.md`. Include guidance: descriptions tell the planner which topics are relevant; only `read_file` the specific `{slug}.md`s it needs; if the index does not exist (first-ever session), skip and start planning fresh; factor `last_updated` into how much to trust a note.
  **Acceptance:** the planner's first tool call in a LangSmith trace is `read_file /knowledge/topics/_index.md`, not `ls`.
  **Complexity:** small

- [ ] **Task 2.5.5 — Update topic-notes JSON block to include `description`**
  The block the planner emits at synthesis time becomes `{"topic_notes": [{"slug": ..., "description": ..., "note": ...}]}`. Add a short instruction near the block telling the planner that the description should be written for *a future session deciding whether this note is relevant*, not for a human reader.
  **Acceptance:** synthesis output contains a description field on every topic; missing-description entries are skipped by the writer (don't produce partial index rows).
  **Complexity:** small

- [ ] **Task 2.5.6 — Write `tests/test_topic_index.py`**
  Five tests per spec §5: (a) single write → one-row index with correct slug/description/today's date; (b) two different topics → two rows; (c) same-slug update → still one row, description and `last_updated` refreshed; (d) persistence across `build_graph()` teardown and reopen (covers the `AsyncSqliteStore` round-trip); (e) frontmatter parses as valid YAML and contains `slug`/`description`/`last_updated`/`sources`. Use `pytest` with `asyncio` following the existing `tests/test_composite_backend_router.py` and `tests/test_graph_compiles.py` patterns.
  **Acceptance:** all five tests pass; existing tests still pass.
  **Complexity:** medium

- [ ] **Verify Phase 2.5:** end-to-end run with a cold `langgraph.db` on the demo pair *("companies deploying AI agents 2026"* then *"deep dive Browserbase bb agent"*). Session 1's first step is `read_file /knowledge/topics/_index.md` returning nothing; session 2's first step reads the populated index, then targets only relevant topic files, and reduces subagent work. Topic files on disk have valid frontmatter; the index has exactly one row per logical topic, sorted desc.

---

## Phase 2.6 — Researcher brief contract (v1.2)

**Goal:** Replace the researcher subagent's one-line return with a structured brief (`## Findings` / `## Entities mentioned` / `## Summary`) so source URLs and specific entity names actually reach the planner. Targets the v1.1 e2e finding that topic notes shipped with `sources: []` despite Tavily returning real URLs. Single scoped change. See `v1.2-researcher-spec.md` for the full spec and `docs/scope-guardrails.md` for the explicit out-of-scope items.

- [ ] **Task 2.6.1 — Replace `RESEARCHER_SYSTEM_PROMPT` with structured brief version**
  In `src/deep_research_agent/subagents/researcher.py`, swap the existing one-liner prompt for the structured-brief prompt from `v1.2-researcher-spec.md` §1. Keep `get_researcher_subagent_spec()` unchanged. Hard ceiling 1200 tokens, target 400–800. Every finding/entity must carry a `Source: <URL>`. No changes anywhere else.
  **Acceptance:** the file's prompt contains the markers `## Findings`, `## Entities mentioned`, `## Summary`, and `Source: <URL>`. The old `one-line summary (under 100 characters)` string is gone.
  **Complexity:** small

- [ ] **Task 2.6.2 — Write `tests/test_researcher_brief_format.py`**
  Plain pytest, same style as `tests/test_composite_backend_router.py`. Four assertions: brief format marker present (`## Findings`), URL requirement marker present (`Source: <URL>`), old one-liner contract gone, and `get_researcher_subagent_spec()` returns the new prompt as `system_prompt`. This is a regression guard against future prompt edits silently reverting the contract.
  **Acceptance:** the test passes. Existing tests still pass.
  **Complexity:** small

- [ ] **Task 2.6.3 — Re-run e2e on demo query pair, verify sources populated**
  Wipe `langgraph.db`, run `scripts/e2e_test_run.py` twice — once with the v1.1 sandboxing/credentials/orchestration query, once with the v1.1 deep-dive follow-up. Inspect the topic notes on disk and confirm `sources` arrays contain real URLs (not `/scratch/...` paths or keyword strings) and body text mentions specific company / product / framework names. Token count per session within 20% of the v1.1 baseline. If any check fails, follow `v1.2-researcher-spec.md` §4 diagnosis ladder before changing the subagent prompt again.
  **Acceptance:** at least one URL per topic note's `sources`; at least one specific entity per body; token counts within 20% of v1.1.
  **Complexity:** small

- [ ] **Verify Phase 2.6:** topic notes from a fresh run have populated `sources` fields with real URLs; topic notes mention specific entities (proper nouns: companies, products, frameworks) in body text. Session 2's notes deepen session 1's topics specifically rather than projecting speculatively about the future. The CHANGELOG entry describes what actually shipped (concrete numbers from the real run, not the spec's expected ranges).

---

## Phase 3 — Guardrails, clarify gate, and edge cases

> **v1 ship scope:** only Task 3.1 (input guardrails) and Task 3.7 (`stopped_reason` propagation) are in scope for the v1 public ship. Tasks 3.2–3.6 are deferred to v1.2. This narrows the release surface to what's actually needed for the demo while keeping the broader Phase 3 intent visible for later work.

**Goal:** A v1-shippable agent with the full safety net in place: input sanity checks, human-in-the-loop clarification for vague queries, configurable iteration cap, wall-clock timeout, Tavily fail-soft, and `stopped_reason` propagation into reports.

- [ ] **Task 3.1 — `input_guardrails` node**
  Reject empty, whitespace-only, or absurdly short queries at the outer graph boundary with a clear error message — before any LLM call happens.
  **Acceptance:** empty / short queries are rejected deterministically with a useful error in Studio.
  **Complexity:** small

- [ ] **Task 3.2 — `clarify_gate` node with `interrupt()`**
  Small LLM call decides "is this query specific enough?". On "no", calls LangGraph `interrupt()` with follow-up questions. On resume, merges the user's answers into `refined_query` and appends to `clarifications` in state. On "yes", passes through with `refined_query = query`.
  **Acceptance:** a vague query triggers an interrupt in Studio; resuming with answers produces a `refined_query` that the deep agent uses.
  **Complexity:** medium
  🧠 skill: `langchain-skills:langgraph-human-in-the-loop`

- [ ] **Task 3.3 — Calibrate the clarify gate against a fixture set**
  Create `tests/fixtures/clarify_gate_queries.py` with 3-4 clear queries (should pass through) and 3-4 vague queries (should interrupt). Run the gate against each, iterate on the gate prompt until all 6-8 behave correctly. Commit the fixture file so future prompt edits can be re-validated against the same set.
  **Acceptance:** all fixture queries route correctly.
  **Complexity:** small

- [ ] **Task 3.4 — Promote `MAX_SUBAGENT_CALLS` to configurable**
  Move the hardcoded constant from 2.6 into an env-var-backed config (`MAX_SUBAGENT_CALLS` in `.env`, default `10`). No behavior change — just making it tunable without a code edit.
  **Acceptance:** changing the env var changes the cap; default behavior unchanged.
  **Complexity:** small

- [ ] **Task 3.5 — Wall-clock guardrail middleware**
  Second middleware hook checks `datetime.utcnow() - started_at > WALL_CLOCK_LIMIT_SECONDS` (env-var, default `900`). On overrun, forces synthesis and sets `stopped_reason = "wall_clock"`.
  **Acceptance:** a slow/looping query terminates at ~15 minutes with the wall_clock stop reason in the report header.
  **Complexity:** small
  🧠 skill: `langchain-skills:langchain-middleware`

- [ ] **Task 3.6 — Tavily retry-once-then-fail-soft**
  Wrap the `TavilySearch` tool so that on transient errors it retries once with exponential backoff, then returns `"search_failed: {reason}"` as the tool result string instead of raising. The subagent surfaces this in its one-liner; the planner decides whether to retry via a new todo or move on.
  **Acceptance:** a simulated Tavily failure (mock the underlying client) produces a soft-failure string that reaches the planner, and the run completes without crashing.
  **Complexity:** small

- [ ] **Task 3.7 — `stopped_reason` propagation to report header**
  When `stopped_reason` is `"iteration_cap"` or `"wall_clock"`, the `write_report` node prepends a visible warning block to the report markdown: *"⚠ This research run was terminated by a safety guardrail (reason). Results may be incomplete."*
  **Acceptance:** a forced-cap run produces a report whose first section is the warning block.
  **Complexity:** small

- [ ] **Verify Phase 3:** deliberately trigger each edge case — empty query → input guardrail rejection; vague query → clarify interrupt; pathological query → iteration cap with warning header; long query → wall-clock termination; mocked Tavily failure → soft failure in the report. Every one produces the right LangSmith trace annotation.

---

## Phase 4 — Polish, README, and the demo story

**Goal:** The repo reads cleanly to a fellow AI engineer seeing it for the first time (requirements §Success criteria 1). A shareable LangSmith trace and README tell the thesis end-to-end.

- [ ] **Task 4.1 — Minimal test suite**
  One test that `build_graph()` compiles. One smoke test that runs the clarify gate against the fixture set from 3.3. One router unit test carry-over from 2.4. One persistence round-trip test: write a dummy entry under `("deep-research-agent", "knowledge")` to the `SqliteStore`, re-open the store in a second step, assert the entry is still there (covers both reports *and* topic notes since they share the same backing store). Nothing more — the LangSmith trace is the integration test, per design.
  **Acceptance:** `pytest` runs green.
  **Complexity:** small

- [ ] **Task 4.2 — Pin `deepagents` version**
  Replace any `>=` ranges with an explicit `==X.Y.*` pin on `deepagents` in `pyproject.toml`, with a comment explaining why (design §Risks #6). Same treatment for `langgraph` if it's also been churning.
  **Acceptance:** `pyproject.toml` uses explicit pins with a comment justifying them.
  **Complexity:** small

- [ ] **Task 4.3 — Write the README**
  Sections, in order: **Thesis** (one paragraph: why open-source middleware beats black-box Deep Research), **Architecture** (ASCII graph diagram from `docs/design.md`, with the four outer nodes labeled), **Quickstart** (`.env` setup → `langgraph dev` → first query), **Sample trace** (shareable LangSmith trace link + screenshot from 4.4), **Two-model cost discussion** (why Sonnet+Haiku, what it costs, how a reader can swap models via one env-var change thanks to `ChatOpenRouter`), **V1.1 roadmap** (batched parallel sync subagents — pointer to `docs/requirements.md` post-v1 section), **Explicitly not in scope** (remote async subagents — a separate experiment, not a deferred item).
  **Acceptance:** a reader unfamiliar with the project can read the README top-to-bottom and understand both *what* it does and *why* it's interesting in under 5 minutes.
  **Complexity:** medium

- [ ] **Task 4.4 — Capture a showcase LangSmith trace**
  Pick one query whose trace best tells the story (plan → subagent → refine → subagent → synthesize → report). Take a screenshot and grab a shareable trace link. Embed both in the README.
  **Acceptance:** the README has a public trace link that loads and a screenshot that's legible at README width.
  **Complexity:** small

- [ ] **Task 4.5 — Cold-read sanity check**
  Open the repo in a fresh shell, pretend you've never seen it, and walk through the README → `graph.py` → `docs/`. Fix anything that made you stumble. This is the honest acceptance test for the #1 success criterion.
  **Acceptance:** you can't find anything confusing on a cold read.
  **Complexity:** small

- [ ] **Verify Phase 4:** you could tweet the repo URL right now without embarrassment.

---

## Risky tasks — tackle in this order

1. **Task 1.3** — Store persistence verification. 5 minutes, unblocks every persistence-related claim downstream.
2. **Task 2.1** — OpenRouter + Nemotron free-tier tool-calling verification. Prevents debugging flaky subagents under a confused planner loop.
3. **Task 2.4** — `CompositeBackend` routing. The architectural heart of the cost-effectiveness story; fail early if it's going to fail.
4. **Task 2.8** — Planner prompt tuning on first real runs. This is where the biggest quality risk (design §Risks #1) becomes measurable — expect it to take multiple iterations and treat that as normal, not as a problem.

---

## Session estimates

One session ≈ 30-60 focused minutes.

- **Phase 1:** ~1 session
- **Phase 2:** ~3-4 sessions (2.8 is inherently iterative)
- **Phase 3:** ~2 sessions
- **Phase 4:** ~1-2 sessions
- **Total to v1:** ~7-9 sessions

The biggest variance is in Phase 2.8 (planner tuning) and Phase 4.3 (README) — both benefit from a second pass with fresh eyes.
