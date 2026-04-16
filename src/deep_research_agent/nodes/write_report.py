import json
import re
from datetime import UTC, datetime

from deepagents.backends.utils import create_file_data

from deep_research_agent.state import ResearchState

STORE_NAMESPACE = ("filesystem",)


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


async def write_report_node(state: ResearchState, store) -> dict:
    response = state.get("agent_response", "")
    stopped_reason = state.get("stopped_reason", "completed")
    iso = datetime.now(UTC).strftime("%Y-%m-%dT%H%M%SZ")

    report_body = _strip_topic_notes_block(response)
    if stopped_reason != "completed":
        warning = (
            f"> **Warning:** This research run was terminated by a safety guardrail "
            f"(`{stopped_reason}`). Results may be incomplete.\n\n"
        )
        report_body = warning + report_body

    # Keys are stored WITHOUT the /knowledge/ prefix because CompositeBackend
    # strips the route prefix before delegating to StoreBackend.
    report_key = f"/reports/report-{iso}.md"
    await store.aput(STORE_NAMESPACE, report_key, create_file_data(report_body))

    topic_notes = _extract_topic_notes(response)
    for note in topic_notes:
        slug = note.get("slug", "").strip()
        text = note.get("note", "").strip()
        if not slug or not text:
            continue
        topic_key = f"/topics/{slug}.md"
        existing = await store.aget(STORE_NAMESPACE, topic_key)
        if existing is not None:
            topic_key = f"/topics/{slug}-{iso}.md"
        await store.aput(STORE_NAMESPACE, topic_key, create_file_data(text))

    return {"report_path": f"/knowledge{report_key}"}
