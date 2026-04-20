import json
import logging
import re
from datetime import UTC, datetime

from deepagents.backends.utils import create_file_data, file_data_to_string

from deep_research_agent.state import ResearchState

logger = logging.getLogger(__name__)

STORE_NAMESPACE = ("filesystem",)
TOPIC_INDEX_KEY = "/topics/_index.md"

_INDEX_HEADER = (
    "# Topic index\n\n"
    "| slug | topic | section | description | created |\n"
    "|------|-------|---------|-------------|---------|"
)


def _find_topic_notes_block(response: str) -> tuple[int, int] | None:
    """Locate the ```json ... ``` fence containing the topic_notes JSON.

    Brace-counts to find the closing fence so backticks inside note text
    (markdown-style `code` identifiers) don't truncate the match.
    """
    fence_open = re.search(r'```json\s*', response)
    if fence_open is None:
        return None
    start = fence_open.end()
    depth = 0
    in_string = False
    escape = False
    for i in range(start, len(response)):
        ch = response[i]
        if escape:
            escape = False
            continue
        if ch == "\\" and in_string:
            escape = True
            continue
        if ch == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                json_end = i + 1
                fence_close = re.search(r'\s*```', response[json_end:])
                if fence_close is None:
                    return None
                return fence_open.start(), json_end + fence_close.end()
    return None


def _extract_topic_notes(response: str) -> list[dict]:
    span = _find_topic_notes_block(response)
    if span is None:
        return []
    block = response[span[0]:span[1]]
    json_match = re.search(r'\{.*\}', block, re.DOTALL)
    if json_match is None:
        return []
    try:
        data = json.loads(json_match.group(0))
        if "topic_notes" not in data:
            return []
        return data.get("topic_notes", [])
    except (json.JSONDecodeError, AttributeError):
        return []


def _strip_topic_notes_block(response: str) -> str:
    span = _find_topic_notes_block(response)
    if span is None:
        return response
    return (response[:span[0]] + response[span[1]:]).rstrip()


def _yaml_quote(value: str) -> str:
    flat = value.replace("\n", " ").replace("\r", "").strip()
    escaped = flat.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _sanitize_cell(value: str) -> str:
    return value.replace("|", "/").replace("\n", " ").replace("\r", "").strip()


def _serialize_frontmatter(
    *,
    slug: str,
    topic: str,
    section: str,
    description: str,
    created: str,
    sources: list[str],
    references: list[str],
) -> str:
    lines = [
        "---",
        f"slug: {slug}",
        f"topic: {_yaml_quote(topic)}",
        f"section: {_yaml_quote(section)}",
        f"description: {_yaml_quote(description)}",
        f"created: {created}",
    ]
    if sources:
        lines.append("sources:")
        lines.extend(f"  - {_yaml_quote(url)}" for url in sources)
    else:
        lines.append("sources: []")
    if references:
        lines.append("references:")
        lines.extend(f"  - {ref}" for ref in references)
    else:
        lines.append("references: []")
    lines.append("---")
    return "\n".join(lines)


def _parse_index_rows(content: str) -> list[tuple[str, str, str, str, str]]:
    """Parse pipe-table rows. Raises ValueError on malformed input."""
    rows: list[tuple[str, str, str, str, str]] = []
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) != 5:
            raise ValueError(f"Expected 5 columns, got {len(cells)}: {raw_line!r}")
        if cells == ["slug", "topic", "section", "description", "created"]:
            continue
        if all(set(cell) <= set("-: ") for cell in cells):
            continue
        rows.append((cells[0], cells[1], cells[2], cells[3], cells[4]))
    return rows


def _serialize_index(rows: list[tuple[str, str, str, str, str]]) -> str:
    rows_sorted = sorted(rows, key=lambda r: r[4], reverse=True)
    body_lines = [
        f"| {slug} | {topic} | {section} | {description} | {created} |"
        for slug, topic, section, description, created in rows_sorted
    ]
    if not body_lines:
        return f"{_INDEX_HEADER}\n"
    return _INDEX_HEADER + "\n" + "\n".join(body_lines) + "\n"


