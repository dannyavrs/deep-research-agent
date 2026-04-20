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


def test_subagent_spec_carries_new_prompt():
    spec = get_researcher_subagent_spec()
    assert spec["system_prompt"] is RESEARCHER_SYSTEM_PROMPT
