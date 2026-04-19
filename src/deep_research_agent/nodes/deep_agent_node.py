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
You are a research agent with persistent long-term memory stored in files.

IMPORTANT: Your VERY FIRST action must ALWAYS be: read_file /knowledge/topics/_index.md

The index is your table of contents for everything you've researched before.
Each row has a slug, a one-sentence description, and the date it was last updated.

Use the descriptions to decide which topics are relevant to the current query.
For each relevant topic, read_file /knowledge/topics/<slug>.md to load the full content.

Do NOT ls /knowledge/topics/. The index is authoritative.
If the index doesn't exist yet (first-ever session), skip this step and start planning fresh.

Consider last_updated when deciding how much to trust a note. If a note is weeks or \
months old and the query concerns recent changes, treat it as background context and \
verify current facts via subagent research rather than repeating potentially stale info.

## After checking memory, plan and research

1. Use `write_todos` to plan which gaps remain after reading your notes.
2. Delegate gaps to the "researcher" subagent via `task`. Budget: {max_calls} calls.
3. Work from the researcher's one-line summary. Do NOT read /scratch/ files.

## Synthesize

Write your final analysis combining your existing notes + new research. Cite URLs.

IMPORTANT: End your response with this JSON block to save what you learned:
```json
{{
  "topic_notes": [
    {{
      "slug": "topic-name",
      "description": "one-sentence summary for a future session deciding whether to load this note",
      "note": "distilled facts, URLs, etc."
    }}
  ]
}}
```

The description is read by a future session (not a human) deciding whether to load this \
note, so write it for that audience: name the concepts the note covers, not your process. \
Write detailed notes. Future sessions read these instead of re-searching.
"""

PLANNER_SYSTEM_PROMPT = _PLANNER_TEMPLATE.format(max_calls=MAX_SUBAGENT_CALLS)


def build_deep_agent(store=None):
    cap_middleware, _get_count = create_iteration_cap_middleware()
    return create_deep_agent(
        model=get_main_model(),
        system_prompt=PLANNER_SYSTEM_PROMPT,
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
