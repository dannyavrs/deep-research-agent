# Post-v1 ideas (deferred work)

A holding area for legitimate-but-out-of-scope ideas surfaced during v1 work. Each item names *why* it was deferred so a future maintainer can judge whether the conditions still hold.

Anything here that gets promoted to scope must first land as a spec or task entry; do not implement directly from this list.

---

## Subagent contract / orchestration

- **Fix the researcher prompt's "your only tool is tavily_search" mismatch.** The system-prompts audit (`docs/system-prompts.md`) shows `SubAgentMiddleware` injects nine tools at runtime (read_file, write_file, edit_file, ls, write_todos, task, etc.) but the researcher prompt currently claims tavily is the only tool. Low-priority consistency fix; deferred from v1.2 because it's adjacent to the brief contract change but not required by it. Pick this up the next time the researcher prompt is touched for any reason.

- **Explicitly define or restrict the general-purpose subagent.** Deep Agents auto-creates a `general-purpose` subagent with no Tavily tool. If the planner ever delegates to it, the result is a silent quality failure (no search happened but the planner doesn't know that). Either remove it via subagent config or give it Tavily and a real prompt. Deferred because the planner has never selected it in any traced run, but the failure mode is real.

## Memory as constraint, not just resource

- **Memory-as-constraint middleware: reduce subagent budget proportionally to prior knowledge coverage.** Today the planner can read the index, decide it has covered material, and *still* spend a full 10-call budget. A coverage check between the index read and the planner loop could shrink `MAX_SUBAGENT_CALLS` for that run. This is the v1.1 "Criterion 4" style work that the reframe identified as the real cost story for the moat to be intellectually honest. Deferred because it's a new middleware, not a prompt edit, and warrants its own design pass.

## Retrieval unit, granularity, and search

- **Sections within topic notes + a `read_section` tool.** Today the planner reads a whole topic note even when it only needs one paragraph. At vault scale this becomes the dominant retrieval cost. A section-level addressing scheme (frontmatter or inline markers) plus a tool that returns just the addressed section would let the planner be precise. Deferred until vault size justifies it — at <20 notes the full-note read cost is fine.

- **FTS5 over topic bodies.** Description-matching from the index works at small scale because the planner can hold all descriptions in context, but at ~20–30+ topics the descriptions blur and the planner picks based on weak surface matches. SQLite FTS5 over the topic body text (with the index continuing to do first-pass routing) would restore precision without giving up the index. Deferred because it requires a real schema decision (which body fields to index, how to handle updates given immutability) that is out of scope for v1.2.

---

## Promotion criteria

An item should be promoted to in-scope work when at least one of:

1. A real e2e run has surfaced the failure mode this item addresses (with concrete numbers, not just "this might happen at scale").
2. The conditions that made it out-of-scope at the time have changed (e.g. vault size has actually crossed the threshold mentioned).
3. The item is now blocking the next public-ship demo.

Otherwise it stays here.