async def _update_topic_index(
    store,
    *,
    slug: str,
    topic: str,
    section: str,
    description: str,
    created: str,
) -> None:
    existing = await store.aget(STORE_NAMESPACE, TOPIC_INDEX_KEY)
    if existing is None:
        rows: list[tuple[str, str, str, str, str]] = []
    else:
        try:
            rows = _parse_index_rows(file_data_to_string(existing.value))
        except (ValueError, KeyError) as exc:
            logger.warning(
                "Malformed topic index at %s (%s). Resetting; topic files remain source of truth.",
                TOPIC_INDEX_KEY,
                exc,
            )
            rows = []

    # No-overwrite policy: slugs are supposed to be globally unique (include date).
    # If a row already exists for this slug, the caller already disambiguated the
    # file key — trust the caller. We still drop any pre-existing row for this
    # exact slug to avoid duplicates from past malformed writes.
    rows = [row for row in rows if row[0] != slug]
    rows.append(
        (
            slug,
            _sanitize_cell(topic),
            _sanitize_cell(section),
            _sanitize_cell(description),
            created,
        )
    )

    await store.aput(
        STORE_NAMESPACE, TOPIC_INDEX_KEY, create_file_data(_serialize_index(rows))
    )


async def _allocate_unique_slug(store, base_slug: str) -> str:
    """Return a slug that doesn't collide with any existing topic file.

    Slugs from the planner should already be unique (they include today's date),
    but this is the safety net for the case where the planner emits the same slug
    twice in one session or the user runs two sessions on the same day that both
    decompose into the same (topic, section).
    """
    if await store.aget(STORE_NAMESPACE, f"/topics/{base_slug}.md") is None:
        return base_slug
    n = 2
    while True:
        candidate = f"{base_slug}-{n}"
        if await store.aget(STORE_NAMESPACE, f"/topics/{candidate}.md") is None:
            return candidate
        n += 1


async def write_report_node(state: ResearchState, store) -> dict:
    response = state.get("agent_response", "")
    stopped_reason = state.get("stopped_reason", "completed")
    iso_full = datetime.now(UTC).strftime("%Y-%m-%dT%H%M%SZ")
    iso_human = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    query = state.get("refined_query") or state.get("query", "")

    report_body = _strip_topic_notes_block(response)

    header_lines = [
        "---",
        f"query: {_yaml_quote(query)}",
        f"generated: {iso_human}",
        f"stopped_reason: {stopped_reason}",
        "---",
        "",
    ]
    header = "\n".join(header_lines)

    if stopped_reason != "completed":
        warning = (
            f"> **Warning:** This research run was terminated by a safety guardrail "
            f"(`{stopped_reason}`). Results may be incomplete.\n\n"
        )
        report_body = header + warning + report_body
    else:
        report_body = header + report_body

    report_key = f"/reports/report-{iso_full}.md"
    await store.aput(STORE_NAMESPACE, report_key, create_file_data(report_body))

    topic_notes = _extract_topic_notes(response)
    for note in topic_notes:
        slug = note.get("slug", "").strip()
        topic = note.get("topic", "").strip()
        section = note.get("section", "").strip()
        description = note.get("description", "").strip()
        text = note.get("note", "").strip()

        raw_sources = note.get("sources", []) or []
        if isinstance(raw_sources, list):
            sources = [s for s in raw_sources if isinstance(s, str)]
        else:
            sources = []

        raw_refs = note.get("references", []) or []
        if isinstance(raw_refs, list):
            references = [r for r in raw_refs if isinstance(r, str)]
        else:
            references = []

        # Skip partial entries — any missing core field makes the index row unusable.
        if not slug or not text or not description or not topic or not section:
            continue

        final_slug = await _allocate_unique_slug(store, slug)

        frontmatter = _serialize_frontmatter(
            slug=final_slug,
            topic=topic,
            section=section,
            description=description,
            created=today,
            sources=sources,
            references=references,
        )
        body = f"{frontmatter}\n\n{text}\n"

        topic_key = f"/topics/{final_slug}.md"
        await store.aput(STORE_NAMESPACE, topic_key, create_file_data(body))
        await _update_topic_index(
            store,
            slug=final_slug,
            topic=topic,
            section=section,
            description=description,
            created=today,
        )

    return {"report_path": f"/knowledge{report_key}"}
