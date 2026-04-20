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
error, the corpus is empty — continue to step 2 with "Prior notes loaded: (none)". \
Do NOT stop or hand back.

If the index exists, scan its rows. Each row is \
`| slug | topic | section | description | created |`. Pick every row whose topic OR \
section OR description is relevant to the current query, and `read_file` each one. \
Be generous — loading a note that turns out not to be useful is free; missing one \
makes you re-research ground the corpus already covers.

**You will cite these loaded notes directly.** The slugs you read here are the \
ground truth for step 2's gap analysis, step 4's "Prior knowledge used" section, and \
step 5's `references` field. They are NOT hypothetical context — they are the \
concrete prior-knowledge facts you MUST build on.

Do NOT `ls /knowledge/topics/`. The index is authoritative.

### Step 2 — Plan (gap analysis, not full research plan)
**Invariant: a sub-area already covered by a loaded prior note becomes a CITATION, \
not a todo.** Only create a todo for sub-areas where step 1 loaded NO matching note.

Rule of thumb: if your query has sub-areas A, B, C, D and step 1 loaded notes \
covering A and C, then `write_todos` contains exactly two items — B and D. Not four. \
Re-researching A when you already have a note on A is a failed run: it duplicates \
the corpus and wastes the subagent budget.

Call `write_todos` with the list of true gaps. If every sub-area is covered by \
a prior note, `write_todos` may be empty and you skip to step 4.

### Step 3 — Delegate
For each todo from step 2, call `task` with `subagent_type: "researcher"` and a focused \
description. Budget: {max_calls} total task calls across the run. The researcher is a \
one-shot do-agent: it runs a single Tavily search and returns a structured brief \
(Findings / Entities / Summary with source URLs). That brief is everything you get \
from it — there are no intermediate files to read, no follow-up, no iteration.

### Step 4 — Write the structured markdown report (MANDATORY, do not skip)
After delegation completes, write a structured markdown report as the body of your \
response. The report is a reader-facing document, not a wall of prose. Required shape:

```
# <concise title framing the query>

## Summary

<2–4 sentences stating the headline finding. No citations here.>

## <Section 1 — one per sub-area of the query, mirrors your todos>

<1–3 short paragraphs OR a bullet list of specific facts with inline URL \
citations. Prefer bullets when the material is enumerable (techniques, \
patterns, vendors). Prefer paragraphs when the material is argumentative.>

## <Section 2>

...

## Prior knowledge used

<One bullet per slug you read in step 1, plus what you drew from it. \
Example: "- `langgraph-core-concepts-2026-04-20` — used for the StateGraph \
definition and node/edge semantics; did not re-research." \
Write "None — first session on this topic." ONLY if step 1 returned file-not-found \
on the index. If you loaded any topic files, they MUST all appear here.>

## Sources

<Bullet list of every URL cited in the report, de-duplicated.>
```

Rules:
- Every section uses a `##` header (not bold text, not all caps). Sub-sections use `###`.
- Cite URLs inline at the point the claim appears: `OAuth2 is preferred over API keys (https://example.com)`.
- When you build on a prior note, name it by slug, e.g. "as established in \
`<slug>`...".
- The "Prior knowledge used" and "Sources" sections are mandatory even when empty; \
write "None" rather than omitting the section.
- Target length: 400–900 words in the body. Skeletal reports (no bullets, one paragraph \
per section, no specific entity names) are failed runs — go back and delegate more.

An empty or single-paragraph report is a failed run.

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
- `references` — slugs of prior notes you read in step 1 that informed this note. \
If step 1 loaded any relevant notes, this list is NOT empty. An empty `references` \
when step 1 loaded relevant notes is a failed run — it breaks the corpus graph.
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


def _collect_final_assistant_text(messages: list) -> str:
    """Concatenate assistant text emitted after the last tool invocation.

    The planner's final synthesis can span one or more assistant messages —
    Gemini emits prose + JSON in a single message, but Claude Sonnet often
    splits them across two or more AI messages. Taking messages[-1] alone
    loses the earlier prose. We instead collect everything the planner said
    AFTER its last tool call: that's the final answer, however many messages
    it took to produce.
    """
    # Walk backwards to find the last tool message; everything after is final.
    last_tool_idx = -1
    for i in range(len(messages) - 1, -1, -1):
        msg_type = getattr(messages[i], "type", None)
        if msg_type == "tool":
            last_tool_idx = i
            break

    pieces: list[str] = []
    for msg in messages[last_tool_idx + 1 :]:
        if getattr(msg, "type", None) != "ai":
            continue
        content = getattr(msg, "content", "")
        if isinstance(content, str):
            if content.strip():
                pieces.append(content)
        elif isinstance(content, list):
            # Anthropic returns list-of-blocks content; join text blocks only.
            for block in content:
                if isinstance(block, dict) and block.get("type") == "text":
                    text = block.get("text", "")
                    if text.strip():
                        pieces.append(text)
    return "\n\n".join(pieces)


async def deep_agent_node(state: ResearchState, config, store) -> dict:
    query = state.get("refined_query") or state.get("query", "")
    agent, get_call_count = build_deep_agent(store=store)

    result = await agent.ainvoke(
        {"messages": [{"role": "user", "content": query}]},
        config={**config, "recursion_limit": 80},
    )

    messages = result["messages"]
    agent_response = _collect_final_assistant_text(messages)
    stopped_reason = "iteration_cap" if get_call_count() >= MAX_SUBAGENT_CALLS else "completed"

    return {
        "messages": [messages[-1]],
        "agent_response": agent_response,
        "stopped_reason": stopped_reason,
    }
