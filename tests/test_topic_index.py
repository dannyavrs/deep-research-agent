"""Tests for the v1.1 topic index (`/knowledge/topics/_index.md`) and frontmatter."""

import asyncio
import json
import re
from datetime import UTC, datetime
from pathlib import Path

import aiosqlite
import yaml
from deepagents.backends.utils import file_data_to_string
from langgraph.store.sqlite.aio import AsyncSqliteStore

from deep_research_agent.nodes.write_report import (
    STORE_NAMESPACE,
    TOPIC_INDEX_KEY,
    write_report_node,
)


async def _open_store(db_path: Path) -> AsyncSqliteStore:
    conn = await aiosqlite.connect(str(db_path), isolation_level=None)
    store = AsyncSqliteStore(conn)
    await store.setup()
    return store


def _agent_response(topic_notes: list[dict]) -> str:
    return f"Final report body.\n\n```json\n{json.dumps({'topic_notes': topic_notes})}\n```"


async def _write_once(store, topic_notes: list[dict]) -> None:
    await write_report_node({"agent_response": _agent_response(topic_notes)}, store)


def _count_data_rows(content: str) -> list[tuple[str, str, str]]:
    rows: list[tuple[str, str, str]] = []
    for raw in content.splitlines():
        line = raw.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if cells == ["slug", "description", "last_updated"]:
            continue
        if all(set(c) <= set("-: ") for c in cells):
            continue
        rows.append(tuple(cells))  # type: ignore[arg-type]
    return rows


def test_single_write_creates_one_index_row(tmp_path):
    async def run():
        store = await _open_store(tmp_path / "db.sqlite")
        await _write_once(
            store,
            [
                {
                    "slug": "langgraph",
                    "description": "StateGraph and checkpointer basics",
                    "note": "LangGraph models workflows as state machines...",
                    "sources": ["https://langchain-ai.github.io/langgraph/"],
                }
            ],
        )
        item = await store.aget(STORE_NAMESPACE, TOPIC_INDEX_KEY)
        assert item is not None, "Index was not written"
        rows = _count_data_rows(file_data_to_string(item.value))
        assert len(rows) == 1
        slug, description, last_updated = rows[0]
        assert slug == "langgraph"
        assert description == "StateGraph and checkpointer basics"
        assert last_updated == datetime.now(UTC).strftime("%Y-%m-%d")

    asyncio.run(run())


def test_two_topics_produce_two_rows(tmp_path):
    async def run():
        store = await _open_store(tmp_path / "db.sqlite")
        await _write_once(
            store,
            [
                {"slug": "langgraph", "description": "d1", "note": "n1"},
                {"slug": "crewai", "description": "d2", "note": "n2"},
            ],
        )
        item = await store.aget(STORE_NAMESPACE, TOPIC_INDEX_KEY)
        rows = _count_data_rows(file_data_to_string(item.value))
        slugs = sorted(row[0] for row in rows)
        assert slugs == ["crewai", "langgraph"]
        assert len(rows) == 2

    asyncio.run(run())


def test_same_slug_update_keeps_single_row(tmp_path):
    async def run():
        store = await _open_store(tmp_path / "db.sqlite")
        await _write_once(
            store, [{"slug": "x", "description": "first-desc", "note": "body-v1"}]
        )
        await _write_once(
            store, [{"slug": "x", "description": "second-desc", "note": "body-v2"}]
        )

        item = await store.aget(STORE_NAMESPACE, TOPIC_INDEX_KEY)
        content = file_data_to_string(item.value)
        rows = _count_data_rows(content)
        assert len(rows) == 1
        slug, description, _ = rows[0]
        assert slug == "x"
        assert description == "second-desc"
        assert "first-desc" not in content

        # The topic file itself is overwritten, not forked with a timestamp suffix.
        topic_item = await store.aget(STORE_NAMESPACE, "/topics/x.md")
        assert topic_item is not None
        body = file_data_to_string(topic_item.value)
        assert "body-v2" in body
        assert "body-v1" not in body

    asyncio.run(run())


def test_index_survives_store_reopen(tmp_path):
    db_path = tmp_path / "persist.sqlite"

    async def write_phase():
        store = await _open_store(db_path)
        await _write_once(
            store,
            [{"slug": "persistent", "description": "round-trip check", "note": "body"}],
        )

    async def read_phase():
        store = await _open_store(db_path)
        return await store.aget(STORE_NAMESPACE, TOPIC_INDEX_KEY)

    asyncio.run(write_phase())
    item = asyncio.run(read_phase())
    assert item is not None, "Index did not persist across store reopen"
    content = file_data_to_string(item.value)
    rows = _count_data_rows(content)
    assert len(rows) == 1
    assert rows[0][0] == "persistent"
    assert rows[0][1] == "round-trip check"


def test_topic_frontmatter_is_valid_yaml(tmp_path):
    async def run():
        store = await _open_store(tmp_path / "db.sqlite")
        await _write_once(
            store,
            [
                {
                    "slug": "pydantic",
                    "description": "Pydantic v2: model fields, validators, settings",
                    "note": "Pydantic uses type hints to derive validation...",
                    "sources": [
                        "https://docs.pydantic.dev/",
                        "https://example.com/pydantic-guide",
                    ],
                }
            ],
        )
        item = await store.aget(STORE_NAMESPACE, "/topics/pydantic.md")
        assert item is not None
        content = file_data_to_string(item.value)

        match = re.match(r"^---\n(.+?)\n---\n", content, flags=re.DOTALL)
        assert match is not None, f"No frontmatter block found. File starts: {content[:200]!r}"
        parsed = yaml.safe_load(match.group(1))
        assert set(parsed.keys()) >= {"slug", "description", "last_updated", "sources"}
        assert parsed["slug"] == "pydantic"
        assert parsed["description"] == "Pydantic v2: model fields, validators, settings"
        # YAML parses unquoted YYYY-MM-DD as a `datetime.date`. str() normalizes both forms.
        assert str(parsed["last_updated"]) == datetime.now(UTC).strftime("%Y-%m-%d")
        assert parsed["sources"] == [
            "https://docs.pydantic.dev/",
            "https://example.com/pydantic-guide",
        ]

    asyncio.run(run())
