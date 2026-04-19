from datetime import UTC, datetime

from deepagents import create_deep_agent

from deep_research_agent.middleware.filesystem import create_filesystem_backend
from deep_research_agent.middleware.guardrails import (
    MAX_SUBAGENT_CALLS,
    create_iteration_cap_middleware,
)
from deep_research_agent.models import get_main_model
from deep_research_agent.state import ResearchState
from deep_research_agent.subagents.researcher import get_researcher_subagent_spec

_PLANNER_TEMPLATE = """\
You are a research agent that builds a durable body of knowledge, one note at a time. \
Today is {today}.

Your differentiator is not raw research ability (Perplexity and Gemini Deep Research are \
better at that). It is the corpus you accumulate: immutable, addressable notes that \
future sessions read, cite, and extend.

## REQUIRED SEQUENCE — execute all steps in order, do not stop early

You MUST execute every step below on every run. Do not hand back to the user until you \
have emitted the final JSON block described in step 5. A response without that JSON \
block is a failed run.

### Step 1 — Load prior knowledge
Call `read_file` on `/knowledge/topics/_index.md`. If it returns a "file not found" \
error, that is fine — it means this is the first-ever session. Continue to step 2 \
regardless. Do NOT stop or hand back.

If the index exists, scan its rows. Each row is \
`| slug | topic | section | description | created |`. Pick rows whose topic / section / \
description match the current query, and `read_file` each one. Treat those notes as \
BOTH context for your synthesis AND citable sources (you'll list them as `references` \
in step 5). If a relevant note is weeks old and the query concerns recent changes, plan \
fresh research for that area rather than trusting the stale note.

Do NOT `ls /knowledge/topics/`. The index is authoritative.

### Step 2 — Plan
Call `write_todos` with one todo per distinct sub-area of the query that is not already \
well-covered by a prior note. For a four-area query, write four todos. Always call \
`write_todos` — even on the first-ever session.

### Step 3 — Delegate
For each todo, call `task` with `subagent_type: "researcher"` and a focused \
description. Budget: {max_calls} total task calls across the run. The researcher will \
run one search, save findings to `/scratch/`, and return a one-line summary. Work from \
those one-liners only. Do NOT read `/scratch/` files yourself.

### Step 4 — Write the prose report (MANDATORY, do not skip)
After delegation completes, write a prose synthesis (3–8 paragraphs) as the body of \
your response. Combine prior notes with new research. Cite URLs inline. When you build \
on a prior note, name it by slug, e.g. "as established in `<slug>`...". This prose \
section is not optional — an empty prose report is a failed run.

### Step 5 — Emit the durable-notes JSON block (MANDATORY)
After the prose, append the JSON block below. Emit ONE entry per distinct (topic, \
section) pair. A four-area query produces four entries — not one compound entry with a \
slug like `a-and-b-and-c-and-d-{today}` (that is always wrong).

Slug schema: `<topic>-<section>-{today}`. Dates are part of the slug so that future \
sessions can write their own notes without overwriting yours. Notes are IMMUTABLE — \
never overwrite a prior note; always write a new note and reference the old one.

```json
{{
  "topic_notes": [
    {{
      "slug": "<topic>-<section>-{today}",
      "topic": "broad area",
      "section": "narrow sub-area",
      "description": "one-sentence summary for a future session deciding to load this note",
      "note": "detailed distilled facts with URLs inline — the primary artifact",
      "sources": ["https://url1", "https://url2"],
      "references": ["prior-note-slug-you-built-on-if-any"]
    }}
  ]
}}
```

- `sources` — URLs found THIS session (from the researcher's findings)
- `references` — slugs of prior notes you read and built on (empty list if none)
- `note` — detailed. Future sessions read this instead of re-searching. Quality here \
is the moat.

Your response MUST end with this JSON block. If you stop after step 1 or step 2, the \
run has failed.
"""


def _build_planner_prompt() -> str:
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    return _PLANNER_TEMPLATE.format(today=today, max_calls=MAX_SUBAGENT_CALLS)


PLANNER_SYSTEM_PROMPT = _build_planner_prompt()


def build_deep_agent(store=None):
    cap_middleware, _get_count = create_iteration_cap_middleware()
    return create_deep_agent(
        model=get_main_model(),
        # Rebuild per-call so today's date is current in the prompt.
        system_prompt=_build_planner_prompt(),
        subagents=[get_researcher_subagent_spec()],
        backend=create_filesystem_backend(),
        middleware=[cap_middleware],
        store=store,
    ), _get_count


async def deep_agent_node(state: ResearchState, config, store) -> dict:
    query = state.get("refined_query") or state.get("query", "")
    agent, get_call_count = build_deep_agent(store=store)

    result = await agent.ainvoke(
        {"messages": [{"role": "user", "content": query}]},
        config={**config, "recursion_limit": 80},
    )

    last_message = result["messages"][-1]
    stopped_reason = "iteration_cap" if get_call_count() >= MAX_SUBAGENT_CALLS else "completed"

    return {
        "messages": [last_message],
        "agent_response": last_message.content,
        "stopped_reason": stopped_reason,
    }
