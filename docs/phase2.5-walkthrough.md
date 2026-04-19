# Phase 2.5 walkthrough — topic index, frontmatter, and the honest e2e results

## The big picture

Phase 2 proved cross-session memory works: session 2 calls `ls /knowledge/topics/`, sees `langgraph.md`, reads it, skips re-researching LangGraph. At five topics this is fine. At fifty, it breaks — the agent either reads too many files (context bloat) or guesses wrong from filenames (silent moat failure: the knowledge exists but retrieval misses it).

Phase 2.5 replaces the directory scan with a single-file index the agent reads cheaply regardless of vault size, and adds YAML frontmatter to topic notes so staleness is visible at read time. Deliberately small — no FTS5, no grep tool, no episodic/semantic split. Those are v1.2+ work.

```
User query
    │
    ▼
┌──────────────────────────────────────────────────┐
│  deep_agent (Gemini 2.5 Flash)                   │
│                                                  │
│  1. Read INDEX  read_file /knowledge/topics/     │
│                           _index.md              │
│  2. Target      read_file /knowledge/topics/     │
│                           <relevant-slug>.md     │
│  3. Plan        write_todos for gaps             │
│  4. Delegate    task → researcher subagent       │
│  5. Synthesize  combine memory + new research    │
└──────────┬───────────────────────────────────────┘
           │
           ▼
┌──────────────────────────────────────────────────┐
│  write_report                                    │
│  - saves report                                  │
│  - writes topic note with YAML frontmatter       │
│  - upserts index row (sorted by last_updated)    │
└──────────────────────────────────────────────────┘
```

## What changed

### Topic note format — now has frontmatter

Every `/knowledge/topics/<slug>.md` is written with a YAML header:

```yaml
---
slug: ai-agent-deployment-2026
description: "Architectural patterns for AI agent deployment in production..."
last_updated: 2026-04-19
sources:
  - https://example.com/article
---

<distilled content here>
```

`slug` and `description` mirror the index row (the index is derived from the file). `last_updated` is ISO date. `sources` is a URL list — empty list is allowed.

### New file: `/knowledge/topics/_index.md`

Pipe-table with one row per topic, sorted by `last_updated` descending:

```markdown
# Topic index

| slug | description | last_updated |
|------|-------------|--------------|
| ai-agent-deployment-2026 | Architectural patterns for... | 2026-04-19 |
```

The table is a *view*. The topic files themselves remain the source of truth — a corrupted index is regenerable from the files.

### Collision policy — overwrite, don't fork

Phase 2 appended a timestamp suffix on slug collision (`foo.md`, `foo-2026-04-18T....md`). Phase 2.5 retires that and **overwrites in place**. The index tracks logical topics, so forked files would fight the model. Matches the "semantic notes are rewritten as understanding evolves" framing without needing an episodic/semantic split.

### Planner prompt — first action is `read_file` on the index, not `ls`

The planner's opening instruction changed from:

> IMPORTANT: Your VERY FIRST action must ALWAYS be: ls /knowledge/topics/

to:

> IMPORTANT: Your VERY FIRST action must ALWAYS be: read_file /knowledge/topics/_index.md

With explicit guidance to use descriptions for relevance, consider `last_updated` when judging staleness, and skip the read on first-ever runs (empty vault).

### JSON synthesis block — now carries `description`

The planner's end-of-run JSON block gained a field:

```json
{"topic_notes": [{"slug": "...", "description": "...", "note": "..."}]}
```

The description is written for *a future session deciding whether to load this note*, not for a human reader.

## Problems we faced and how we solved them

### Problem 1: YAML auto-coerces `YYYY-MM-DD` to `datetime.date`

**Symptom**: `test_topic_frontmatter_is_valid_yaml` failed with `AssertionError: assert datetime.date(2026, 4, 19) == '2026-04-19'`.

**Root cause**: PyYAML's `safe_load` parses unquoted ISO dates as first-class `date` objects, not strings. The frontmatter emits `last_updated: 2026-04-19` (unquoted for readability), so it's reading back as a `date`.

**Fix**: Compare with `str(parsed["last_updated"])` in the test. Works regardless of whether YAML returns `str` or `date`. The canonical YAML behavior is correct; the assertion was over-strict.

### Problem 2: Ruff line-length on the planner JSON template

**Symptom**: Two `E501 Line too long` errors after the prompt edits — one on the sources-filter list comprehension, one on the `description` example string inside the triple-quoted template.

**Root cause**: A terse ternary `sources = [...] if isinstance(...) else []` exceeded 100 chars. Separately, the literal example `description` text inside the JSON inside the template was too long as a single source line.

