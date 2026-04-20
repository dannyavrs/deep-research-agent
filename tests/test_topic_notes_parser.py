from deep_research_agent.nodes.write_report import (
    _extract_topic_notes,
    _strip_topic_notes_block,
)

_SIMPLE_BLOCK = """\
Some report prose.

```json
{
  "topic_notes": [
    {"slug": "x-y-2026-04-20", "topic": "x", "section": "y",
     "description": "d", "note": "body", "sources": [], "references": []}
  ]
}
```
"""


def test_extracts_simple_block():
    notes = _extract_topic_notes(_SIMPLE_BLOCK)
    assert len(notes) == 1
    assert notes[0]["slug"] == "x-y-2026-04-20"


def test_strip_removes_simple_block():
    stripped = _strip_topic_notes_block(_SIMPLE_BLOCK)
    assert "topic_notes" not in stripped
    assert "Some report prose." in stripped


# Regression: v1.2 e2e showed the original regex used [^`]* which truncated at
# the first backtick inside note text. The planner often quotes code identifiers
# in markdown style (`callable_agents`), and that silently dropped every note in
# the block. Verified by inspecting an S1 report where 4 well-formed notes with
# real source URLs were emitted but none reached /topics/.
_BLOCK_WITH_BACKTICKS_IN_NOTES = """\
Prose section.

```json
{
  "topic_notes": [
    {"slug": "a-b-2026-04-20", "topic": "a", "section": "b",
     "description": "uses `callable_agents` for delegation",
     "note": "Anthropic Agents use `callable_agents`; Teams use shared `task lists`.",
     "sources": ["https://example.com"], "references": []}
  ]
}
```
"""


def test_extracts_block_with_markdown_backticks_in_notes():
    notes = _extract_topic_notes(_BLOCK_WITH_BACKTICKS_IN_NOTES)
    assert len(notes) == 1
    assert "callable_agents" in notes[0]["note"]


def test_strip_removes_block_with_backticks():
    stripped = _strip_topic_notes_block(_BLOCK_WITH_BACKTICKS_IN_NOTES)
    assert "topic_notes" not in stripped
    assert "Prose section." in stripped
