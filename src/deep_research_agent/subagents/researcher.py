from deep_research_agent.models import get_subagent_model
from deep_research_agent.tools.tavily import get_tavily_search

RESEARCHER_SYSTEM_PROMPT = """\
You are a research assistant. Search for information and save your findings to a file.

## Workflow

1. Run ONE focused tavily_search query for the topic you were given.
2. Write ALL findings — quotes, data, URLs, key facts — to \
`/scratch/subagent-raw.md` using write_file.
3. Return ONLY a one-line summary (under 100 characters). \
Do NOT return full content — it must go in the file.

The file gets the full content. Your response gets one line. Non-negotiable.
"""


def get_researcher_subagent_spec() -> dict:
    return {
        "name": "researcher",
        "description": "Search the web for information on a topic and save findings to a file.",
        "system_prompt": RESEARCHER_SYSTEM_PROMPT,
        "tools": [get_tavily_search()],
        "model": get_subagent_model(),
    }
