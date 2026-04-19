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
    "| slug | description | last_updated |\n"
    "|------|-------------|--------------|"
)


def _extract_topic_notes(response: str) -> list[dict]:
    match = re.search(r'```json\s*(\{[^`]*"topic_notes"[^`]*\})\s*```', response, re.DOTALL)
    if not match:
        return []
    try:
        data = json.loads(match.group(1))
        return data.get("topic_notes", [])
    except (json.JSONDecodeError, AttributeError):
        return []


def _strip_topic_notes_block(response: str) -> str:
    return re.sub(r'```json\s*\{[^`]*"topic_notes"[^`]*\}\s*```', "", response).rstrip()


def _yaml_quote(value: str) -> str:
    # Always double-quote — description/sources may contain colons, hashes, URLs.
    flat = value.replace("\n", " ").replace("\r", "").strip()
    escaped = flat.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _sanitize_cell(value: str) -> str:
    # Pipe table cells can't contain `|` or newlines without breaking the split parser.
    return value.replace("|", "/").replace("\n", " ").replace("\r", "").strip()


def _serialize_frontmatter(
    slug: str,
    description: str,
    last_updated: str,
    sources: list[str],
) -> str:
    lines = [
        "---",
        f"slug: {slug}",
        f"description: {_yaml_quote(description)}",
        f"last_updated: {last_updated}",
    ]
    if sources:
        lines.append("sources:")
        lines.extend(f"  - {_yaml_quote(url)}" for url in sources)
    else:
        lines.append("sources: []")
    lines.append("---")
    return "\n".join(lines)


def _parse_index_rows(content: str) -> list[tuple[str, str, str]]:
    """Parse pipe-table rows from the index. Raises ValueError on malformed input."""
    rows: list[tuple[str, str, str]] = []
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) != 3:
            raise ValueError(f"Expected 3 columns, got {len(cells)}: {raw_line!r}")
        if cells == ["slug", "description", "last_updated"]:
            continue
        if all(set(cell) <= set("-: ") for cell in cells):
            continue
        rows.append((cells[0], cells[1], cells[2]))
    return rows


def _serialize_index(rows: list[tuple[str, str, str]]) -> str:
    rows_sorted = sorted(rows, key=lambda r: r[2], reverse=True)
    body_lines = [
        f"| {slug} | {desc} | {last_updated} |" for slug, desc, last_updated in rows_sorted
    ]
    if not body_lines:
        return f"{_INDEX_HEADER}\n"
    return _INDEX_HEADER + "\n" + "\n".join(body_lines) + "\n"


async def _update_topic_index(
    store,
    slug: str,
    description: str,
    last_updated: str,
) -> None:
    existing = await store.aget(STORE_NAMESPACE, TOPIC_INDEX_KEY)
    if existing is None:
        rows: list[tuple[str, str, str]] = []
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

    safe_description = _sanitize_cell(description)
    rows = [row for row in rows if row[0] != slug]
    rows.append((slug, safe_description, last_updated))

    await store.aput(
        STORE_NAMESPACE, TOPIC_INDEX_KEY, create_file_data(_serialize_index(rows))
    )


async def write_report_node(state: ResearchState, store) -> dict:
    response = state.get("agent_response", "")
    stopped_reason = state.get("stopped_reason", "completed")
    iso_full = datetime.now(UTC).strftime("%Y-%m-%dT%H%M%SZ")
    today = datetime.now(UTC).strftime("%Y-%m-%d")

    report_body = _strip_topic_notes_block(response)
    if stopped_reason != "completed":
        warning = (
            f"> **Warning:** This research run was terminated by a safety guardrail "
            f"(`{stopped_reason}`). Results may be incomplete.\n\n"
        )
        report_body = warning + report_body

    # Keys are stored WITHOUT the /knowledge/ prefix because CompositeBackend
    # strips the route prefix before delegating to StoreBackend.
    report_key = f"/reports/report-{iso_full}.md"
    await store.aput(STORE_NAMESPACE, report_key, create_file_data(report_body))

    topic_notes = _extract_topic_notes(response)
    for note in topic_notes:
        slug = note.get("slug", "").strip()
        description = note.get("description", "").strip()
        text = note.get("note", "").strip()
        raw_sources = note.get("sources", []) or []
        if isinstance(raw_sources, list):
            sources = [s for s in raw_sources if isinstance(s, str)]
        else:
            sources = []

        # Skip partial entries — a missing description would make an unusable index row.
        if not slug or not text or not description:
            continue

        frontmatter = _serialize_frontmatter(slug, description, today, sources)
        body = f"{frontmatter}\n\n{text}\n"

        # v1.1 collision policy: overwrite-and-update. The index tracks logical topics;
        # forked per-write files would break that model.
        topic_key = f"/topics/{slug}.md"
        await store.aput(STORE_NAMESPACE, topic_key, create_file_data(body))
        await _update_topic_index(store, slug, description, today)

    return {"report_path": f"/knowledge{report_key}"}
