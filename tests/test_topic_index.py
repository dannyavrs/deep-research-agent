"""Tests for the v1.1 topic index, frontmatter, and no-overwrite policy."""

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
    return (
        "Final prose report here.\n\n"
        "```json\n" + json.dumps({"topic_notes": topic_notes}) + "\n```"
    )


async def _write_once(store, topic_notes: list[dict]) -> None:
    await write_report_node({"agent_response": _agent_response(topic_notes)}, store)


def _data_rows(content: str) -> list[tuple[str, ...]]:
    rows: list[tuple[str, ...]] = []
    for raw in content.splitlines():
        line = raw.strip()
        if not line.startswith("|"):
            continue
        cells = tuple(c.strip() for c in line.strip("|").split("|"))
        if cells == ("slug", "topic", "section", "description", "created"):
            continue
        if all(set(c) <= set("-: ") for c in cells):
            continue
        rows.append(cells)
    return rows


def _make_note(
    slug,
    topic,
    section,
    note="body",
    description="desc",
    sources=None,
    references=None,
):
    return {
        "slug": slug,
        "topic": topic,
        "section": section,
        "description": description,
        "note": note,
        "sources": sources or [],
        "references": references or [],
    }


def test_single_write_creates_one_index_row_with_topic_and_section(tmp_path):
    async def run():
        store = await _open_store(tmp_path / "db.sqlite")
        await _write_once(
            store,
            [
                _make_note(
                    "ai-deploy-sandboxing-2026-04-19",
                    "ai-deploy",
                    "sandboxing",
                    description="sandbox patterns",
                )
            ],
        )
        item = await store.aget(STORE_NAMESPACE, TOPIC_INDEX_KEY)
        assert item is not None
        rows = _data_rows(file_data_to_string(item.value))
        assert len(rows) == 1
        slug, topic, section, description, created = rows[0]
        assert slug == "ai-deploy-sandboxing-2026-04-19"
        assert topic == "ai-deploy"
        assert section == "sandboxing"
        assert description == "sandbox patterns"
        assert created == datetime.now(UTC).strftime("%Y-%m-%d")

    asyncio.run(run())


def test_decomposition_writes_multiple_rows(tmp_path):
    """One query that emits 4 topic_notes produces 4 rows."""

    async def run():
        store = await _open_store(tmp_path / "db.sqlite")
        await _write_once(
            store,
            [
                _make_note("ai-deploy-sandboxing-2026-04-19", "ai-deploy", "sandboxing"),
                _make_note("ai-deploy-credentials-2026-04-19", "ai-deploy", "credentials"),
                _make_note("ai-deploy-orchestration-2026-04-19", "ai-deploy", "orchestration"),
                _make_note("ai-deploy-observability-2026-04-19", "ai-deploy", "observability"),
            ],
        )
        item = await store.aget(STORE_NAMESPACE, TOPIC_INDEX_KEY)
        rows = _data_rows(file_data_to_string(item.value))
        assert len(rows) == 4
        sections = sorted(row[2] for row in rows)
        assert sections == ["credentials", "observability", "orchestration", "sandboxing"]

    asyncio.run(run())


def test_same_slug_never_overwrites(tmp_path):
    """Second write with same slug must NOT overwrite — it gets a disambiguator suffix."""

    async def run():
        store = await _open_store(tmp_path / "db.sqlite")
        await _write_once(store, [_make_note("x-y-2026-04-19", "x", "y", note="body-v1")])
        await _write_once(store, [_make_note("x-y-2026-04-19", "x", "y", note="body-v2")])

        # Both files exist, neither was overwritten.
        first = await store.aget(STORE_NAMESPACE, "/topics/x-y-2026-04-19.md")
        second = await store.aget(STORE_NAMESPACE, "/topics/x-y-2026-04-19-2.md")
        assert first is not None, "First-written file must not have been deleted"
        assert second is not None, "Collision must have allocated a disambiguator slug"
        assert "body-v1" in file_data_to_string(first.value)
        assert "body-v2" in file_data_to_string(second.value)

        # Index has two rows — no overwrite on the index either.
        item = await store.aget(STORE_NAMESPACE, TOPIC_INDEX_KEY)
        rows = _data_rows(file_data_to_string(item.value))
        slugs = sorted(r[0] for r in rows)
        assert slugs == ["x-y-2026-04-19", "x-y-2026-04-19-2"]

    asyncio.run(run())


def test_index_survives_store_reopen(tmp_path):
    db_path = tmp_path / "persist.sqlite"

    async def write_phase():
        store = await _open_store(db_path)
        await _write_once(
            store,
            [_make_note("t-s-2026-04-19", "t", "s", description="round-trip check")],
        )

    async def read_phase():
        store = await _open_store(db_path)
        return await store.aget(STORE_NAMESPACE, TOPIC_INDEX_KEY)

    asyncio.run(write_phase())
    item = asyncio.run(read_phase())
    assert item is not None
    rows = _data_rows(file_data_to_string(item.value))
    assert len(rows) == 1
    slug, topic, section, description, _ = rows[0]
    assert slug == "t-s-2026-04-19"
    assert topic == "t"
    assert section == "s"
    assert description == "round-trip check"


def test_topic_frontmatter_contains_all_fields(tmp_path):
    async def run():
        store = await _open_store(tmp_path / "db.sqlite")
        await _write_once(
            store,
            [
                _make_note(
                    slug="py-models-2026-04-19",
                    topic="python",
                    section="pydantic-models",
                    description="Pydantic v2 model fields and validators",
                    note="Pydantic uses type hints to derive validation...",
                    sources=["https://docs.pydantic.dev/", "https://example.com/guide"],
                    references=["python-typing-2026-04-01"],
                )
            ],
        )
        item = await store.aget(STORE_NAMESPACE, "/topics/py-models-2026-04-19.md")
        assert item is not None
        content = file_data_to_string(item.value)

        match = re.match(r"^---\n(.+?)\n---\n", content, flags=re.DOTALL)
        assert match is not None, f"No frontmatter block. First 200 chars: {content[:200]!r}"
        parsed = yaml.safe_load(match.group(1))

        required = {"slug", "topic", "section", "description", "created", "sources", "references"}
        assert set(parsed.keys()) >= required, f"Missing keys: {required - set(parsed.keys())}"
        assert parsed["slug"] == "py-models-2026-04-19"
        assert parsed["topic"] == "python"
        assert parsed["section"] == "pydantic-models"
        assert parsed["description"] == "Pydantic v2 model fields and validators"
        assert str(parsed["created"]) == datetime.now(UTC).strftime("%Y-%m-%d")
        assert parsed["sources"] == ["https://docs.pydantic.dev/", "https://example.com/guide"]
        assert parsed["references"] == ["python-typing-2026-04-01"]

    asyncio.run(run())


def test_references_round_trip_empty_list(tmp_path):
    """A note with no prior references should still round-trip cleanly as `references: []`."""

    async def run():
        store = await _open_store(tmp_path / "db.sqlite")
        await _write_once(
            store,
            [_make_note("fresh-topic-2026-04-19", "fresh", "topic", references=[])],
        )
        item = await store.aget(STORE_NAMESPACE, "/topics/fresh-topic-2026-04-19.md")
        content = file_data_to_string(item.value)
        match = re.match(r"^---\n(.+?)\n---\n", content, flags=re.DOTALL)
        parsed = yaml.safe_load(match.group(1))
        assert parsed["references"] == []
        assert parsed["sources"] == []

    asyncio.run(run())
