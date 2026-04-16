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

IMPORTANT: Your VERY FIRST action must ALWAYS be: ls /knowledge/topics/
This checks your long-term memory for prior research. Do this BEFORE planning or \
researching anything. If files exist, read_file each relevant one — this is knowledge \
you already have from past sessions. Only research what those notes DON'T cover.

## After checking memory, plan and research

1. Use `write_todos` to plan which gaps remain after reading your notes.
2. Delegate gaps to the "researcher" subagent via `task`. Budget: {max_calls} calls.
3. Work from the researcher's one-line summary. Do NOT read /scratch/ files.

## Synthesize

Write your final analysis combining your existing notes + new research. Cite URLs.

IMPORTANT: End your response with this JSON block to save what you learned:
```json
{{"topic_notes": [{{"slug": "topic-name", "note": "distilled facts, URLs"}}]}}
```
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
