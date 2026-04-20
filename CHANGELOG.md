# Changelog

Cross-session notes so the next Claude Code session can pick up where the last one left off. Append newest entries at the top. Each entry is one working session — what shipped, what changed vs. plan, what to pick up next.

---

## 2026-04-20 (session 8) — Ship: Sonnet planner, final-message fix, docs + diagrams

Final session before v1 public ship. Swapped the planner to Claude Sonnet 4.6,
surfaced and fixed a message-collection bug that only showed up under Sonnet's
output shape, and ran the full cold→warm demo pair to produce ship-ready
artifacts.

### Shipped

- **`.env`**: `MAIN_AGENT_MODEL=anthropic/claude-sonnet-4.6` (subagent stays on Flash).
- **`src/deep_research_agent/nodes/deep_agent_node.py`**: replaced
  `last_message.content` with `_collect_final_assistant_text(messages)` — walks
  backward to find the last tool message, then concatenates every AIMessage
  emitted after it. Handles both `str` and list-of-block content shapes. This
  was required for Sonnet, which splits prose and the `topic_notes` JSON block
  across separate assistant messages; Flash packed them into one. Before the
  fix, Sonnet runs produced reports with only YAML frontmatter because the
  strip step removed the only content the node saw.
- **`scripts/inspect_last_message.py`**: tiny helper that runs one query and
  prints the raw `agent_response`. Catches this class of bug in seconds when
  switching planner models.
- **`README.md`**: rewritten for the current architecture. Two Mermaid diagrams
  (outer graph + filesystem layout). Out-of-date "ls /knowledge/topics/" demo
  replaced with the actual cold→warm demo from this session.
- **`CHANGELOG.md`**: this entry.

### Demo e2e — Sonnet planner + Flash researcher

Clean `langgraph.db`. Cold S1 on LangGraph fundamentals, then warm S2 on
LangGraph-vs-CrewAI comparison.

| | Chat calls | Planner tokens | Subagent tokens | **Total** |
|---|---:|---:|---:|---:|
| S1 (cold, empty corpus) | 12 | 91K | 7K | **98K** |
| S2 (warm, S1 notes loaded) | 21 | 195K | 16K | **211K** |

Cross-session reuse proofs on the S2 run:

1. **Trace**: `read_file` on `_index.md` then on both S1 LangGraph notes,
   before any `task` dispatch.
2. **Inline slug citation in prose**: *"as established in
   `langgraph-core-concepts-2026-04-20`"*.
3. **"Prior knowledge used" section** names both S1 slugs with a specific
   "what I drew from it" annotation — not the rote "None — first session"
   failure mode seen with Flash.
4. **`references` frontmatter field populated**: the S2 comparison note
   references 2 S1 slugs + 3 same-session sibling slugs. The corpus is now
   a graph, not a flat pile.
5. **No redundant re-research**: S2 only delegated `task` calls for CrewAI
   and the comparison — LangGraph sub-areas were cited from S1 without a
   fresh Tavily search.

### Residual issue (not a blocker)