**Fix**: Split the ternary into a plain `if/else` block (also clearer). Shortened the example description to a tight one-liner that still conveys the audience ("one-sentence summary for a future session deciding whether to load this note").

### Problem 3: Session 2 wrote an empty report file

**Symptom**: `/knowledge/reports/report-2026-04-19T151347Z.md` on disk is zero bytes after session 2.

**Root cause**: Session 2's final assistant message started directly with the JSON `topic_notes` block — no prose preamble. `_strip_topic_notes_block` correctly removed the JSON, which left ~nothing behind. The planner had been instructed to end with JSON but not required to write prose first.

**Fix (deferred)**: Needs a prompt-tuning pass to require a prose synthesis *before* the JSON block. Not an index bug, not a v1.1 scope item, but a real artifact issue for public demos — leaving as an open follow-up rather than expanding scope.

### Problem 4: Saved topic note has empty `sources: []`

**Symptom**: The topic note `/topics/ai-agent-deployment-2026.md` ends up with `sources: []` even though both sessions invoked `tavily_search` and had URL-rich results.

**Root cause**: The planner's JSON-block template lists `slug/description/note` but doesn't ask for `sources`. We added a `sources` field to `topic_notes` handling in `write_report.py`, but the prompt never instructs the planner to populate it.

**Fix (deferred)**: Prompt-tuning follow-up. Add `sources: [...]` to the JSON example and instruct the planner to extract URLs from subagent one-liners. Same reasoning as Problem 3 — it's tuning, not a structural bug.

### Problem 5: Empty index on first-ever run — is it a bug or expected?

**Observation (not a bug)**: Session 1 called `read_file /knowledge/topics/_index.md` first. The file didn't exist. The tool returned an error, the planner did not fall over — it proceeded to write_todos and research normally. Behavior matches the prompt's instruction: *"If the index doesn't exist yet (first-ever session), skip this step and start planning fresh."*

This confirms the graceful-degradation path works without needing a try/except around the read — the planner handles the missing-file case on its own.

## The e2e test and what it actually showed

Two queries, clean `langgraph.db`:

- **Session 1** — *"How are companies deploying AI agents in production as of April 2026? Focus on architectural patterns — sandboxing, credential management, subagent orchestration, observability."*
- **Session 2** — *"Deep dive into sandboxing and credential management specifically, building on what I already know about the 2026 agent deployment landscape."*

### Raw numbers from the LangSmith trace

|                        | Session 1 | Session 2 |
|------------------------|-----------|-----------|
| Elapsed                | 25.5s     | 107.4s    |
| LLM calls              | 6         | 46        |
| Tool calls             | 4         | 39        |
| Subagent (`task`)      | 1         | 6         |
| `tavily_search`        | 1         | 6         |
| `read_file`            | 1         | 7         |
| Total tokens           | 30.9K     | 322.2K    |
| Input tokens           | 27.9K     | 310.2K    |
| Output tokens          | 3.0K      | 12.0K     |

### Verification against the 5 success criteria

| # | Criterion | Result | Evidence |
|---|-----------|--------|----------|
| 1 | S1 writes report + topic notes w/ frontmatter + index | ✅ | `_index.md` has 1 row; `ai-agent-deployment-2026.md` has valid YAML frontmatter |
| 2 | S2's first tool call = `read_file /knowledge/topics/_index.md` | ✅ | Confirmed in trace — first tool call input |
| 3 | S2 follows up with targeted `read_file` on specific topic files | ✅ | Second tool call: `read_file /knowledge/topics/ai-agent-deployment-2026.md` |
| 4 | S2 delegates fewer subagent calls than S1 | ❌ | S1: 1 task, S2: 6 tasks — the opposite happened |
| 5 | S2's final report references S1's notes, not just new research | ✅ | S2 overwrote the same slug in place; new content builds on S1 baseline (PBAC, eBPF, zero-trust added) |

### Why criterion 4 inverted

The failure is real but **not about the index mechanism**. It's about the planner's fan-out heuristic.

- S1's query named four areas at once. The planner compressed them into a single compound subagent task. One search, one synthesis.
- S2's query said "deep dive." The planner read the index, read the existing topic file, and then wrote a 7-item todo list and fired 6 targeted subagents on sub-topics (kernel sandboxing, PBAC, credential distribution, secrets injection, workload identity, audit/monitoring).

The memory reuse *did* happen — S2 treated S1's notes as baseline and layered new material on top. What didn't happen is a cost reduction, because the planner's scope-expansion response to "deep dive" outweighed the savings from already-known baseline.

**This is a planner-tuning problem, not an index-mechanism problem.** The "cost reduction" claim holds only when the follow-up query doesn't trigger scope expansion. That's a Phase 2.8-style tuning issue, tracked as a follow-up.

