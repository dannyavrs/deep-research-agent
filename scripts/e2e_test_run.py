"""End-to-end test: run the full research graph with a real query.

Run: uv run python scripts/e2e_test_run.py
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dotenv import load_dotenv

load_dotenv()

from deep_research_agent.graph import build_graph


async def main():
    query = "Compare LangGraph and CrewAI for production agents"
    print(f"Query: {query}")
    print("Building graph...")

    graph = await build_graph()

    print("Running research agent (this may take a few minutes)...")
    result = await graph.ainvoke(
        {"query": query},
        config={"configurable": {"thread_id": "e2e-test-1"}},
    )

    print("\n--- Result ---")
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
    asyncio.run(main())
