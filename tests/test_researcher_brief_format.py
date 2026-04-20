from deep_research_agent.subagents.researcher import (
    RESEARCHER_SYSTEM_PROMPT,
    get_researcher_subagent_spec,
)


def test_prompt_declares_findings_section():
    assert "## Findings" in RESEARCHER_SYSTEM_PROMPT


def test_prompt_requires_source_urls():
    assert "Source: <URL>" in RESEARCHER_SYSTEM_PROMPT


def test_prompt_does_not_revert_to_one_liner_contract():
    assert "one-line summary (under 100 characters)" not in RESEARCHER_SYSTEM_PROMPT


def test_subagent_spec_is_a_pre_compiled_runnable():
    # v1.3: researcher ships as a CompiledSubAgent with a bare middleware stack
    # so it does not inherit create_deep_agent's default TodoList / Filesystem /
    # Summarization / PatchToolCalls injection. The regression we guard against:
    # re-introducing a plain SubAgent spec (with a `system_prompt` or `tools` key)
    # would silently restore all four default middlewares and give the researcher
    # write_todos / read_file / ls / edit_file / glob / grep again.
    spec = get_researcher_subagent_spec()
    assert "runnable" in spec
    assert "system_prompt" not in spec
    assert "tools" not in spec


def test_prompt_says_only_tool_is_tavily():
    # Another regression guard: the previous prompt was inconsistent with the
    # actual tool set. The new researcher should explicitly declare tavily_search
    # as its ONLY tool.
    assert "ONE tool: `tavily_search`" in RESEARCHER_SYSTEM_PROMPT