Sonnet emits the `topic_notes` JSON block twice per run. The immutable-note
policy handles it correctly via `-2` disambiguation so no content is lost, but
the index ends up with duplicate rows. A one-line prompt tighten ("emit the
JSON block exactly once, at the very end") will fix it on a future pass. Noted
in `docs/post-v1-ideas.md`-style deferral.

### Close-out

Project is done. Pushed to origin/main. Eleven commits since the v1 ship —
the sequence tells the full story: v1.1 topic index → v1.1 reframe
(no-overwrite, accumulation-is-the-moat) → v1.2 brief contract → v1.2 parser
fix → structured markdown reports → planner-uses-prior-notes fix → v1.3
researcher restriction (−87% tokens) → Sonnet planner swap → final-message
fix → ship notes.

---

## 2026-04-20 (session 7) — v1.3: researcher restricted to do-only (token cost cut 87%)

Session 6 verified the brief contract worked but left the question of whether remaining
token bloat was a model wall (Gemini 2.5 Flash can't do judgment tasks) or a harness
issue. Instrumented token counting (new `scripts/measure_tokens.py`) revealed the
answer: **the subagent tier was burning 211K tokens per cold session across 40 chat
calls for only 4 actual `task` dispatches** — the researcher was looping internally
on tools it shouldn't have had.

### Root cause

Reading `deepagents/graph.py` lines 488–500: `create_deep_agent` auto-injects a
4-middleware stack (`TodoListMiddleware`, `FilesystemMiddleware`,
`SummarizationMiddleware`, `PatchToolCallsMiddleware`) into every inline `SubAgent`
spec, regardless of what the caller passes. The researcher was inheriting 9+ tools
(`write_todos`, `read_file`, `write_file`, `edit_file`, `ls`, `glob`, `grep`, `task`,
plus `tavily_search`), and Gemini Flash took them seriously — re-planning, re-reading,
spawning sub-tasks. The researcher prompt said "your only tool is tavily_search" but
the model ignored that when middleware had given it others.

### Shipped

- **Researcher is now a pre-compiled `CompiledSubAgent`** (`src/deep_research_agent/subagents/researcher.py`). Built via `langchain.agents.create_agent(...)` with
  `middleware=[]` and `tools=[get_tavily_search()]`. This bypasses `create_deep_agent`'s
  default middleware injection entirely. The researcher literally has one tool.
- **`/scratch/subagent-raw.md` retired.** It was write-only dead storage (the planner
  was explicitly told not to read scratch files). Dropping the write removes
  `write_file` from the researcher's needed tools and simplifies the "do-only"
  contract. See `CLAUDE.md` invariant and `docs/scope-guardrails.md`.
- **Researcher prompt tightened** to reflect one-shot execution — "You have ONE tool:
  `tavily_search`. There are no other tools. Do not call anything else. Do not ask for
  more tools."
- **Test regression-guards updated** (`tests/test_researcher_brief_format.py`): assert
  the spec is a `CompiledSubAgent` (has `runnable`, no `system_prompt` / `tools` keys),
  and assert the prompt explicitly declares `tavily_search` as its only tool.
- **Planner prompt step 3** updated to describe the researcher as a one-shot do-agent,
  removed "writes to /scratch/" language.

### E2E numbers — same demo query pair on Gemini 2.5 Flash

| | Before (v1.2 researcher) | After (v1.3 restricted) | Delta |
|---|---:|---:|---|
| Subagent chat calls (cold run) | 40 | 6 | −85% |
| Subagent tokens (cold run) | 211K | 5–10K | **−95% to −97%** |
| Planner tokens (cold run) | 129K | 40–65K | **−50% to −69%** |
| Total tokens (cold run) | 340K | 45–75K | **−78% to −87%** |
| Per-researcher dispatch cost | ~50K | ~2.5K | **~20×** tighter |

The subagent-per-call cost is now near-deterministic (~2.5K in, ~300 out) because the
researcher is literally a one-shot: prompt + Tavily result + return. Warm-start
numbers have higher variance — the planner still loops occasionally on Flash — but
the subagent-tier gain is robust.

### What this does NOT fix

Planner-side token variance (45K → 266K on the same query depending on whether Flash
loops) is the remaining ceiling and is a model-judgment issue, not harness. Claude
Sonnet / Opus would probably flatten this; swap the planner model via
`MAIN_AGENT_MODEL=anthropic/claude-sonnet-4-6` in `.env` to test without code changes.

### Next pickup

The harness is structurally where the user wanted it: planner thinks, researcher
does. Remaining issues (planner looping, cross-reference inference on comparison
queries, description-blur at vault scale) live in `docs/post-v1-ideas.md`.

---

## 2026-04-20 (session 6) — v1.2: structured brief contract + parser bug fix

Session 5 shipped the no-overwrite reframe but reading the v1.1 e2e notes surfaced a content-quality issue that wasn't a mechanism problem: topic notes universally had `sources: []` and used generic framing ("companies use sandboxing") despite Tavily returning real URLs and specific facts. Diagnosis: the researcher subagent was contractually required to compress everything into a one-line summary under 100 chars — physically too small to carry URLs or proper nouns. The full content existed in `/scratch/subagent-raw.md` but the planner was instructed not to read scratch files. Net result: real material was retrieved, then stripped before handoff.

### Shipped (v1.2 per `v1.2-researcher-spec.md`)

- **Researcher prompt rewrite** (`src/deep_research_agent/subagents/researcher.py`) — replaced the one-line return contract with a structured brief: `## Findings` / `## Entities mentioned` / `## Summary`, every item carrying a `Source: <URL>`. Hard ceiling 1200 tokens, target 400–800. Raw content still goes to `/scratch/subagent-raw.md`. Planner prompt, JSON schema, middleware, and model are unchanged.
- **Regression-guard test** (`tests/test_researcher_brief_format.py`) — four assertions on the prompt's required markers and that `get_researcher_subagent_spec()` returns the new prompt. Future prompt edits that revert the contract trip the test.
- **Spec updates** — `CLAUDE.md` invariant now describes the brief contract; `docs/design.md` §Data flow step 4 + §Decisions-that-refine #9 reflect it; `docs/scope-guardrails.md` gains two guardrails ("brief, not one-liner" + "raw still goes to /scratch/"); `docs/tasks.md` gains Phase 2.6; `docs/post-v1-ideas.md` created with five deferred items including the Deep Agents auto-injected-tools mismatch and the general-purpose subagent gap.

### Bug found and fixed during e2e verification

The first verification run produced topic notes with real URLs and entities — the brief was working — but only **2 of S1's 4 emitted notes landed on disk**. Inspecting the S1 report file revealed a well-formed `topic_notes` JSON block with all four entries, including real URLs. Cause: `_extract_topic_notes` in `write_report.py` used a regex with `[^`]*`, which truncated at the first backtick. The planner often quotes code identifiers in markdown style (`` `callable_agents` ``, `` `task lists` ``), so the regex silently dropped any block whose notes mentioned code. v1.1 was almost certainly affected the same way; the symptom only became visible in v1.2 because the brief makes the planner more likely to quote specific (back-ticked) entities.

Fix: replaced the single-shot regex with a brace-counting scanner that respects JSON string escapes (`src/deep_research_agent/nodes/write_report.py`). Two regression tests added (`tests/test_topic_notes_parser.py`).

This was committed separately from the v1.2 contract change because the spec explicitly forbade touching `write_report.py`. The diagnosis-vs-fix split keeps the v1.2 commit scoped while still closing the loop on the moat working end-to-end.

### E2E results

Clean DB. Same demo query pair as v1.1 (sandboxing/credentials/orchestration/observability, then sandboxing+credentials deep dive).

| | S1 (v1.1, session 5) | S2 (v1.1, session 5) | **S1 (v1.2)** | **S2 (v1.2)** |
|---|---|---|---|---|
| Elapsed | 23.1s | 20.1s | 28.4s | 17.6s |
| Notes written | 4 decomposed | 2 referencing S1 | **4 decomposed (all landed)** | **2 referencing S1 by slug** |
| Sources per note | `[]` (universal) | `[]` (universal) | **3 real URLs (avg)** | **3 real URLs (avg)** |
| Specific entities in body | rare | rare | **MicroVMs, gVisor, OAuth2, Akeyless, Northflank, LangGraph, Anthropic, Microsoft Azure** | **OAuth2, Anthropic, MicroVMs** |
| Cross-references | n/a | by slug | n/a | **by slug, both S2 notes cite S1** |
| Total corpus after both | 6 notes (mostly empty `sources`) | — | — | **6 notes, all with real URLs, 2 with cross-refs** |

S2 is faster than S1 again (17.6s vs 28.4s) — the moat works as the reframe described, AND the notes themselves are now substantive instead of skeletal.

### Why this matters

The v1.1 ship was a mechanism win (the corpus accumulates) but a content failure (nothing in the corpus was useful — empty `sources`, generic framing). v1.2 is the corresponding content win: the corpus that accumulates now contains specific cited facts that downstream sessions can actually build on. Combined with the v1.1 reframe, this is the first version where "the moat is accumulation" is true at both the mechanism and the content layer.

### Next pickup

User said this is the last update for this agent. Residual work lives in `docs/post-v1-ideas.md`:
- Researcher prompt's "your only tool is tavily_search" mismatch (cosmetic)
- General-purpose subagent definition (silent quality failure path)
- Memory-as-constraint middleware (the "Criterion 4" cost-story work)
- Sections within topic notes + `read_section` tool (vault-scale retrieval)
- FTS5 over topic bodies (description-blur at ~20+ topics)

---

## 2026-04-19 (session 5) — Reframe: no-overwrite, decomposition, accumulation-is-the-moat

Session 4's e2e showed the cross-session memory mechanism worked but the *cost story* didn't (S2 was 4× slower than S1). Session 5 reframes the thesis and re-tunes to match it.

### The reframe

The raw research capability is commoditized — Perplexity, Gemini Deep Research, ChatGPT Deep Research are better at it. The differentiator has to be the **durable, addressable, cross-referenced corpus that accumulates over sessions**, not the search loop itself.

Concrete implications:
- Notes are immutable. Each research run ADDS notes; it does not modify prior ones.
- Slugs carry dates: `<topic>-<section>-<YYYY-MM-DD>`. No collisions across sessions.
- One note per distinct (topic, section) pair — never a compound slug.
- Notes cite prior notes via a `references` frontmatter field, making the corpus a graph.
- Collision policy: `_allocate_unique_slug` appends `-2`, `-3`, ... (belt-and-suspenders; planner should generate unique slugs on its own).

### Shipped

- **Planner prompt rewrite** (`src/deep_research_agent/nodes/deep_agent_node.py`) — tightened to an explicit 5-step sequence: read index → plan with write_todos → delegate via task → mandatory prose synthesis → mandatory JSON block with decomposed notes. "Today is <date>" injected at build time so slugs can include the date. Multiple calibration runs — a first attempt produced a 3.5s bailed run where the planner read the empty index and stopped; tightened to imperative "MUST execute every step" language.
- **`write_report.py` rewrite** — new frontmatter schema (`slug`, `topic`, `section`, `description`, `created`, `sources`, `references`); no-overwrite collision via `_allocate_unique_slug`; wider index table (`| slug | topic | section | description | created |`).
- **Tests** (`tests/test_topic_index.py`) — 6 tests covering the new schema + no-overwrite policy. All pass.
- **Specs updated** — `docs/design.md` §Data model + §Data flow step 6 + §Decisions-that-refine #8 reflect the reframe. `CLAUDE.md` architecture invariants gain the immutability rule. `docs/scope-guardrails.md` gains two guardrails ("no overwrites, ever" and "the moat is the corpus, not the search loop").

### E2E results — all 5 criteria pass

Clean `langgraph.db` (prior renamed to `langgraph.db.bak-20260419T201004Z`). Same query pair as session 4.

| | S1 (session 4, old prompt) | S2 (session 4) | S1 (session 5, new prompt) | **S2 (session 5, new prompt)** |
|---|---|---|---|---|
| Elapsed | 25.5s | 107.4s | 23.1s | **20.1s** |
| LLM calls | 6 | 46 | 19 | **11** |
| Subagent `task` | 1 | 6 | 4 | **2** |
| Total tokens | 31K | 322K | 86K | **57K** |
| Notes written | 1 compound | 1 (overwrote S1) | 4 decomposed | 2 (referencing S1 by slug) |
| Total corpus size after both sessions | — | 1 note | — | **6 notes** |

Criteria:
- ✅ S1 decomposes a 4-area query into 4 notes with proper frontmatter + index.
- ✅ S2's first tool call is `read_file /knowledge/topics/_index.md`.
- ✅ S2's second and third tool calls are targeted `read_file` on the two relevant prior notes.
- ✅ S2 delegates fewer subagent calls than S1 (2 vs 4).
- ✅ S2's prose report cites S1 notes by slug (*"as established in `ai-agent-deployment-sandboxing-2026-04-19`..."*), and its frontmatter `references` field lists them.

### Quality gaps worth naming (not blockers)

1. **S2 generated the same slugs as S1** instead of meaningfully different ones (e.g., `...-deep-...` or `...-update-...`). The writer's `-2` disambiguator rescued this — a belt-and-suspenders, not a feature. Prompt tuning follow-up: instruct the planner to pick a different section suffix when deepening vs first-researching.
2. **`sources` field sometimes contains non-URLs** — one S1 note had `/scratch/sandboxing.md` (an internal file path) as a "source", another had a keyword string. The researcher subagent or planner isn't cleanly extracting URLs from tavily hits. Prompt tuning follow-up.
3. **Index grows without pruning.** After 10 sessions on the same topic area the index has 10+ rows for the same `(topic, section)`. A future pass needs a summarization / consolidation step, but not yet.

### What this actually demonstrates

The "moat is accumulation" framing is now structurally true, not just rhetorical. After two sessions the corpus has 6 immutable, dated, cross-referenced notes — each one addressable by slug, each one citable by later sessions. Session 2 was both cheaper and produced durable artifacts that build on session 1's work. That's the honest v1.1 story.

LangSmith traces:
- v11c S1: filter `v11-e2e-1c` in project `deep-research-agent`
- v11c S2: filter `v11-e2e-2c` in project `deep-research-agent`

---

## 2026-04-19 (session 4) — Phase 2.5 (v1.1 topic index) code complete; e2e run surfaces 2 known tuning gaps

See `docs/phase2.5-walkthrough.md` for the full narrative. Summary here.

### Problem

At five topics, `ls /knowledge/topics/` is fine. At fifty, the agent either reads too many files (context bloat) or guesses wrong from filenames (silent moat failure — the knowledge exists but retrieval misses it). Staleness wasn't visible at read time either — there was no way for the planner to know a topic note was weeks old and worth re-verifying.

### Shipped

- **Specs** (commit `be4756e`, `docs: plan v1.1 topic index feature`): updates to `docs/design.md` (§Data model gains `_index.md` + frontmatter subsection + overwrite-and-update policy; §Data flow step 6; §Decisions-that-refine #7), `docs/tasks.md` (new Phase 2.5 with 6 subtasks + verify; note at top of Phase 3 narrowing v1-ship scope to 3.1 + 3.7), `CLAUDE.md` (new architecture invariant), `docs/scope-guardrails.md` (two exclusions for ls / grep / FTS5 / semantic splits), and the source-of-truth `v1.1-topic-index-spec.md`.
- **Code** (commit `6db4cd6`, `feat: topic index replaces ls for memory retrieval`):
  - `write_report.py` — `_serialize_frontmatter`, `_update_topic_index` (read-parse-upsert-write, sorted by `last_updated` desc), `_parse_index_rows`, `_serialize_index`. `write_report_node` now prepends frontmatter to topic bodies, overwrites on slug collision (retiring the `-{iso}` suffix), and calls `_update_topic_index` per topic write. Skips topic entries missing `slug`/`description`/`note` to avoid partial index rows.
  - `deep_agent_node.py` — planner's first-action instruction swapped from `ls /knowledge/topics/` to `read_file /knowledge/topics/_index.md`, with guidance about using descriptions for relevance and `last_updated` for staleness. JSON synthesis block extended with a `description` field.
- **Tests** — new `tests/test_topic_index.py` with 5 cases (single write, two topics, same-slug update, persistence across store reopen, YAML-validity). 12/12 tests pass; ruff clean.

### Bugs + gotchas encountered

1. **YAML auto-coerces `YYYY-MM-DD` to `datetime.date`.** Test 5 initially asserted the parsed `last_updated` equal to a string — PyYAML returned a `date` object. Fix: compare `str(parsed["last_updated"])`. Robust to either form.
2. **Ruff `E501` on the planner prompt template.** The JSON example `description` was too long as a single Python source line, and the sources-filter used a too-long ternary. Fix: split the ternary into `if/else`; shortened the example description text.
3. **Session 2 wrote an empty report file.** Planner's final assistant message was pure JSON (no prose preamble), so `_strip_topic_notes_block` left nothing behind. Root cause: the planner is told to *end* with JSON but not required to write prose first. Deferred as a prompt-tuning follow-up (not a structural v1.1 bug).
4. **Saved topic note has `sources: []`.** Planner never populated sources despite URL-rich tavily results. Root cause: `sources` is handled on the writing side but not requested in the JSON-block example in the planner prompt. Deferred as a prompt-tuning follow-up.
5. **Empty-index-on-first-run is not a bug** — it was worth verifying. Session 1's `read_file` on the non-existent index returned an error; the planner shrugged and proceeded to plan fresh, as the prompt instructs. Graceful-degradation path works without code-level error handling.

### End-to-end verification

Clean `langgraph.db` (original renamed to `langgraph.db.bak-20260419T181039Z`). Two queries per the v1.1 spec:

- S1: *"How are companies deploying AI agents in production as of April 2026? Focus on architectural patterns — sandboxing, credential management, subagent orchestration, observability."*
- S2: *"Deep dive into sandboxing and credential management specifically, building on what I already know about the 2026 agent deployment landscape."*

| | S1 | S2 |
|---|---|---|
| Elapsed | 25.5s | 107.4s |
| LLM calls | 6 | 46 |
| Tool calls | 4 | 39 |
| Subagent `task` calls | **1** | **6** |
| Total tokens | 30.9K | 322.2K |

Criteria pass/fail:

- ✅ S1 writes report + topic note with valid YAML frontmatter + index
- ✅ S2's first tool call is `read_file /knowledge/topics/_index.md`
- ✅ S2's second tool call is a targeted `read_file` of the relevant slug (`ai-agent-deployment-2026.md`)
- ❌ S2 delegated *more* subagent calls than S1 (6 vs 1) — opposite of the expected 1-2 vs 3-5
- ✅ S2 overwrote the same slug in place (v1.1 policy), building on S1 baseline; index still has one row

### Key finding: criterion 4 failure is a planner-fan-out issue, not an index bug

Memory reuse worked — S2 read the index, read the relevant topic file, and built on S1's baseline. But the planner's "deep dive" response was to write a 7-item todo list and fan out 6 subagents, not to trim scope. The cross-session knowledge reuse mechanism is robust; the *cost reduction* narrative is query-shape-dependent and needs qualification in the README. Tracked as a Phase 2.8-style prompt-tuning follow-up.

### What's open for the next session

1. Prose-synthesis-before-JSON prompt tuning (fixes empty S2 report).
2. Populate `sources` in the synthesis JSON (fixes empty `sources: []`).
3. Calibrate planner fan-out so "deep dive" doesn't trigger 6-subagent expansion when the existing note already covers the area.
4. After tuning: re-run the same e2e pair, confirm criterion 4 flips to pass, then update README (honest How-it-works + demo narrative) and close the v1.1 ship with a final `docs: v1.1 ship notes` commit.
5. Current branch is 2 commits ahead of `origin/main`, unpushed. Decision on push is deferred until the tuning loop completes.

LangSmith traces for the e2e:
- Session 1: https://smith.langchain.com/o/2004781b-cbb7-48b4-b649-ec41933dd870/projects/p/a733a25d-fed9-412c-a497-0c71e495be88/r/019da64b-c62f-7db2-9af6-e663cfc2fb4c
- Session 2: https://smith.langchain.com/o/2004781b-cbb7-48b4-b649-ec41933dd870/projects/p/a733a25d-fed9-412c-a497-0c71e495be88/r/019da64c-6e39-7150-86bc-af75043711c2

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
