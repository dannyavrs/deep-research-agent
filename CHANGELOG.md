# Changelog

Cross-session notes so the next Claude Code session can pick up where the last one left off. Append newest entries at the top. Each entry is one working session — what shipped, what changed vs. plan, what to pick up next.

---

## 2026-04-16 (session 3) — Phase 2 complete + v1 shipped

### Shipped

- **Tasks 2.1–2.7** — full research loop: models, Tavily search, researcher subagent, CompositeBackend filesystem, iteration cap middleware, write_report node.
- **Model pivot**: DeepSeek V3.2 + Nemotron → **Gemini 2.5 Flash for both**. 10x latency improvement (5+ min → 17s per run). Token usage dropped from 104K to 34K.
- **Cross-session knowledge persistence proven**: Session 1 researches LangGraph. Session 2 asks "Compare LangGraph vs CrewAI" → reads existing LangGraph notes → only researches CrewAI. The moat works.
- **8 bugs fixed** during implementation — see `docs/phase2-walkthrough.md` for the full list with root causes and fixes.
- 7 pytest tests pass. CLAUDE.md restructured for progressive disclosure.

### Key architecture decisions made mid-session

1. **Same model for both roles.** The researcher does substantial work (3-5 LLM calls per delegation), not just one-shot. Using a slow model for it defeats the purpose.
2. **Planner must NOT read raw files.** The original prompt told the planner to read `/scratch/` files, pulling all content back into context. Fixed to work from one-line summaries only.
3. **CompositeBackend strips route prefixes.** `write_report_node` must save with stripped keys (`/topics/x.md` not `/knowledge/topics/x.md`) because the backend strips `/knowledge/` before delegating to StoreBackend.
4. **SQLite needs autocommit.** `isolation_level=None` on the aiosqlite connection to avoid transaction conflicts between the deep agent and write_report nodes.

### Final numbers

| | Session 1 (cold) | Session 2 (warm) |
|---|---|---|
| Time | 17s | 33s |
| Tokens | 34K | 63K |
| Prior knowledge | none | reads langgraph.md |
| Subagent calls | 2 (both topics) | 1 (CrewAI only) |

---

## 2026-04-16 (earlier) — Model selection + Phase 2 prep

### Decisions

1. **Model swap: Claude Sonnet/Haiku → DeepSeek V3.2 / NVIDIA Nemotron 3 Super (free).** User chose aggressive cost optimization. Main agent (planner/orchestrator) uses `deepseek/deepseek-v3.2` — strong reasoning + tool-use. Subagents use `nvidia/nemotron-3-super-120b-a12b:free` — $0/token, 120B MoE (12B active), 1M context window. All docs (`design.md`, `tasks.md`, `CLAUDE.md`, `.env.example`) updated to reflect this.
2. **Fallback chain for subagent model**: if Nemotron free-tier is flaky or rate-limited → try paid tier (`nvidia/nemotron-3-super-120b-a12b`) → then promote DeepSeek V3.2 for both roles.
3. **Env vars `MAIN_AGENT_MODEL` and `SUBAGENT_MODEL` added to `.env.example`** — models are swappable via `.env` without code changes.

### Next session starts at Phase 2 Task 2.1

**Task 2.1 — ⚠️ RISKY — Configure `ChatOpenRouter` with two-model split + tool-calling smoke test.**
- Create `src/deep_research_agent/models.py` with `get_main_model()` → `ChatOpenRouter(model="deepseek/deepseek-v3.2")` and `get_subagent_model()` → `ChatOpenRouter(model="nvidia/nemotron-3-super-120b-a12b:free")`.
- Bind a trivial tool (`add(a, b)`) to the Nemotron model, verify a well-formed tool call.
- If Nemotron tool-calling is flaky, swap to paid tier or DeepSeek V3.2 for both.
- **Invoke skill `langchain-skills:langchain-fundamentals` before writing code.**
- See `docs/tasks.md` §Phase 2 Task 2.1 and `docs/design.md` §Risks #2.
- Do not start Task 2.2 (Tavily) until 2.1's smoke test passes.

