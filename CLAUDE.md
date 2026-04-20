# deep-research-agent

Open-source deep research agent: LangGraph + Deep Agents, `langgraph dev` + LangSmith tracing. Read `CHANGELOG.md` first for cross-session continuity.

## Quick reference

- **Stack:** Python 3.11+, `langgraph` + `deepagents`, `langchain-openrouter` (`ChatOpenRouter`), `langchain-tavily`, LangSmith
- **Models:** main agent `deepseek/deepseek-v3.2`, subagents `nvidia/nemotron-3-super-120b-a12b` (swappable via `.env`)
- **Dev runtime:** `langgraph dev` with explicit `AsyncSqliteStore` → `./langgraph.db`. See `graph.py:_open_store()`.
- **Commands:** `uv sync` | `langgraph dev` | `pytest`
- **Env vars:** see `.env.example`
- **Specs:** `docs/requirements.md`, `docs/design.md`, `docs/tasks.md`

## Architecture invariants

- **Four-node outer graph:** `input_guardrails -> clarify_gate -> deep_agent -> write_report`. Don't add a fifth without updating `docs/design.md`.
- **Filesystem-first:** subagents write full raw content to `/scratch/subagent-raw.md`. Researcher subagents return a structured brief (Findings / Entities / Summary with source URLs) — not a one-liner, not the raw file. The planner synthesizes from the brief, never from scratch files. Non-negotiable.
- **`/scratch/*` -> ephemeral (StateBackend), `/knowledge/*` -> persistent (StoreBackend/SqliteStore).** No third category.
- **Topic memory is retrieved via `/knowledge/topics/_index.md`, never via `ls`.** The index is the authoritative table of contents; topic files are the content. Planner's first action is `read_file` on the index, then `read_file` on the specific slug(s) it needs.
- **Notes are immutable; the corpus accumulates.** Slugs encode `<topic>-<section>-<YYYY-MM-DD>`. `write_report` never overwrites — on collision it allocates a `-2` disambiguator. Each session ADDS notes that can cite prior notes via the `references` frontmatter field. The moat is accumulation across sessions, not per-run research quality (Perplexity/Gemini are better at the raw research part).
- **Guardrails are structural, not promptual.** Clarify gate, iteration cap, wall-clock timeout enforced in code.

## Code style

Absolute imports from `deep_research_agent.*`. Type hints on public functions. Pydantic for state. Fail loud for programmer errors, soft for transient external. Minimal comments. `ruff` for lint/format.

## Before writing code

Invoke the matching `langchain-skills` plugin skill — see `docs/skill-mapping.md` for the table. Scope guardrails and out-of-scope items are in `docs/scope-guardrails.md`.