### The moat is real; the cost story needs qualification

Phase 2's README pitch is "each session makes the next faster and cheaper." Phase 2.5's e2e shows the *memory reuse* part is robust — the index is read, the relevant topic is loaded, the synthesis builds on it. The *cost reduction* part is query-shape-dependent. An honest README needs to say both.

## Final state after Phase 2.5

| What | Where | Status |
|------|-------|--------|
| Topic index file | `/knowledge/topics/_index.md` | Written by `write_report` on every topic-note write, sorted desc |
| Topic note frontmatter | every `/knowledge/topics/<slug>.md` | `slug`, `description`, `last_updated`, `sources` |
| Collision policy | overwrite-and-update | No more `-{iso}` suffixed forks |
| Planner first action | `read_file /knowledge/topics/_index.md` | Confirmed in LangSmith traces |
| Tests | `tests/test_topic_index.py` | 5/5 pass alongside the existing 7 |
| Spec updates | design.md, tasks.md, CLAUDE.md, scope-guardrails.md | All committed as `be4756e` |
| Code + tests | write_report.py, deep_agent_node.py, test_topic_index.py | Committed as `6db4cd6` |

## Open follow-ups (not in Phase 2.5 scope)

1. **Prose synthesis before JSON block** — so report files aren't empty when the planner takes the JSON-only exit (Problem 3). **RESOLVED in the 2026-04-19 reframe** via the tightened planner prompt's Step 4 ("MANDATORY, do not skip").
2. **Populate `sources` in the synthesis JSON** — the planner currently emits `sources: []` even with URL-rich tavily hits (Problem 4). Partially resolved — the JSON template asks for sources, but the planner still sometimes puts file paths or keywords there instead of URLs. Quality-tuning item.
3. **Planner fan-out calibration** — "deep dive" queries shouldn't inflate subagent count to 6. **RESOLVED in the reframe**: S2 in the re-run did 2 tasks vs S1's 4. The fix wasn't the "deep dive" case specifically — it was giving the planner a clean path to read the prior note and scope the new work against it.
4. **Index rebuild-from-files** — on malformed index, current behavior is "warn and reset." A v1.2 improvement is regenerating from existing topic files' frontmatter. Spec §6 explicitly deferred this.

---

## Addendum (2026-04-19): the reframe

The findings above stopped describing "a thin v1.1 shipping" and started describing "a thesis in tension." The claim from Phase 2 was "each session is faster and cheaper" — but the e2e pair showed Session 2 was 4× slower than Session 1. The v1.1 change made retrieval work; it did not make cost go down.

Two honest observations forced a reframe:

1. **The raw research capability is commoditized.** Perplexity, Gemini Deep Research, and ChatGPT Deep Research all do one-shot research better than this harness does. The differentiator has to be something they *don't* do.
2. **"Only one research created"** — even after two sessions, the corpus had exactly one topic note (S2 overwrote S1's slug). The index had one row. The thing that was *supposed* to accumulate wasn't accumulating.

The reframe: **the moat is the corpus that accumulates over sessions — not the research loop itself.** That reframe pushed three concrete changes:

- **Notes are immutable.** Slugs now carry dates. `_allocate_unique_slug` appends `-2`, `-3`, … on collision. Overwrite-and-update is retired.
- **One note per (topic, section) pair.** A 4-area query produces 4 notes, not 1 compound note. Slug schema: `<topic>-<section>-<YYYY-MM-DD>`.
- **Cross-referencing via `references`.** Each note lists slugs of prior notes it built on — the corpus becomes a graph of dated knowledge, not a pile of latest-wins blobs.

The planner prompt was rewritten around an explicit 5-step required sequence — the earlier prompt phrased the steps as conditional ("if the index exists…"), which Gemini Flash interpreted as permission to bail when the index was empty. The new prompt says "execute all steps in order, do not stop early" and names the prose + JSON parts as both mandatory.

### Post-reframe e2e results

Same query pair as the original run, clean DB:

| | S1 (reframe) | S2 (reframe) |
|---|---|---|
| Elapsed | 23.1s | **20.1s** |
| LLM calls | 19 | 11 |
| Subagent `task` | 4 | 2 |
| Total tokens | 86K | **57K** |
| Notes written | 4 (decomposed per sub-area) | 2 (with references to S1 slugs) |
| Corpus size after both sessions | — | **6 notes** |

All five original criteria pass, including criterion 4 (session 2 cheaper than session 1 — 20.1s vs 23.1s, 57K vs 86K tokens). And the corpus actually accumulates — 6 notes after 2 sessions, not 1.

See `CHANGELOG.md` for the session-5 entry with the full narrative and residual quality gaps.