---

## 2026-04-15 — Phase 1 (Foundation) complete

### Shipped

- **Task 1.1 — project scaffold.** `pyproject.toml`, `.env.example`, `.gitignore`, `README.md` stub, `src/deep_research_agent/{__init__,state,graph}.py`. `uv sync` green, package imports.
- **Task 1.2 — `langgraph.json`.** Graph entry: `./src/deep_research_agent/graph.py:build_graph`. `langgraph dev` starts and registers `deep_research_agent`.
- **Task 1.3 — persistent store.** `AsyncSqliteStore` wrapping `aiosqlite.connect("./langgraph.db")` passed to `compile(store=...)`. Put/restart/get round-trip verified end-to-end under namespace `("deep-research-agent", "knowledge")`.
- **Task 1.4 — echo graph + LangSmith.** `echo_node` returns `AIMessage(content=f"echo: {query}")`. Run via `/runs/wait` returns correct output; user visually confirmed the trace lands in the LangSmith UI under project `deep-research-agent`.

### Key decisions made mid-Phase (not in original plan)

1. **Sync `SqliteStore` → `AsyncSqliteStore` pivot.** First implementation used sync `SqliteStore` + `langgraph dev --allow-blocking`. That worked but leaked the blocking concern into the dev command. We then converted to `AsyncSqliteStore` + async `build_graph()`, which removes the need for `--allow-blocking` entirely. Schema is shared across both classes (they both inherit from `BaseSqliteStore`), so the existing `langgraph.db` was readable after the switch — no data migration needed.
2. **`build_graph()` is now async.** Confirmed safe via `langgraph_api/asyncio.py:30` — `_generate_graph` does `await` when the factory returns a coroutine. If a future task changes this, re-verify there before touching `build_graph()`'s signature.
3. **Docs scope change agreed during planning (already merged):** `/knowledge/topics/{slug}.md` was promoted from v1.1-optional to **v1-required** because it's the mechanism that makes session #2 strictly more informed than session #1 (reusable distilled facts, not just whole reports). `docs/design.md` §Data model + §Data flow step 6 + §Decisions-that-refine #6 all reflect this. `docs/tasks.md` Task 2.7 extended to write topic notes alongside reports.

### Gotchas that will bite again if ignored

1. **`SqliteStore` is in a separate PyPI package** — `langgraph-checkpoint-sqlite`, not `langgraph` core. Import path is `langgraph.store.sqlite` (sync) or `langgraph.store.sqlite.aio` (async).
2. **`aiosqlite.connect(...)` must be awaited.** It's not a plain function call. The connection is then bound to whichever event loop awaited it — subsequent reads/writes must happen on the same loop.
3. **`store.setup()` is mandatory.** Without it, first read deadlocks (langgraph#5150). Idempotent via `CREATE TABLE IF NOT EXISTS`.
4. **`langgraph dev` uses blockbuster to detect sync I/O on the event loop.** Any sync SQLite / requests / file-open call inside a coroutine will raise `BlockingError`. This is a developer tripwire, not a performance bug — the fix is either async wrappers (what we did) or the `--allow-blocking` escape hatch (avoid).
5. **Compile-time `store=` is honored locally.** `langgraph_api/graph.py:get_graph` uses `setdefault` on `CONFIG_KEY_STORE`, so a store passed to `.compile(store=...)` is not overridden by the dev server's default store. This only differs on LangGraph Platform deployments, which are out of scope for v1.

### File locations for quick reference

- Store wiring: `src/deep_research_agent/graph.py:_open_store()` — look here first if persistence misbehaves.
- One-off persistence verifier: `scripts/verify_store_persistence.py` — safe to delete; kept for re-verification if needed.
- Dev runtime decisions are in `CLAUDE.md` § "How to work on this project" and the Tech-stack "Dev runtime" line.

### Next session

Superseded by 2026-04-16 entry above — see that entry for the current Phase 2 Task 2.1 starting point with updated model IDs.
