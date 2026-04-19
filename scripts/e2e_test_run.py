"""End-to-end test: run the full research graph with a real query.

Run: uv run python scripts/e2e_test_run.py [--query TEXT] [--thread-id TEXT] [--session-label TEXT]

The --session-label value is attached as run metadata (key: `v11_session`) so
LangSmith can be queried later with a filter on it.
"""

import argparse
import asyncio
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dotenv import load_dotenv

load_dotenv()

from deep_research_agent.graph import build_graph


async def main(query: str, thread_id: str, session_label: str) -> None:
    print(f"Query: {query}")
    print(f"thread_id: {thread_id}  session_label: {session_label}")
    print("Building graph...")

    graph = await build_graph()

    print("Running research agent (this may take a few minutes)...")
    start = time.monotonic()
    result = await graph.ainvoke(
        {"query": query},
        config={
            "configurable": {"thread_id": thread_id},
            "metadata": {"v11_session": session_label},
            "tags": [f"v11-e2e-{session_label}"],
        },
    )
    elapsed = time.monotonic() - start

    print("\n--- Result ---")
    print(f"elapsed_seconds: {elapsed:.1f}")
    print(f"stopped_reason: {result.get('stopped_reason', '(not set)')}")
    print(f"report_path: {result.get('report_path', '(not set)')}")

    agent_response = result.get("agent_response", "")
    print(f"\nAgent response ({len(agent_response)} chars):")
    print(agent_response[:2000])
    if len(agent_response) > 2000:
        print(f"\n... ({len(agent_response) - 2000} more chars)")

    msg_count = len(result.get("messages", []))
    print(f"\nTotal messages: {msg_count}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--query",
        default="Compare LangGraph and CrewAI for production agents",
    )
    parser.add_argument("--thread-id", default="e2e-test-1")
    parser.add_argument("--session-label", default="ad-hoc")
    args = parser.parse_args()

    asyncio.run(main(args.query, args.thread_id, args.session_label))
