# Scope guardrails (v1)

Out-of-scope per `docs/requirements.md`. Do not add without an explicit scope change.

- **No production deployment.** V1 runs on `langgraph dev` only.
- **No parallel subagents in v1.** Sequential execution; batched parallel is v1.1.
- **No Deep Agents v0.5 `AsyncSubAgent` (remote servers).** Out of scope for any version.
- **No web UI.** LangGraph Studio is the UI.
- **No second search provider.** Tavily only.
- **No topic guardrails.** The agent researches whatever the user asks.
- **No benchmark harness** vs ChatGPT / Gemini / Claude. README makes the argument in prose.
- **No refactoring the four-node outer graph** without updating `docs/design.md` first.
- **No bypassing clarify gate, iteration cap, or wall-clock timeout.** Tuning constants is fine.
- **No passing full subagent content back to main agent context.** Filesystem-first invariant.
- **Topic memory retrieval goes through `/knowledge/topics/_index.md` (v1.1).** Do not restore `ls /knowledge/topics/` as the primary retrieval path. The index is a single `read_file` away; `ls` scales poorly as the vault grows.
- **No grep tool, no FTS5, no semantic/episodic split in v1.1.** All three are legitimate v1.2+ work. Defer with an explicit scope change; do not sneak them into the v1.1 index change.
- **Notes are immutable. No overwrites. Ever.** The collision policy is allocate-a-disambiguator, not merge-and-replace. Do not reintroduce overwrite-in-place, even as a "small optimization" — it collapses the corpus into latest-wins and destroys the accumulation story.
- **The moat is the corpus, not the search loop.** When designing features, ask: does this improve *what gets accumulated* (granularity, cross-referencing, addressability) or does it improve *how we search within one session* (speed, cost, model quality)? The first is where this project differentiates. The second is commoditized by Perplexity / Gemini / ChatGPT Deep Research and is not where to invest.
- **Researcher subagent returns a structured brief** (Findings / Entities / Summary, each with source URLs). Do not revert to one-line summaries — the v1.1 e2e showed one-liners physically can't carry URLs or entity names, so the planner had to synthesize from impoverished input. Brief target 400–800 tokens, hard ceiling 1200.
- **Raw subagent content continues to live in `/scratch/subagent-raw.md`.** Do not change the filesystem-first invariant as part of subagent-contract work. The brief change only affects what flows back to the planner — the raw file still gets everything.
